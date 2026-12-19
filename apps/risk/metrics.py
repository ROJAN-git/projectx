import math
from typing import Any, Optional
import numpy as np
import pandas as pd


def compute_return_risk_metrics(
    bars: list[dict[str, Any]],
    benchmark_bars: Optional[list[dict[str, Any]]] = None,
    risk_free_rate_annual_pct: float = 5.0,
) -> dict[str, Any]:
    """Compute historical volatility, drawdown, Beta, Sharpe, Sortino, VaR, CVaR, and gap risk."""
    if len(bars) < 20:
        return {
            "available": False,
            "reason": "Insufficient historical price observations (minimum 20 daily bars required).",
            "observations": len(bars),
        }

    df = pd.DataFrame(bars).sort_values("date").reset_index(drop=True)
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = df[col].astype(float)

    df["ret"] = df["close"].pct_change()
    rets = df["ret"].dropna()
    if len(rets) < 15:
        return {
            "available": False,
            "reason": "Insufficient return observations after differencing.",
            "observations": len(rets),
        }

    daily_vol = float(rets.std(ddof=1))
    annual_vol = daily_vol * math.sqrt(252)
    mean_daily = float(rets.mean())
    annual_return = mean_daily * 252.0
    rf = risk_free_rate_annual_pct / 100.0
    rf_daily = rf / 252.0

    # Max Drawdown
    cum = (1.0 + rets).cumprod()
    peak = cum.cummax()
    drawdown = (cum - peak) / peak
    max_drawdown = float(drawdown.min())

    # Downside deviation & Sortino
    downside = rets[rets < rf_daily] - rf_daily
    downside_dev_daily = float(np.sqrt((downside**2).mean())) if len(downside) > 0 else 0.0
    downside_dev_annual = downside_dev_daily * math.sqrt(252)

    sharpe = (annual_return - rf) / annual_vol if annual_vol > 0 else None
    sortino = (annual_return - rf) / downside_dev_annual if downside_dev_annual > 0 else None

    # Historical VaR & CVaR (95% and 99% 1-day loss magnitudes, shown as negative % returns)
    var_95 = float(np.percentile(rets, 5))
    var_99 = float(np.percentile(rets, 1))
    tail_95 = rets[rets <= var_95]
    cvar_95 = float(tail_95.mean()) if len(tail_95) > 0 else var_95

    # Beta vs Benchmark
    beta = None
    corr = None
    if benchmark_bars and len(benchmark_bars) >= 20:
        bdf = pd.DataFrame(benchmark_bars).sort_values("date").reset_index(drop=True)
        bdf["close"] = bdf["close"].astype(float)
        bdf["b_ret"] = bdf["close"].pct_change()
        merged = pd.merge(
            df[["date", "ret"]], bdf[["date", "b_ret"]], on="date", how="inner"
        ).dropna()
        if len(merged) >= 15:
            var_b = float(merged["b_ret"].var(ddof=1))
            if var_b > 0:
                cov = float(merged["ret"].cov(merged["b_ret"]))
                beta = cov / var_b
                corr = float(merged["ret"].corr(merged["b_ret"]))

    # Gap & overnight risk
    prev_close = df["close"].shift(1)
    gaps = ((df["open"] - prev_close) / prev_close.replace(0, np.nan)).dropna()
    avg_abs_gap_pct = float(gaps.abs().mean() * 100) if len(gaps) > 0 else None
    max_down_gap_pct = float(gaps.min() * 100) if len(gaps) > 0 else None

    # Liquidity indicator
    avg_vol_20 = float(df["volume"].tail(20).mean())
    latest_close = float(df["close"].iloc[-1])
    avg_turnover_20 = avg_vol_20 * latest_close

    # Total period return
    total_return_pct = ((latest_close / float(df["close"].iloc[0])) - 1.0) * 100 if float(df["close"].iloc[0]) > 0 else None

    return {
        "available": True,
        "observations": len(rets),
        "latest_close": round(latest_close, 2),
        "total_period_return_pct": round(total_return_pct, 2) if total_return_pct is not None else None,
        "daily_volatility_pct": round(daily_vol * 100, 3),
        "annualized_volatility_pct": round(annual_vol * 100, 2),
        "annualized_return_pct": round(annual_return * 100, 2),
        "max_drawdown_pct": round(max_drawdown * 100, 2),
        "beta": round(beta, 3) if beta is not None else None,
        "benchmark_correlation": round(corr, 3) if corr is not None else None,
        "sharpe_ratio": round(sharpe, 2) if sharpe is not None else None,
        "sortino_ratio": round(sortino, 2) if sortino is not None else None,
        "downside_deviation_annual_pct": round(downside_dev_annual * 100, 2),
        "var_95_1d_pct": round(var_95 * 100, 2),
        "var_99_1d_pct": round(var_99 * 100, 2),
        "cvar_95_1d_pct": round(cvar_95 * 100, 2),
        "avg_abs_overnight_gap_pct": round(avg_abs_gap_pct, 3) if avg_abs_gap_pct is not None else None,
        "worst_overnight_gap_pct": round(max_down_gap_pct, 2) if max_down_gap_pct is not None else None,
        "avg_daily_volume_20d": int(avg_vol_20),
        "avg_daily_turnover_20d": round(avg_turnover_20, 2),
        "explanations": {
            "volatility": "Standard deviation of historical daily returns scaled by sqrt(252). Measures dispersion, not direction.",
            "max_drawdown": "Largest historical peak-to-trough percentage decline over the observed sample.",
            "beta": "Estimates historical sensitivity to a market benchmark; it does NOT predict exact future returns.",
            "sharpe_ratio": f"Excess annualized return over {risk_free_rate_annual_pct}% risk-free assumption divided by annualized volatility.",
            "sortino_ratio": "Similar to Sharpe ratio, but penalizes only downside volatility below the risk-free threshold.",
            "var_cvar": "Historical 1-day Value at Risk (95%/99%) and Conditional VaR (average loss in the worst 5% of days). Past tail losses do not bound future extremes.",
        },
    }


def compute_stress_scenarios(
    base_value: float,
    beta: Optional[float],
    shocks_pct: list[float],
    currency: str,
    fx_shock_pct: float = 0.0,
) -> list[dict[str, Any]]:
    """Calculate hypothetical stress-test impact under market shocks."""
    effective_beta = beta if beta is not None else 1.0
    scenarios = []
    for shock in shocks_pct:
        shock_abs = abs(shock)
        est_asset_move_pct = -shock_abs * effective_beta + fx_shock_pct
        impact_amount = base_value * (est_asset_move_pct / 100.0)
        stressed_value = max(0.0, base_value + impact_amount)
        scenarios.append(
            {
                "scenario_label": f"Hypothetical -{shock_abs:.1f}% Market Shock"
                + (f" + {fx_shock_pct:+.1f}% FX Shock" if fx_shock_pct else ""),
                "market_shock_pct": -shock_abs,
                "assumed_beta": round(effective_beta, 3),
                "fx_shock_pct": fx_shock_pct,
                "estimated_impact_pct": round(est_asset_move_pct, 2),
                "estimated_impact_amount": round(impact_amount, 2),
                "projected_value": round(stressed_value, 2),
                "currency": currency,
                "is_hypothetical": True,
            }
        )
    return scenarios
