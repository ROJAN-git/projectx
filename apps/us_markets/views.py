from datetime import datetime, time
from zoneinfo import ZoneInfo
from django.db.models import Q
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.fundamentals.ratios import compute_instrument_ratios
from apps.market_data.models import CorporateAction, Instrument
from apps.market_data.serializers import CorporateActionSerializer, InstrumentListSerializer


def get_us_market_session() -> dict:
    """Compute current US equities session state in America/New_York timezone."""
    now_et = datetime.now(ZoneInfo("America/New_York"))
    weekday = now_et.weekday()
    t = now_et.time()
    if weekday >= 5:
        status = "CLOSED (Weekend)"
    elif time(4, 0) <= t < time(9, 30):
        status = "PRE_MARKET"
    elif time(9, 30) <= t < time(16, 0):
        status = "REGULAR_SESSION"
    elif time(16, 0) <= t < time(20, 0):
        status = "AFTER_HOURS"
    else:
        status = "CLOSED"
    return {
        "timezone": "America/New_York",
        "local_time": now_et.isoformat(),
        "session_status": status,
        "regular_hours": "09:30 - 16:00 ET",
        "extended_hours": "Pre-market 04:00-09:30 ET; After-hours 16:00-20:00 ET",
    }


class USIndicesView(APIView):
    def get(self, request):
        qs = (
            Instrument.objects.select_related("exchange", "exchange__market", "company", "quote")
            .filter(
                exchange__market__code="US",
                instrument_type__in=["INDEX", "ETF"],
                is_active=True,
            )
            .order_by("instrument_type", "symbol")
        )
        return Response(
            {
                "market": "United States",
                "currency": "USD",
                "session": get_us_market_session(),
                "results": InstrumentListSerializer(qs, many=True).data,
            }
        )


class USStocksView(APIView):
    def get(self, request):
        qs = Instrument.objects.select_related(
            "exchange", "exchange__market", "company", "quote"
        ).filter(
            exchange__market__code="US",
            instrument_type="EQUITY",
            is_active=True,
        )

        exchange = request.query_params.get("exchange")
        if exchange and exchange.upper() in {"NYSE", "NASDAQ"}:
            qs = qs.filter(exchange__code=exchange.upper())

        sector = request.query_params.get("sector")
        if sector:
            qs = qs.filter(company__sector__iexact=sector)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(symbol__icontains=search)
                | Q(display_name__icontains=search)
                | Q(company__name__icontains=search)
            )

        sort = request.query_params.get("sort", "symbol")
        sort_map = {
            "symbol": "symbol",
            "-change_pct": "-quote__change_pct",
            "-market_cap": "-quote__market_cap",
            "-volume": "-quote__volume",
        }
        qs = qs.order_by(sort_map.get(sort, "symbol"))

        items = []
        for inst in qs:
            serialized = InstrumentListSerializer(inst).data
            ratios_payload = compute_instrument_ratios(inst)
            ratio_lookup = {
                r["key"]: r["value"] for r in ratios_payload.get("ratios", [])
            }
            serialized["key_metrics"] = {
                "pe_ratio": ratio_lookup.get("pe_ratio"),
                "forward_pe": ratio_lookup.get("forward_pe"),
                "ps_ratio": ratio_lookup.get("ps_ratio"),
                "pb_ratio": ratio_lookup.get("pb_ratio"),
                "roe": ratio_lookup.get("roe"),
                "roic": ratio_lookup.get("roic"),
                "gross_margin": ratio_lookup.get("gross_margin"),
                "operating_margin": ratio_lookup.get("operating_margin"),
                "net_margin": ratio_lookup.get("net_margin"),
                "debt_to_equity": ratio_lookup.get("debt_to_equity"),
                "interest_coverage": ratio_lookup.get("interest_coverage"),
                "eps": ratio_lookup.get("eps"),
                "revenue_growth": ratio_lookup.get("revenue_growth"),
                "earnings_growth": ratio_lookup.get("earnings_growth"),
                "dividend_yield": ratio_lookup.get("dividend_yield"),
                "dividend_payout_ratio": ratio_lookup.get("dividend_payout_ratio"),
            }
            items.append(serialized)

        sectors = sorted(
            set(
                Instrument.objects.filter(
                    exchange__market__code="US", instrument_type="EQUITY"
                )
                .exclude(company__isnull=True)
                .values_list("company__sector", flat=True)
            )
        )
        events = CorporateAction.objects.select_related(
            "instrument", "instrument__exchange"
        ).filter(instrument__exchange__market__code="US")[:15]

        return Response(
            {
                "market": "United States (NYSE & Nasdaq)",
                "currency": "USD",
                "session": get_us_market_session(),
                "count": len(items),
                "sectors": sectors,
                "events": CorporateActionSerializer(events, many=True).data,
                "results": items,
            }
        )


class USSessionView(APIView):
    def get(self, request):
        return Response(get_us_market_session())
