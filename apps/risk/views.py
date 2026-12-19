import numpy as np
import pandas as pd
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.market_data.models import HistoricalPrice, Instrument
from apps.portfolio.models import Portfolio
from apps.portfolio.services import compute_portfolio_summary
from .metrics import compute_return_risk_metrics, compute_stress_scenarios


class StockRiskAnalysisView(APIView):
    def get(self, request, instrument_id: int):
        instrument = get_object_or_404(
            Instrument.objects.select_related("exchange", "exchange__market", "quote"),
            pk=instrument_id,
        )
        bars = list(
            HistoricalPrice.objects.filter(instrument=instrument, timeframe="1D")
            .order_by("date")
            .values("date", "open", "high", "low", "close", "volume")
        )
        bench_symbol = request.query_params.get(
            "benchmark",
            "NIFTY50" if instrument.exchange.market.code == "IN" else "SP500",
        )
        bench_bars = list(
            HistoricalPrice.objects.filter(
                instrument__symbol=bench_symbol, timeframe="1D"
            )
            .order_by("date")
            .values("date", "open", "high", "low", "close", "volume")
        )
        rf = 6.5 if instrument.currency == "INR" else 4.25
        metrics = compute_return_risk_metrics(bars, bench_bars, risk_free_rate_annual_pct=rf)

        shocks_raw = request.query_params.get("shocks", "5,10,20")
        shocks = [float(x) for x in shocks_raw.split(",") if x.strip()]
        base_val = float(request.query_params.get("position_value", "100000"))
        fx_shock = float(request.query_params.get("fx_shock_pct", "0"))

        stress = compute_stress_scenarios(
            base_value=base_val,
            beta=metrics.get("beta"),
            shocks_pct=shocks,
            currency=instrument.currency,
            fx_shock_pct=fx_shock,
        )
        return Response(
            {
                "instrument_id": instrument.id,
                "symbol": instrument.symbol,
                "exchange": instrument.exchange.code,
                "currency": instrument.currency,
                "benchmark_symbol": bench_symbol,
                "risk_free_rate_pct": rf,
                "metrics": metrics,
                "stress_scenarios": stress,
                "disclaimer": (
                    "Historical risk statistics and hypothetical stress scenarios are descriptive tools, "
                    "not predictions or guarantees of future losses."
                ),
            }
        )


class RiskAnalysisPostView(APIView):
    """Supports POST /api/v1/analysis/risk/ or /api/v1/risk/analyze/ for stock or portfolio risk."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        instrument_id = request.data.get("instrument_id")
        portfolio_id = request.data.get("portfolio_id")
        shocks = request.data.get("shocks", [5, 10, 20])
        fx_shock = float(request.data.get("fx_shock_pct", 0.0))

        if portfolio_id:
            if not request.user.is_authenticated:
                return Response(
                    {"detail": "Authentication required to analyze private portfolios."},
                    status=status.HTTP_401_UNAUTHORIZED,
                )
            portfolio = get_object_or_404(Portfolio, pk=portfolio_id)
            if portfolio.user_id != request.user.id:
                return Response(
                    {"detail": "You do not have permission to access this portfolio."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            summary = compute_portfolio_summary(portfolio)
            holdings = summary["holdings"]
            if not holdings:
                return Response(
                    {
                        "available": False,
                        "reason": "Portfolio has no open holdings to compute risk metrics.",
                        "stress_scenarios": [],
                    }
                )
            # Build weighted portfolio return series & correlation matrix
            series_dict = {}
            weights = {}
            total_mkt_val = sum(h["market_value"] for h in holdings)
            for h in holdings:
                bars = list(
                    HistoricalPrice.objects.filter(
                        instrument_id=h["instrument_id"], timeframe="1D"
                    )
                    .order_by("date")
                    .values("date", "close")
                )
                if len(bars) >= 20:
                    s = pd.DataFrame(bars)
                    s["close"] = s["close"].astype(float)
                    s = s.set_index("date")["close"].pct_change().dropna()
                    key = f"{h['exchange']}:{h['symbol']}"
                    series_dict[key] = s
                    weights[key] = (h["market_value"] / total_mkt_val) if total_mkt_val > 0 else 0.0

            corr_matrix = {}
            portfolio_vol = None
            portfolio_var_95 = None
            portfolio_cvar_95 = None
            portfolio_max_dd = None
            if series_dict:
                ret_df = pd.DataFrame(series_dict).dropna()
                if len(ret_df) >= 15:
                    corr_df = ret_df.corr().round(3)
                    corr_matrix = {
                        col: {row: float(corr_df.loc[row, col]) for row in corr_df.index}
                        for col in corr_df.columns
                    }
                    w_vec = np.array([weights[c] for c in ret_df.columns])
                    port_rets = ret_df.values @ w_vec
                    portfolio_vol = round(float(np.std(port_rets, ddof=1) * np.sqrt(252) * 100), 2)
                    p_var = float(np.percentile(port_rets, 5))
                    p_cvar = float(port_rets[port_rets <= p_var].mean()) if np.any(port_rets <= p_var) else p_var
                    portfolio_var_95 = round(p_var * 100, 2)
                    portfolio_cvar_95 = round(p_cvar * 100, 2)
                    cum = np.cumprod(1.0 + port_rets)
                    peak = np.maximum.accumulate(cum)
                    portfolio_max_dd = round(float(np.min((cum - peak) / peak) * 100), 2)

            stress = compute_stress_scenarios(
                base_value=summary["total_market_value"],
                beta=1.0,
                shocks_pct=[float(s) for s in shocks],
                currency=portfolio.base_currency,
                fx_shock_pct=fx_shock,
            )
            return Response(
                {
                    "available": True,
                    "scope": "portfolio",
                    "portfolio_id": portfolio.id,
                    "portfolio_name": portfolio.name,
                    "currency": portfolio.base_currency,
                    "total_market_value": summary["total_market_value"],
                    "portfolio_metrics": {
                        "annualized_volatility_pct": portfolio_vol,
                        "max_drawdown_pct": portfolio_max_dd,
                        "var_95_1d_pct": portfolio_var_95,
                        "cvar_95_1d_pct": portfolio_cvar_95,
                        "hhi_concentration": summary["concentration_hhi"],
                    },
                    "sector_exposure": summary["sector_exposure"],
                    "currency_exposure": summary["currency_exposure"],
                    "correlation_matrix": corr_matrix,
                    "stress_scenarios": stress,
                    "disclaimer": (
                        "Historical risk estimates and hypothetical stress tests do not guarantee future losses."
                    ),
                }
            )

        if not instrument_id:
            return Response(
                {"detail": "Provide either instrument_id or portfolio_id."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        instrument = get_object_or_404(
            Instrument.objects.select_related("exchange", "exchange__market"), pk=instrument_id
        )
        bars = list(
            HistoricalPrice.objects.filter(instrument=instrument, timeframe="1D")
            .order_by("date")
            .values("date", "open", "high", "low", "close", "volume")
        )
        bench_symbol = "NIFTY50" if instrument.exchange.market.code == "IN" else "SP500"
        bench_bars = list(
            HistoricalPrice.objects.filter(instrument__symbol=bench_symbol, timeframe="1D")
            .order_by("date")
            .values("date", "open", "high", "low", "close", "volume")
        )
        rf = 6.5 if instrument.currency == "INR" else 4.25
        metrics = compute_return_risk_metrics(bars, bench_bars, risk_free_rate_annual_pct=rf)
        pos_val = float(request.data.get("position_value", 100000))
        stress = compute_stress_scenarios(
            base_value=pos_val,
            beta=metrics.get("beta"),
            shocks_pct=[float(s) for s in shocks],
            currency=instrument.currency,
            fx_shock_pct=fx_shock,
        )
        return Response(
            {
                "available": metrics.get("available", False),
                "scope": "instrument",
                "instrument_id": instrument.id,
                "symbol": instrument.symbol,
                "exchange": instrument.exchange.code,
                "currency": instrument.currency,
                "benchmark_symbol": bench_symbol,
                "metrics": metrics,
                "stress_scenarios": stress,
                "disclaimer": (
                    "Historical risk estimates and hypothetical stress tests do not guarantee future losses."
                ),
            }
        )
