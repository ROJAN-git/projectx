import math
from typing import Any
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from apps.technical_analysis.indicators import compute_technical_indicators


ALLOWED_HORIZONS = {1, 5, 10, 20}


def _reconcile_probabilities(p_pos: float, p_neg: float, p_flat: float) -> tuple[float, float, float]:
    """Ensure mutually exclusive probabilities are non-negative and sum to 100.0%."""
    raw = [max(0.0, p_pos), max(0.0, p_neg), max(0.0, p_flat)]
    total = sum(raw)
    if total <= 0:
        return (33.3, 33.4, 33.3)
    norm = [round((x / total) * 100.0, 1) for x in raw]
    diff = round(100.0 - sum(norm), 1)
    idx_max = int(np.argmax(norm))
    norm[idx_max] = round(norm[idx_max] + diff, 1)
    return (norm[0], norm[1], norm[2])


def _build_lagged_features(df: pd.DataFrame, horizon: int) -> tuple[pd.DataFrame, pd.Series]:
    """Build strictly causal (no look-ahead) features at time t and target return at t+h."""
    work = df.copy().sort_values("date").reset_index(drop=True)
    close = work["close"].astype(float)
    vol = work["volume"].astype(float).replace(0, np.nan)

    feat = pd.DataFrame(index=work.index)
    feat["ret_1d"] = close.pct_change(1)
    feat["ret_5d"] = close.pct_change(5)
    feat["ret_20d"] = close.pct_change(20)
    feat["vol_20d"] = feat["ret_1d"].rolling(20).std(ddof=1)
    sma20 = close.rolling(20).mean()
    sma50 = close.rolling(50).mean()
    feat["dist_sma20"] = (close / sma20) - 1.0
    feat["sma_cross"] = (sma20 / sma50) - 1.0
    vol_ma20 = vol.rolling(20).mean()
    feat["vol_ratio"] = (vol / vol_ma20).fillna(1.0)

    # Target: forward horizon return from t to t+h
    target = (close.shift(-horizon) / close) - 1.0
    return feat, target


def generate_stock_forecast(
    bars: list[dict[str, Any]],
    horizon_days: int = 5,
    near_flat_threshold_pct: float = 0.75,
    benchmark_bars: list[dict[str, Any]] | None = None,
    transaction_cost_bps: float = 10.0,
) -> dict[str, Any]:
    """Generate a transparent, walk-forward validated stock forecast.

    Explicitly refuses to fabricate numbers when insufficient historical data exists.
    """
    if horizon_days not in ALLOWED_HORIZONS:
        raise ValueError(f"Unsupported horizon_days={horizon_days}. Choose one of {sorted(ALLOWED_HORIZONS)}.")

    min_required = max(80, 50 + horizon_days * 2)
    if len(bars) < min_required:
        return {
            "sufficient_evidence": False,
            "message": "Insufficient evidence for a reliable forecast.",
            "reason": f"Observed {len(bars)} daily bars; at least {min_required} bars are required for walk-forward validation at {horizon_days}D horizon.",
            "horizon_days": horizon_days,
            "near_flat_threshold_pct": near_flat_threshold_pct,
        }

    df = pd.DataFrame(bars).sort_values("date").reset_index(drop=True)
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = df[col].astype(float)

    feat_df, target_series = _build_lagged_features(df, horizon_days)
    latest_features = feat_df.iloc[[-1]].copy()

    valid_mask = feat_df.notna().all(axis=1) & target_series.notna()
    X_all = feat_df.loc[valid_mask].values
    y_all = target_series.loc[valid_mask].values

    if len(X_all) < 40 or latest_features.isna().any().any():
        return {
            "sufficient_evidence": False,
            "message": "Insufficient evidence for a reliable forecast.",
            "reason": "Not enough clean non-NaN rolling observations for out-of-sample calibration.",
            "horizon_days": horizon_days,
            "near_flat_threshold_pct": near_flat_threshold_pct,
        }

    # Walk-forward expanding window validation (zero look-ahead)
    split_start = max(30, int(len(X_all) * 0.6))
    step = max(1, horizon_days)
    oos_preds: list[float] = []
    oos_actuals: list[float] = []
    cost_decimal = transaction_cost_bps / 10000.0
    strategy_net_returns: list[float] = []

    for i in range(split_start, len(X_all), step):
        # Strictly exclude any row whose target overlaps with prediction index i
        train_end = i - horizon_days
        if train_end < 25:
            continue
        X_train, y_train = X_all[:train_end], y_all[:train_end]
        X_test, y_test = X_all[i : i + 1], y_all[i]

        scaler = StandardScaler()
        X_train_s = scaler.fit_transform(X_train)
        X_test_s = scaler.transform(X_test)

        model = Ridge(alpha=15.0)
        model.fit(X_train_s, y_train)
        pred = float(model.predict(X_test_s)[0])
        # Clip extreme linear extrapolation using training quantile bounds
        q_low, q_high = np.quantile(y_train, [0.05, 0.95])
        pred = float(np.clip(pred, q_low, q_high))

        oos_preds.append(pred)
        oos_actuals.append(float(y_test))
        position = 1.0 if pred > (near_flat_threshold_pct / 100.0) else (-1.0 if pred < -(near_flat_threshold_pct / 100.0) else 0.0)
        net_ret = position * float(y_test) - (abs(position) * cost_decimal)
        strategy_net_returns.append(net_ret)

    if len(oos_preds) < 5:
        return {
            "sufficient_evidence": False,
            "message": "Insufficient evidence for a reliable forecast.",
            "reason": "Too few out-of-sample walk-forward evaluation folds.",
            "horizon_days": horizon_days,
            "near_flat_threshold_pct": near_flat_threshold_pct,
        }

    oos_preds_arr = np.array(oos_preds)
    oos_acts_arr = np.array(oos_actuals)
    residuals = oos_acts_arr - oos_preds_arr

    # Fit final Ridge model on all valid historical pairs up to t - horizon_days
    scaler_final = StandardScaler()
    X_fit_s = scaler_final.fit_transform(X_all)
    final_model = Ridge(alpha=15.0)
    final_model.fit(X_fit_s, y_all)

    latest_s = scaler_final.transform(latest_features.values)
    ridge_pred = float(final_model.predict(latest_s)[0])
    hist_mean = float(np.mean(y_all))
    # Shrink toward historical mean to prevent overfitting noisy short-horizon features
    est_return = 0.55 * ridge_pred + 0.45 * hist_mean
    q05, q95 = np.quantile(y_all, [0.05, 0.95])
    est_return = float(np.clip(est_return, q05, q95))

    # Calibrated residual distribution around est_return
    simulated_outcomes = est_return + residuals
    thr = near_flat_threshold_pct / 100.0

    raw_p_pos = float(np.mean(simulated_outcomes > thr))
    raw_p_neg = float(np.mean(simulated_outcomes < -thr))
    raw_p_flat = float(np.mean((simulated_outcomes >= -thr) & (simulated_outcomes <= thr)))
    prob_pos, prob_neg, prob_flat = _reconcile_probabilities(raw_p_pos, raw_p_neg, raw_p_flat)

    # 80% empirical prediction interval (10th to 90th percentile of calibrated outcomes)
    low_ret = float(np.percentile(simulated_outcomes, 10))
    high_ret = float(np.percentile(simulated_outcomes, 90))
    last_close = float(df["close"].iloc[-1])

    upside_vals = simulated_outcomes[simulated_outcomes > 0]
    downside_vals = simulated_outcomes[simulated_outcomes < 0]
    expected_upside = float(np.mean(upside_vals)) * 100.0 if len(upside_vals) > 0 else max(0.0, high_ret * 100.0)
    expected_downside = float(np.mean(downside_vals)) * 100.0 if len(downside_vals) > 0 else min(0.0, low_ret * 100.0)

    # Walk-forward performance metrics + naive zero-change baseline comparison
    dir_acc = float(np.mean(np.sign(oos_preds_arr) == np.sign(oos_acts_arr))) * 100.0
    mae = float(np.mean(np.abs(residuals))) * 100.0
    naive_zero_mae = float(np.mean(np.abs(oos_acts_arr))) * 100.0
    rmse = float(np.sqrt(np.mean(residuals**2))) * 100.0
    net_strat_cum = float(np.prod(1.0 + np.array(strategy_net_returns)) - 1.0) * 100.0

    # Non-prescriptive trend classification
    est_pct_val = est_return * 100.0
    if est_pct_val >= near_flat_threshold_pct and prob_pos >= prob_neg + 5.0:
        trend_label = "Potential upward trend"
        direction = "bullish"
    elif est_pct_val <= -near_flat_threshold_pct and prob_neg >= prob_pos + 5.0:
        trend_label = "Potential downward trend"
        direction = "bearish"
    else:
        trend_label = "Mixed signals"
        direction = "neutral"

    # Confidence tier based strictly on out-of-sample dispersion & directional consistency
    if dir_acc >= 58.0 and len(oos_preds) >= 15:
        confidence = "Moderate"
    elif dir_acc >= 50.0:
        confidence = "Low-Moderate"
    else:
        confidence = "Low (Uncalibrated / High Uncertainty)"

    technicals = compute_technical_indicators(bars, benchmark_bars)

    key_factors = []
    rsi = technicals.get("oscillators", {}).get("rsi_14")
    if rsi is not None:
        if rsi > 70:
            key_factors.append(f"RSI(14) at {rsi} suggests short-term overbought momentum.")
        elif rsi < 30:
            key_factors.append(f"RSI(14) at {rsi} reflects oversold territory with potential mean-reversion noise.")
        else:
            key_factors.append(f"RSI(14) is neutral at {rsi}.")
    vol20 = technicals.get("volatility", {}).get("annualized_vol_20d_pct")
    if vol20 is not None:
        key_factors.append(f"20-day annualized volatility is {vol20:.1f}%, widening the {horizon_days}D outcome band.")
    rel_vol = technicals.get("volume_trends", {}).get("relative_volume")
    if rel_vol is not None:
        key_factors.append(f"Latest volume is {rel_vol:.2f}x its 20-day average.")

    return {
        "sufficient_evidence": True,
        "horizon_days": horizon_days,
        "near_flat_threshold_pct": near_flat_threshold_pct,
        "near_flat_definition": f"Price change between -{near_flat_threshold_pct:.2f}% and +{near_flat_threshold_pct:.2f}% over {horizon_days} trading day(s).",
        "base_price": round(last_close, 2),
        "estimated_return_pct": round(est_return * 100.0, 2),
        "trend_label": trend_label,
        "estimated_direction": direction,
        "estimated_price_range": {
            "low": round(last_close * (1.0 + low_ret), 2),
            "high": round(last_close * (1.0 + high_ret), 2),
            "interval_label": "Empirical 10th-90th percentile walk-forward residual band",
        },
        "probabilities": {
            "positive_pct": prob_pos,
            "negative_pct": prob_neg,
            "near_flat_pct": prob_flat,
            "sum_pct": round(prob_pos + prob_neg + prob_flat, 1),
        },
        "expected_upside_pct": round(expected_upside, 2),
        "expected_downside_pct": round(expected_downside, 2),
        "confidence": confidence,
        "model_name": "Shrinkage Ridge + Walk-Forward Empirical Residual Distribution",
        "walk_forward_performance": {
            "folds_evaluated": len(oos_preds),
            "directional_accuracy_pct": round(dir_acc, 1),
            "mae_return_pct": round(mae, 2),
            "naive_baseline_mae_pct": round(naive_zero_mae, 2),
            "beats_naive_baseline": mae <= naive_zero_mae,
            "rmse_return_pct": round(rmse, 2),
            "transaction_cost_bps": transaction_cost_bps,
            "net_backtest_return_pct": round(net_strat_cum, 2),
            "leakage_guard": "Strictly causal lagged features with expanding window and horizon gap >= horizon_days.",
        },
        "key_factors": key_factors,
        "technicals": technicals,
        "disclaimer": (
            "Statistical forecasts estimate historical conditional distributions and carry substantial uncertainty. "
            "They are NOT guaranteed buy/sell signals or predictions of exact future prices."
        ),
    }
