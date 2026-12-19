import math
from typing import Any, Optional
import numpy as np
import pandas as pd


def compute_technical_indicators(
    bars: list[dict[str, Any]],
    benchmark_bars: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Compute transparent technical indicators from historical OHLCV bars."""
    if len(bars) < 20:
        return {
            "available": False,
            "reason": "Insufficient historical bars (need at least 20 daily observations).",
            "observations": len(bars),
        }

    df = pd.DataFrame(bars).sort_values("date").reset_index(drop=True)
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = df[col].astype(float)

    close = df["close"]
    high = df["high"]
    low = df["low"]
    open_p = df["open"]
    volume = df["volume"]

    # Moving Averages
    sma_20 = close.rolling(20).mean()
    sma_50 = close.rolling(50).mean()
    sma_200 = close.rolling(200).mean()
    ema_12 = close.ewm(span=12, adjust=False).mean()
    ema_26 = close.ewm(span=26, adjust=False).mean()

    # RSI (14)
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi_14 = 100 - (100 / (1 + rs))

    # MACD (12, 26, 9)
    macd_line = ema_12 - ema_26
    macd_signal = macd_line.ewm(span=9, adjust=False).mean()
    macd_hist = macd_line - macd_signal

    # Bollinger Bands (20, 2)
    bb_mid = sma_20
    bb_std = close.rolling(20).std(ddof=0)
    bb_upper = bb_mid + 2 * bb_std
    bb_lower = bb_mid - 2 * bb_std

    # ATR (14)
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            (high - low),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr_14 = tr.rolling(14).mean()

    # Returns & Historical Volatility (annualized 252 trading days)
    returns = close.pct_change().dropna()
    vol_20d = float(returns.tail(20).std(ddof=1) * math.sqrt(252) * 100) if len(returns) >= 20 else None
    vol_60d = float(returns.tail(60).std(ddof=1) * math.sqrt(252) * 100) if len(returns) >= 60 else None

    # Historical returns summary
    def _period_ret(lookback: int) -> Optional[float]:
        if len(close) <= lookback:
            return None
        base = float(close.iloc[-1 - lookback])
        if base == 0:
            return None
        return round(((float(close.iloc[-1]) - base) / base) * 100, 2)

    # Volume trend
    avg_vol_20 = float(volume.tail(20).mean()) if len(volume) >= 20 else None
    latest_vol = float(volume.iloc[-1])
    rel_volume = round(latest_vol / avg_vol_20, 2) if avg_vol_20 and avg_vol_20 > 0 else None

    # Gap & momentum statistics
    gaps = ((open_p - prev_close) / prev_close.replace(0, np.nan)).dropna() * 100
    avg_abs_gap_pct = round(float(gaps.tail(20).abs().mean()), 3) if len(gaps) > 0 else None
    latest_gap_pct = round(float(gaps.iloc[-1]), 3) if len(gaps) > 0 else None

    # Support & Resistance (recent 20-day and 60-day price extremes + pivot)
    recent_20 = df.tail(20)
    recent_60 = df.tail(min(60, len(df)))
    support_near = round(float(recent_20["low"].min()), 2)
    resistance_near = round(float(recent_20["high"].max()), 2)
    support_major = round(float(recent_60["low"].min()), 2)
    resistance_major = round(float(recent_60["high"].max()), 2)

    # Relative strength vs benchmark
    rel_strength = None
    if benchmark_bars and len(benchmark_bars) >= 21:
        bdf = pd.DataFrame(benchmark_bars).sort_values("date").reset_index(drop=True)
        bdf["close"] = bdf["close"].astype(float)
        if len(bdf) > 20 and float(bdf["close"].iloc[-21]) > 0 and len(close) > 20 and float(close.iloc[-21]) > 0:
            stock_20d = (float(close.iloc[-1]) / float(close.iloc[-21]) - 1.0) * 100
            bench_20d = (float(bdf["close"].iloc[-1]) / float(bdf["close"].iloc[-21]) - 1.0) * 100
            rel_strength = round(stock_20d - bench_20d, 2)

    def _last(series: pd.Series) -> Optional[float]:
        val = series.iloc[-1]
        if pd.isna(val):
            return None
        return round(float(val), 2)

    series_tail = []
    tail_df = df.tail(90)
    for idx in tail_df.index:
        series_tail.append(
            {
                "date": str(df.loc[idx, "date"]),
                "close": round(float(close.loc[idx]), 2),
                "sma_20": None if pd.isna(sma_20.loc[idx]) else round(float(sma_20.loc[idx]), 2),
                "sma_50": None if pd.isna(sma_50.loc[idx]) else round(float(sma_50.loc[idx]), 2),
                "ema_12": None if pd.isna(ema_12.loc[idx]) else round(float(ema_12.loc[idx]), 2),
                "rsi_14": None if pd.isna(rsi_14.loc[idx]) else round(float(rsi_14.loc[idx]), 2),
                "macd": None if pd.isna(macd_line.loc[idx]) else round(float(macd_line.loc[idx]), 2),
                "macd_signal": None if pd.isna(macd_signal.loc[idx]) else round(float(macd_signal.loc[idx]), 2),
                "bb_upper": None if pd.isna(bb_upper.loc[idx]) else round(float(bb_upper.loc[idx]), 2),
                "bb_lower": None if pd.isna(bb_lower.loc[idx]) else round(float(bb_lower.loc[idx]), 2),
            }
        )

    return {
        "available": True,
        "observations": len(df),
        "latest_close": round(float(close.iloc[-1]), 2),
        "returns_pct": {
            "5d": _period_ret(5),
            "20d": _period_ret(20),
            "60d": _period_ret(60),
            "252d": _period_ret(252),
        },
        "moving_averages": {
            "sma_20": _last(sma_20),
            "sma_50": _last(sma_50),
            "sma_200": _last(sma_200),
            "ema_12": _last(ema_12),
            "ema_26": _last(ema_26),
        },
        "oscillators": {
            "rsi_14": _last(rsi_14),
            "macd": _last(macd_line),
            "macd_signal": _last(macd_signal),
            "macd_histogram": _last(macd_hist),
        },
        "volatility": {
            "bollinger_upper": _last(bb_upper),
            "bollinger_mid": _last(bb_mid),
            "bollinger_lower": _last(bb_lower),
            "atr_14": _last(atr_14),
            "annualized_vol_20d_pct": round(vol_20d, 2) if vol_20d is not None else None,
            "annualized_vol_60d_pct": round(vol_60d, 2) if vol_60d is not None else None,
        },
        "volume_trends": {
            "latest_volume": int(latest_vol),
            "avg_volume_20d": int(avg_vol_20) if avg_vol_20 is not None else None,
            "relative_volume": rel_volume,
        },
        "momentum_and_gaps": {
            "latest_gap_pct": latest_gap_pct,
            "avg_abs_gap_20d_pct": avg_abs_gap_pct,
            "relative_strength_20d_vs_benchmark_pct": rel_strength,
        },
        "support_resistance": {
            "support_near": support_near,
            "resistance_near": resistance_near,
            "support_major": support_major,
            "resistance_major": resistance_major,
        },
        "series": series_tail,
    }
