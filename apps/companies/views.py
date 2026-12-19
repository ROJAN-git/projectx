from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.fundamentals.models import FinancialStatement
from apps.fundamentals.ratios import compute_instrument_ratios
from apps.market_data.models import CurrencyRate, HistoricalPrice, Instrument
from apps.risk.metrics import compute_return_risk_metrics


class CompanyComparisonView(APIView):
    """Compare 2 to 10 instruments side-by-side with optional currency normalization."""

    def post(self, request):
        instrument_ids = request.data.get("instrument_ids", [])
        normalize_currency = (request.data.get("normalize_currency") or "").upper()
        ranking_weights = request.data.get(
            "weights",
            {"profitability": 0.35, "growth": 0.25, "valuation": 0.20, "strength": 0.20},
        )

        if not isinstance(instrument_ids, list) or not (2 <= len(instrument_ids) <= 10):
            return Response(
                {"detail": "Provide between 2 and 10 instrument_ids to compare."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        instruments = list(
            Instrument.objects.select_related(
                "company", "exchange", "exchange__market", "quote"
            ).filter(id__in=instrument_ids)
        )
        if len(instruments) < 2:
            return Response(
                {"detail": "At least 2 valid instruments are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        fx_obj = CurrencyRate.objects.filter(base_currency="USD", quote_currency="INR").first()
        usd_inr = float(fx_obj.rate) if fx_obj else 84.65

        rows = []
        sectors = set()
        for inst in instruments:
            quote = getattr(inst, "quote", None)
            price = float(quote.price) if quote else None
            mkt_cap = float(quote.market_cap) if (quote and quote.market_cap) else None

            factor = 1.0
            display_currency = inst.currency
            if normalize_currency in {"INR", "USD"} and inst.currency != normalize_currency:
                if inst.currency == "USD" and normalize_currency == "INR":
                    factor = usd_inr
                elif inst.currency == "INR" and normalize_currency == "USD":
                    factor = 1.0 / usd_inr
                display_currency = normalize_currency

            ratios_data = compute_instrument_ratios(inst)
            rmap = {r["key"]: r["value"] for r in ratios_data.get("ratios", [])}

            latest_stmt = (
                FinancialStatement.objects.filter(
                    company=inst.company, period_type="ANNUAL"
                )
                .order_by("-period_end_date")
                .first()
                if inst.company
                else None
            )
            fcf = (
                float(latest_stmt.free_cash_flow) * factor
                if (latest_stmt and latest_stmt.free_cash_flow is not None)
                else None
            )

            bars = list(
                HistoricalPrice.objects.filter(instrument=inst, timeframe="1D")
                .order_by("date")
                .values("date", "open", "high", "low", "close", "volume")
            )
            bench_symbol = "NIFTY50" if inst.exchange.market.code == "IN" else "SP500"
            bench_bars = list(
                HistoricalPrice.objects.filter(instrument__symbol=bench_symbol, timeframe="1D")
                .order_by("date")
                .values("date", "open", "high", "low", "close", "volume")
            )
            risk = compute_return_risk_metrics(bars, bench_bars)

            # Configurable peer score (descriptive only)
            prof_s = min(100.0, max(0.0, (rmap.get("roe") or 10.0) * 3.0))
            growth_s = min(100.0, max(0.0, 40.0 + (rmap.get("revenue_growth") or 0.0) * 2.0))
            pe = rmap.get("pe_ratio")
            val_s = max(10.0, min(95.0, 100.0 - pe * 1.5)) if pe else 50.0
            de = rmap.get("debt_to_equity")
            str_s = max(10.0, min(95.0, 90.0 - de * 25.0)) if de is not None else 50.0

            w_sum = (
                float(ranking_weights.get("profitability", 0.35))
                + float(ranking_weights.get("growth", 0.25))
                + float(ranking_weights.get("valuation", 0.20))
                + float(ranking_weights.get("strength", 0.20))
            ) or 1.0
            peer_score = round(
                (
                    prof_s * float(ranking_weights.get("profitability", 0.35))
                    + growth_s * float(ranking_weights.get("growth", 0.25))
                    + val_s * float(ranking_weights.get("valuation", 0.20))
                    + str_s * float(ranking_weights.get("strength", 0.20))
                )
                / w_sum,
                1,
            )

            sector = inst.company.sector if inst.company else "Other"
            sectors.add(sector)

            rows.append(
                {
                    "instrument_id": inst.id,
                    "symbol": inst.symbol,
                    "display_name": inst.display_name,
                    "exchange": inst.exchange.code,
                    "sector": sector,
                    "original_currency": inst.currency,
                    "display_currency": display_currency,
                    "period_label": ratios_data.get("period_label"),
                    "price": round(price * factor, 2) if price is not None else None,
                    "market_cap": round(mkt_cap * factor, 2) if mkt_cap is not None else None,
                    "revenue_growth": rmap.get("revenue_growth"),
                    "earnings_growth": rmap.get("earnings_growth"),
                    "eps": round(rmap["eps"] * factor, 2) if rmap.get("eps") is not None else None,
                    "roe": rmap.get("roe"),
                    "roic": rmap.get("roic"),
                    "pe_ratio": rmap.get("pe_ratio"),
                    "pb_ratio": rmap.get("pb_ratio"),
                    "ps_ratio": rmap.get("ps_ratio"),
                    "ev_ebitda": rmap.get("ev_ebitda"),
                    "gross_margin": rmap.get("gross_margin"),
                    "operating_margin": rmap.get("operating_margin"),
                    "net_margin": rmap.get("net_margin"),
                    "debt_to_equity": rmap.get("debt_to_equity"),
                    "free_cash_flow": round(fcf, 2) if fcf is not None else None,
                    "dividend_yield": rmap.get("dividend_yield"),
                    "dividend_payout_ratio": rmap.get("dividend_payout_ratio"),
                    "period_return_pct": risk.get("total_period_return_pct"),
                    "annualized_volatility_pct": risk.get("annualized_volatility_pct"),
                    "max_drawdown_pct": risk.get("max_drawdown_pct"),
                    "peer_rank_score": peer_score,
                }
            )

        rows.sort(key=lambda r: r["peer_rank_score"], reverse=True)
        for idx, r in enumerate(rows, start=1):
            r["rank"] = idx

        return Response(
            {
                "count": len(rows),
                "normalized_currency": normalize_currency or "NATIVE",
                "usd_inr_rate_used": usd_inr if normalize_currency else None,
                "cross_sector_warning": len(sectors) > 1,
                "comparability_note": (
                    "Valuation ratios such as P/E, P/B, P/S, and EV/EBITDA are NOT directly comparable "
                    "across different industries (e.g., banking vs software vs manufacturing) due to differing "
                    "capital intensity, margin structures, and accounting conventions. "
                    "Peer rankings reflect configured weights on historical metrics and highlight trade-offs, not guarantees."
                ),
                "ranking_weights": ranking_weights,
                "results": rows,
            }
        )
