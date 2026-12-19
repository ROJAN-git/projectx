from collections import defaultdict
from datetime import datetime, time
from zoneinfo import ZoneInfo
from django.conf import settings
from django.db import connection
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.forecasting.models import ForecastRecord
from apps.forecasting.serializers import ForecastRecordSerializer
from apps.fundamentals.models import FinancialStatement
from apps.fundamentals.ratios import compute_instrument_ratios
from apps.fundamentals.serializers import FinancialStatementSerializer
from apps.gold.models import GoldObservation
from apps.news.models import NewsArticle
from apps.news.serializers import NewsArticleSerializer
from apps.portfolio.models import Portfolio
from apps.portfolio.services import compute_portfolio_summary
from apps.watchlists.models import Watchlist
from apps.watchlists.serializers import WatchlistSerializer
from .models import (
    CorporateAction,
    CurrencyRate,
    DataIngestionLog,
    HistoricalPrice,
    Instrument,
    ProviderConfig,
)
from .realtime import get_batch_quotes
from .serializers import (
    CorporateActionSerializer,
    CurrencyRateSerializer,
    DataIngestionLogSerializer,
    HistoricalPriceSerializer,
    InstrumentDetailSerializer,
    InstrumentListSerializer,
    ProviderConfigSerializer,
)


def get_indian_market_status() -> dict:
    """Compute current NSE/BSE trading session status in Asia/Kolkata."""
    now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
    t = now_ist.time()
    if now_ist.weekday() >= 5:
        status = "CLOSED (Weekend)"
    elif time(9, 0) <= t < time(9, 15):
        status = "PRE_OPEN"
    elif time(9, 15) <= t <= time(15, 30):
        status = "OPEN"
    else:
        status = "CLOSED (After Hours)"
    return {
        "timezone": "Asia/Kolkata (IST)",
        "local_time": now_ist.isoformat(),
        "session_status": status,
        "regular_hours": "09:15 - 15:30 IST (Mon-Fri)",
    }


class HealthCheckView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        db_ok = True
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except Exception:
            db_ok = False
        return Response(
            {
                "status": "ok" if db_ok else "degraded",
                "database": "connected" if db_ok else "error",
                "demo_mode": getattr(settings, "DEMO_MODE", True),
                "timestamp": timezone.now().isoformat(),
                "version": "1.0.0",
            }
        )


class DashboardOverviewView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        india_indices = Instrument.objects.select_related(
            "exchange", "exchange__market", "company", "quote"
        ).filter(exchange__market__code="IN", instrument_type="INDEX", is_active=True)
        us_indices = Instrument.objects.select_related(
            "exchange", "exchange__market", "company", "quote"
        ).filter(exchange__market__code="US", instrument_type="INDEX", is_active=True)

        fx = CurrencyRate.objects.filter(
            base_currency="USD", quote_currency="INR"
        ).first()
        gold = GoldObservation.objects.order_by("-date").first()

        equities = Instrument.objects.select_related(
            "exchange", "exchange__market", "company", "quote"
        ).filter(instrument_type="EQUITY", quote__isnull=False, is_active=True)

        gainers = equities.order_by("-quote__change_pct")[:6]
        losers = equities.order_by("quote__change_pct")[:6]
        volume_leaders = equities.order_by("-quote__volume")[:6]
        most_active = sorted(
            list(equities[:30]),
            key=lambda e: float(e.quote.price) * float(e.quote.volume),
            reverse=True,
        )[:6]

        # Market breadth & sector performance
        all_eq = list(equities)
        advancers = sum(1 for e in all_eq if float(e.quote.change_pct) > 0)
        decliners = sum(1 for e in all_eq if float(e.quote.change_pct) < 0)
        unchanged = len(all_eq) - advancers - decliners

        sector_buckets: dict[str, list[float]] = defaultdict(list)
        for e in all_eq:
            sec = e.company.sector if e.company else "Other"
            sector_buckets[sec].append(float(e.quote.change_pct))
        sector_performance = [
            {
                "sector": sec,
                "avg_change_pct": round(sum(vals) / len(vals), 2),
                "constituents": len(vals),
            }
            for sec, vals in sorted(
                sector_buckets.items(),
                key=lambda kv: sum(kv[1]) / len(kv[1]),
                reverse=True,
            )
        ]

        headlines = NewsArticle.objects.select_related("sentiment").prefetch_related(
            "instrument_links__instrument__exchange"
        )[:6]
        events = CorporateAction.objects.select_related(
            "instrument", "instrument__exchange"
        )[:6]
        recent_forecasts = ForecastRecord.objects.select_related(
            "instrument", "instrument__exchange", "evaluation"
        )[:5]

        portfolio_summary = None
        watchlist_summary = None
        watchlist_movers = []
        if request.user.is_authenticated:
            port = Portfolio.objects.filter(user=request.user).first()
            if port:
                portfolio_summary = compute_portfolio_summary(port)
            wls = Watchlist.objects.filter(user=request.user).prefetch_related(
                "items__instrument__exchange", "items__instrument__quote", "items__instrument__company"
            )[:3]
            watchlist_summary = WatchlistSerializer(wls, many=True).data
            seen_wl_ids: set[int] = set()
            wl_insts = []
            for wl in wls:
                for item in wl.items.all():
                    if item.instrument_id not in seen_wl_ids:
                        seen_wl_ids.add(item.instrument_id)
                        wl_insts.append(item.instrument)
            wl_insts.sort(
                key=lambda x: abs(float(x.quote.change_pct)) if hasattr(x, "quote") and x.quote else 0.0,
                reverse=True,
            )
            watchlist_movers = InstrumentListSerializer(wl_insts[:6], many=True).data

        ticker_syms = ["NIFTY50", "SENSEX", "NIFTYBANK", "SP500", "IXIC", "DJI"]
        ticker_insts = list(
            Instrument.objects.select_related("exchange", "exchange__market", "company", "quote")
            .filter(symbol__in=ticker_syms, is_active=True)
        )
        order_idx = {s: i for i, s in enumerate(ticker_syms)}
        ticker_insts.sort(key=lambda inst: order_idx.get(inst.symbol, 99))

        return Response(
            {
                "demo_mode": getattr(settings, "DEMO_MODE", True),
                "generated_at": timezone.now().isoformat(),
                "indian_market_status": get_indian_market_status(),
                "freshness": {
                    "label": "DEMO SAMPLE SNAPSHOT (Delayed / Simulated)"
                    if getattr(settings, "DEMO_MODE", True)
                    else "Configured Provider Feed",
                    "last_quote_as_of": all_eq[0].quote.as_of.isoformat() if all_eq else None,
                },
                "ticker_instruments": InstrumentListSerializer(ticker_insts, many=True).data,
                "default_india_watchlist": InstrumentListSerializer(
                    list(
                        equities.filter(exchange__code="NSE").order_by("symbol")[:5]
                    ),
                    many=True,
                ).data,
                "india_indices": InstrumentListSerializer(india_indices, many=True).data,
                "us_indices": InstrumentListSerializer(us_indices, many=True).data,
                "usd_inr": CurrencyRateSerializer(fx).data if fx else None,
                "gold_snapshot": {
                    "city": gold.city,
                    "date": str(gold.date),
                    "intl_spot_usd_per_oz": float(gold.intl_spot_usd_per_oz),
                    "domestic_24k_per_10g_inr": float(gold.domestic_24k_per_10g_inr),
                    "domestic_22k_per_10g_inr": float(gold.domestic_22k_per_10g_inr),
                    "source": gold.source,
                    "is_demo_data": gold.is_demo_data,
                    "observed_at": gold.observed_at.isoformat(),
                }
                if gold
                else None,
                "gainers": InstrumentListSerializer(gainers, many=True).data,
                "losers": InstrumentListSerializer(losers, many=True).data,
                "volume_leaders": InstrumentListSerializer(volume_leaders, many=True).data,
                "most_active": InstrumentListSerializer(most_active, many=True).data,
                "watchlist_movers": watchlist_movers,
                "market_breadth": {
                    "advancers": advancers,
                    "decliners": decliners,
                    "unchanged": unchanged,
                    "total_tracked": len(all_eq),
                },
                "sector_performance": sector_performance,
                "latest_headlines": NewsArticleSerializer(headlines, many=True).data,
                "upcoming_events": CorporateActionSerializer(events, many=True).data,
                "recent_forecasts": ForecastRecordSerializer(recent_forecasts, many=True).data,
                "portfolio_summary": portfolio_summary,
                "watchlist_summary": watchlist_summary,
            }
        )


class InstrumentListView(APIView):
    def get(self, request):
        qs = Instrument.objects.select_related(
            "exchange", "exchange__market", "company", "quote"
        ).filter(is_active=True)

        market = request.query_params.get("market")
        if market:
            qs = qs.filter(exchange__market__code__iexact=market)

        exchange = request.query_params.get("exchange")
        if exchange:
            qs = qs.filter(exchange__code__iexact=exchange)

        inst_type = request.query_params.get("instrument_type")
        if inst_type:
            qs = qs.filter(instrument_type__iexact=inst_type)

        sector = request.query_params.get("sector")
        if sector:
            qs = qs.filter(company__sector__iexact=sector)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(symbol__icontains=search)
                | Q(display_name__icontains=search)
                | Q(isin__icontains=search)
                | Q(company__name__icontains=search)
            )

        min_price = request.query_params.get("min_price")
        if min_price:
            qs = qs.filter(quote__price__gte=float(min_price))
        max_price = request.query_params.get("max_price")
        if max_price:
            qs = qs.filter(quote__price__lte=float(max_price))
        min_vol = request.query_params.get("min_volume")
        if min_vol:
            qs = qs.filter(quote__volume__gte=int(min_vol))

        sort = request.query_params.get("sort", "symbol")
        sort_map = {
            "symbol": "symbol",
            "-change_pct": "-quote__change_pct",
            "change_pct": "quote__change_pct",
            "-volume": "-quote__volume",
            "-market_cap": "-quote__market_cap",
            "-price": "-quote__price",
        }
        qs = qs.order_by(sort_map.get(sort, "symbol"))

        include_ratios = request.query_params.get("include_ratios") == "1"
        max_pe = request.query_params.get("max_pe")
        min_roe = request.query_params.get("min_roe")
        max_de = request.query_params.get("max_de")
        min_div_yield = request.query_params.get("min_div_yield")
        min_rev_growth = request.query_params.get("min_rev_growth")

        items_list = list(qs)
        serialized = InstrumentListSerializer(items_list, many=True).data

        if include_ratios or any([max_pe, min_roe, max_de, min_div_yield, min_rev_growth]):
            filtered = []
            for inst, row in zip(items_list, serialized):
                ratios_res = compute_instrument_ratios(inst)
                rmap = {r["key"]: r["value"] for r in ratios_res.get("ratios", [])}
                row["ratios_summary"] = {
                    "pe_ratio": rmap.get("pe_ratio"),
                    "pb_ratio": rmap.get("pb_ratio"),
                    "roe": rmap.get("roe"),
                    "debt_to_equity": rmap.get("debt_to_equity"),
                    "dividend_yield": rmap.get("dividend_yield"),
                    "revenue_growth": rmap.get("revenue_growth"),
                    "earnings_growth": rmap.get("earnings_growth"),
                }
                if max_pe and (rmap.get("pe_ratio") is None or rmap["pe_ratio"] > float(max_pe)):
                    continue
                if min_roe and (rmap.get("roe") is None or rmap["roe"] < float(min_roe)):
                    continue
                if max_de and (rmap.get("debt_to_equity") is None or rmap["debt_to_equity"] > float(max_de)):
                    continue
                if min_div_yield and (rmap.get("dividend_yield") is None or rmap["dividend_yield"] < float(min_div_yield)):
                    continue
                if min_rev_growth and (rmap.get("revenue_growth") is None or rmap["revenue_growth"] < float(min_rev_growth)):
                    continue
                filtered.append(row)
            serialized = filtered

        return Response({"count": len(serialized), "results": serialized})


class BatchQuotesView(APIView):
    """Batched normalized quotes endpoint for shared frontend polling fallback."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        ids_raw = request.query_params.get("ids", "")
        ids = [int(x) for x in ids_raw.split(",") if x.strip().isdigit()]
        simulate_tick = request.query_params.get("simulate_tick", "0") in {"1", "true", "yes"}
        updates = get_batch_quotes(ids, simulate_demo_tick=simulate_tick)
        return Response(
            {
                "demo_mode": getattr(settings, "DEMO_MODE", True),
                "count": len(updates),
                "updates": updates,
                "timestamp": timezone.now().isoformat(),
            }
        )


class ComparePricesView(APIView):
    """Return aligned normalized % return series for 2-6 instruments without fabricating missing bars."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        ids_raw = request.query_params.get("ids", "")
        ids = [int(x) for x in ids_raw.split(",") if x.strip().isdigit()][:6]
        days = min(int(request.query_params.get("days", "90")), 365)
        if not ids:
            return Response({"series": [], "instruments": []})

        instruments = list(
            Instrument.objects.select_related("exchange").filter(id__in=ids)
        )
        date_map: dict[str, dict] = {}
        inst_meta = []
        for inst in instruments:
            inst_meta.append(
                {
                    "id": inst.id,
                    "symbol": inst.symbol,
                    "exchange": inst.exchange.code,
                    "key": f"{inst.exchange.code}:{inst.symbol}",
                }
            )
            bars = list(
                HistoricalPrice.objects.filter(instrument=inst, timeframe="1D")
                .order_by("-date")[:days]
            )
            bars.reverse()
            if not bars:
                continue
            base_close = float(bars[0].close)
            if base_close <= 0:
                continue
            key = f"{inst.exchange.code}:{inst.symbol}"
            for b in bars:
                d_str = str(b.date)
                if d_str not in date_map:
                    date_map[d_str] = {"date": d_str}
                date_map[d_str][key] = round(((float(b.close) / base_close) - 1.0) * 100.0, 2)

        series = [date_map[d] for d in sorted(date_map.keys())]
        return Response({"instruments": inst_meta, "days": days, "series": series})


class InstrumentDetailView(APIView):
    def get(self, request, pk: int):
        inst = get_object_or_404(
            Instrument.objects.select_related(
                "company", "exchange", "exchange__market", "quote"
            ),
            pk=pk,
        )
        data = InstrumentDetailSerializer(inst).data
        sibling_listings = []
        if inst.company:
            siblings = Instrument.objects.select_related("exchange", "quote").filter(
                company=inst.company
            ).exclude(pk=inst.pk)
            sibling_listings = InstrumentListSerializer(siblings, many=True).data

        actions = CorporateAction.objects.filter(instrument=inst)[:10]
        data["other_exchange_listings"] = sibling_listings
        data["corporate_actions"] = CorporateActionSerializer(actions, many=True).data
        return Response(data)


class InstrumentPricesView(APIView):
    def get(self, request, pk: int):
        inst = get_object_or_404(Instrument, pk=pk)
        days = min(int(request.query_params.get("days", "252")), 1500)
        timeframe = request.query_params.get("timeframe", "1D").upper()
        bars = list(
            HistoricalPrice.objects.filter(instrument=inst, timeframe=timeframe).order_by(
                "-date"
            )[:days]
        )
        bars.reverse()
        return Response(
            {
                "instrument_id": inst.id,
                "symbol": inst.symbol,
                "exchange": inst.exchange.code,
                "currency": inst.currency,
                "timeframe": timeframe,
                "count": len(bars),
                "is_demo_data": inst.is_demo_data,
                "results": HistoricalPriceSerializer(bars, many=True).data,
            }
        )


class InstrumentFundamentalsView(APIView):
    def get(self, request, pk: int):
        inst = get_object_or_404(Instrument.objects.select_related("company"), pk=pk)
        if not inst.company:
            return Response(
                {
                    "instrument_id": inst.id,
                    "available": False,
                    "annual": [],
                    "quarterly": [],
                }
            )
        annual = FinancialStatement.objects.filter(
            company=inst.company, period_type="ANNUAL"
        ).order_by("-period_end_date")
        quarterly = FinancialStatement.objects.filter(
            company=inst.company, period_type="QUARTERLY"
        ).order_by("-period_end_date")
        return Response(
            {
                "instrument_id": inst.id,
                "company_name": inst.company.name,
                "currency": inst.company.reporting_currency,
                "available": annual.exists() or quarterly.exists(),
                "note": "Annual and quarterly financial statements are displayed in strictly separated tables.",
                "annual": FinancialStatementSerializer(annual, many=True).data,
                "quarterly": FinancialStatementSerializer(quarterly, many=True).data,
            }
        )


class InstrumentRatiosView(APIView):
    def get(self, request, pk: int):
        inst = get_object_or_404(
            Instrument.objects.select_related("company", "exchange", "quote"), pk=pk
        )
        # Compute simple sector peer benchmarks when peers exist
        benchmarks: dict[str, float] = {}
        if inst.company:
            peers = (
                Instrument.objects.select_related("company", "exchange", "quote")
                .filter(company__sector=inst.company.sector, instrument_type="EQUITY")
                .exclude(pk=inst.pk)[:5]
            )
            bucket: dict[str, list[float]] = defaultdict(list)
            for p in peers:
                pr = compute_instrument_ratios(p)
                for r in pr.get("ratios", []):
                    if r["value"] is not None:
                        bucket[r["key"]].append(r["value"])
            benchmarks = {k: sum(v) / len(v) for k, v in bucket.items() if v}

        return Response(compute_instrument_ratios(inst, sector_benchmarks=benchmarks))


class ProviderStatusView(APIView):
    def get(self, request):
        configs = ProviderConfig.objects.all().order_by("name")
        logs = DataIngestionLog.objects.all()[:20]
        return Response(
            {
                "demo_mode": getattr(settings, "DEMO_MODE", True),
                "providers": ProviderConfigSerializer(configs, many=True).data,
                "recent_logs": DataIngestionLogSerializer(logs, many=True).data,
            }
        )
