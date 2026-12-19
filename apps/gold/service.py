from datetime import datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

TROY_OUNCE_TO_GRAMS = 31.1034768


def convert_international_gold_to_inr(
    intl_usd_per_oz: float,
    usd_inr_rate: float,
    import_duty_pct: float = 6.0,
    domestic_premium_pct: float = 0.5,
    gst_pct: float = 3.0,
    making_charge_pct: float = 0.0,
    observed_retail_24k_per_10g: Optional[float] = None,
) -> dict[str, Any]:
    """Transparently convert USD/troy oz gold into indicative Indian 24K & 22K INR quotes.

    Follows exact conversion sequence without double-counting taxes in observed retail quotes.
    """
    if intl_usd_per_oz <= 0 or usd_inr_rate <= 0:
        raise ValueError("International gold price and USD/INR rate must be positive.")

    raw_inr_per_gram = (intl_usd_per_oz * usd_inr_rate) / TROY_OUNCE_TO_GRAMS
    after_duty_per_g = raw_inr_per_gram * (1.0 + import_duty_pct / 100.0)
    after_premium_per_g = after_duty_per_g * (1.0 + domestic_premium_pct / 100.0)
    indicative_24k_per_g_incl_gst = after_premium_per_g * (1.0 + gst_pct / 100.0)
    indicative_22k_per_g_incl_gst = indicative_24k_per_g_incl_gst * (22.0 / 24.0)

    # Jewellery making charges (optional, separated explicitly)
    making_24k_per_g = after_premium_per_g * (making_charge_pct / 100.0)
    making_22k_per_g = (after_premium_per_g * (22.0 / 24.0)) * (making_charge_pct / 100.0)

    jewellery_24k_per_g = (after_premium_per_g + making_24k_per_g) * (1.0 + gst_pct / 100.0)
    jewellery_22k_per_g = ((after_premium_per_g * (22.0 / 24.0)) + making_22k_per_g) * (
        1.0 + gst_pct / 100.0
    )

    spread_vs_observed = None
    if observed_retail_24k_per_10g is not None:
        indicative_10g = indicative_24k_per_g_incl_gst * 10.0
        spread_vs_observed = round(observed_retail_24k_per_10g - indicative_10g, 2)

    return {
        "formula": "(USD_per_oz * USD_INR) / 31.1034768 -> +Import Duty -> +Domestic Premium -> +GST",
        "troy_ounce_grams": TROY_OUNCE_TO_GRAMS,
        "inputs": {
            "intl_usd_per_oz": round(intl_usd_per_oz, 2),
            "usd_inr_rate": round(usd_inr_rate, 4),
            "import_duty_pct": import_duty_pct,
            "domestic_premium_pct": domestic_premium_pct,
            "gst_pct": gst_pct,
            "making_charge_pct": making_charge_pct,
        },
        "step_breakdown_per_gram_inr": {
            "base_before_duty": round(raw_inr_per_gram, 2),
            "after_import_duty": round(after_duty_per_g, 2),
            "after_domestic_premium": round(after_premium_per_g, 2),
            "indicative_24k_incl_gst": round(indicative_24k_per_g_incl_gst, 2),
            "indicative_22k_incl_gst": round(indicative_22k_per_g_incl_gst, 2),
        },
        "indicative_24k": {
            "per_gram_inr": round(indicative_24k_per_g_incl_gst, 2),
            "per_10g_inr": round(indicative_24k_per_g_incl_gst * 10.0, 2),
            "with_making_per_10g_inr": round(jewellery_24k_per_g * 10.0, 2),
        },
        "indicative_22k": {
            "per_gram_inr": round(indicative_22k_per_g_incl_gst, 2),
            "per_10g_inr": round(indicative_22k_per_g_incl_gst * 10.0, 2),
            "with_making_per_10g_inr": round(jewellery_22k_per_g * 10.0, 2),
        },
        "observed_vs_indicative_24k_10g_diff_inr": spread_vs_observed,
        "tax_note": (
            "Indicative prices already include customs duty and GST as parameterized. "
            "Observed domestic bullion quotes typically include duties/GST; do NOT re-apply taxes onto an observed retail quote."
        ),
    }


def generate_weekly_gold_forecast(
    observations: list[dict[str, Any]],
    purity: str = "24K",
    city: str = "Mumbai",
    fx_shock_pct: float = 0.0,
    neutral_band_pct: float = 0.60,
) -> dict[str, Any]:
    """Forecast one-week Indian gold price distribution using historical returns, FX sensitivity & macro cues."""
    if len(observations) < 30:
        return {
            "sufficient_evidence": False,
            "message": "Insufficient historical gold observations to calibrate a 1-week forecast.",
        }

    df = pd.DataFrame(observations).sort_values("date").reset_index(drop=True)
    col = "domestic_24k_per_10g_inr" if purity == "24K" else "domestic_22k_per_10g_inr"
    df["dom"] = df[col].astype(float)
    df["intl"] = df["intl_spot_usd_per_oz"].astype(float)
    df["fx"] = df["usd_inr_rate"].astype(float)

    # 5-trading-day (1-week) forward rolling returns
    weekly_rets = ((df["dom"].shift(-5) / df["dom"]) - 1.0).dropna().values
    if len(weekly_rets) < 20:
        return {
            "sufficient_evidence": False,
            "message": "Insufficient weekly gold return windows for calibration.",
        }

    latest = df.iloc[-1]
    last_dom_10g = float(latest["dom"])
    last_intl = float(latest["intl"])
    last_fx = float(latest["fx"])

    # Recent momentum + mean reversion blend (strictly empirical)
    ret_1w = (float(df["dom"].iloc[-1]) / float(df["dom"].iloc[-6]) - 1.0) if len(df) >= 6 else 0.0
    ret_4w = (float(df["dom"].iloc[-1]) / float(df["dom"].iloc[-21]) - 1.0) if len(df) >= 21 else 0.0
    hist_mean_1w = float(np.mean(weekly_rets))

    # Mild momentum + FX scenario adjustment
    est_weekly_ret = hist_mean_1w + 0.15 * ret_1w - 0.05 * ret_4w + (fx_shock_pct / 100.0)
    q10, q90 = np.quantile(weekly_rets, [0.10, 0.90])
    est_weekly_ret = float(np.clip(est_weekly_ret, q10, q90))

    residuals = weekly_rets - hist_mean_1w
    simulated = est_weekly_ret + residuals
    thr = neutral_band_pct / 100.0

    raw_bull = float(np.mean(simulated > thr))
    raw_bear = float(np.mean(simulated < -thr))
    raw_neut = float(np.mean((simulated >= -thr) & (simulated <= thr)))
    total = raw_bull + raw_bear + raw_neut
    if total <= 0:
        p_bull, p_neut, p_bear = 33.3, 33.4, 33.3
    else:
        vals = [round((raw_bull / total) * 100, 1), round((raw_neut / total) * 100, 1), round((raw_bear / total) * 100, 1)]
        diff = round(100.0 - sum(vals), 1)
        idx = int(np.argmax(vals))
        vals[idx] = round(vals[idx] + diff, 1)
        p_bull, p_neut, p_bear = vals[0], vals[1], vals[2]

    low_ret = float(np.percentile(simulated, 10))
    high_ret = float(np.percentile(simulated, 90))

    ist_now = datetime.now(ZoneInfo("Asia/Kolkata"))
    start_date = (ist_now + timedelta(days=1)).date()
    end_date = (ist_now + timedelta(days=7)).date()

    est_pct = round(est_weekly_ret * 100.0, 2)
    exp_change_10g = round(last_dom_10g * est_weekly_ret, 2)
    exp_change_1g = round(exp_change_10g / 10.0, 2)

    drivers_up = [
        "INR depreciation against USD directly lifts Indian landed gold prices even if USD spot is flat.",
        "Elevated geopolitical risk or dovish US Fed rate-cut expectations support safe-haven bullion demand.",
        "Indian festive/wedding seasonal jewellery restocking can widen domestic spot premiums.",
    ]
    drivers_down = [
        "Higher US Treasury yields or a stronger US Dollar Index (DXY) typically pressure international USD/oz gold.",
        "INR appreciation against USD compresses landed INR gold quotes.",
        "Profit-booking after rapid multi-week rallies or softer physical retail demand at higher price levels.",
    ]

    missing_inputs = []
    if df["dxy_index"].isna().all():
        missing_inputs.append("Live US Dollar Index (DXY) feed unavailable; relying on USD/INR & bullion series.")
    if df["us_10y_yield_pct"].isna().all():
        missing_inputs.append("Live US 10Y real yield feed unavailable.")
    missing_inputs.append("Live ETF daily tonnage flows and real-time MCX order book are not connected in demo mode (using latest timestamped observations).")

    return {
        "sufficient_evidence": True,
        "city": city,
        "purity": purity,
        "timezone": "Asia/Kolkata (IST)",
        "forecast_start_date": str(start_date),
        "forecast_end_date": str(end_date),
        "last_observation_date": str(latest["date"]),
        "last_domestic_per_10g_inr": round(last_dom_10g, 2),
        "last_domestic_per_gram_inr": round(last_dom_10g / 10.0, 2),
        "intl_spot_usd_per_oz": round(last_intl, 2),
        "usd_inr_rate": round(last_fx, 4),
        "estimated_change_pct": est_pct,
        "expected_change_per_10g_inr": exp_change_10g,
        "expected_change_per_gram_inr": exp_change_1g,
        "estimated_range_per_10g_inr": {
            "low": round(last_dom_10g * (1.0 + low_ret), 2),
            "high": round(last_dom_10g * (1.0 + high_ret), 2),
        },
        "estimated_range_per_gram_inr": {
            "low": round((last_dom_10g / 10.0) * (1.0 + low_ret), 2),
            "high": round((last_dom_10g / 10.0) * (1.0 + high_ret), 2),
        },
        "probabilities": {
            "bullish_pct": p_bull,
            "neutral_pct": p_neut,
            "bearish_pct": p_bear,
            "neutral_band_definition": f"Weekly move within +/-{neutral_band_pct:.2f}%",
        },
        "drivers_up": drivers_up,
        "drivers_down": drivers_down,
        "upcoming_events": [
            "US CPI / Fed FOMC rate commentary impacting USD & Treasury yields",
            "RBI FX liquidity commentary and USD/INR volatility",
            "Domestic Indian physical bullion premium updates (Mumbai Zaveri Bazaar / IBJA)",
        ],
        "missing_inputs": missing_inputs,
        "limitations": (
            "Gold prices react sharply to unanticipated macro releases, geopolitical events, and import duty changes. "
            "This weekly scenario band is a statistical estimate, not a guarantee of future gold prices."
        ),
    }
