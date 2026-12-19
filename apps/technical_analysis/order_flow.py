from typing import Any, Optional
from apps.market_data.models import HistoricalPrice, Instrument, QuoteSnapshot


def calculate_order_book_imbalance(
    bid_qty: Optional[int], ask_qty: Optional[int]
) -> dict[str, Any]:
    """Calculate order-book imbalance: (bid_qty - ask_qty) / (bid_qty + ask_qty).

    Explicitly handles missing values and zero denominators.
    """
    if bid_qty is None or ask_qty is None:
        return {
            "imbalance": None,
            "status": "N/A (Order-book quantities unavailable)",
        }
    total = bid_qty + ask_qty
    if total <= 0:
        return {
            "imbalance": None,
            "status": "N/A (Zero total bid+ask quantity)",
        }
    imbalance = (bid_qty - ask_qty) / total
    return {
        "imbalance": round(imbalance, 4),
        "status": "OK",
    }


def build_order_flow_snapshot(instrument: Instrument) -> dict[str, Any]:
    """Assemble observed/demo order-book and trading-activity metrics with clear caveats."""
    quote: Optional[QuoteSnapshot] = getattr(instrument, "quote", None)
    if not quote:
        return {
            "instrument_id": instrument.id,
            "symbol": instrument.symbol,
            "exchange": instrument.exchange.code,
            "available": False,
            "reason": "No quote snapshot available for this instrument.",
        }

    bid = float(quote.bid_price) if quote.bid_price is not None else None
    ask = float(quote.ask_price) if quote.ask_price is not None else None
    spread = round(ask - bid, 4) if (bid is not None and ask is not None) else None
    mid = (ask + bid) / 2.0 if (bid is not None and ask is not None) else None
    spread_bps = round((spread / mid) * 10000.0, 2) if (spread is not None and mid and mid > 0) else None

    imbalance_res = calculate_order_book_imbalance(quote.bid_qty, quote.ask_qty)
    rel_volume = (
        round(quote.volume / quote.avg_volume_30d, 2)
        if quote.avg_volume_30d and quote.avg_volume_30d > 0
        else None
    )

    recent_bars = list(
        HistoricalPrice.objects.filter(instrument=instrument, timeframe="1D").order_by("-date")[:20]
    )
    recent_bars.reverse()
    avg_vol = (
        sum(b.volume for b in recent_bars) / len(recent_bars) if recent_bars else 0
    )
    volume_spikes = [
        {
            "date": str(b.date),
            "volume": b.volume,
            "relative_to_20d_avg": round(b.volume / avg_vol, 2) if avg_vol > 0 else None,
            "price_change_pct": round(((float(b.close) - float(b.open)) / float(b.open)) * 100, 2)
            if float(b.open) > 0
            else None,
            "delivery_pct": float(b.delivery_pct) if b.delivery_pct is not None else None,
        }
        for b in recent_bars[-10:]
    ]

    intraday_range_pct = None
    if quote.day_high is not None and quote.day_low is not None and float(quote.price) > 0:
        intraday_range_pct = round(
            ((float(quote.day_high) - float(quote.day_low)) / float(quote.price)) * 100, 2
        )

    return {
        "instrument_id": instrument.id,
        "symbol": instrument.symbol,
        "display_name": instrument.display_name,
        "exchange": instrument.exchange.code,
        "currency": instrument.currency,
        "available": True,
        "is_demo_data": quote.is_demo_data,
        "source": quote.source,
        "as_of": quote.as_of.isoformat(),
        "top_of_book": {
            "bid_price": bid,
            "ask_price": ask,
            "bid_qty": quote.bid_qty,
            "ask_qty": quote.ask_qty,
            "spread": spread,
            "spread_bps": spread_bps,
            "order_book_imbalance": imbalance_res["imbalance"],
            "imbalance_status": imbalance_res["status"],
        },
        "activity": {
            "last_price": float(quote.price),
            "day_high": float(quote.day_high) if quote.day_high is not None else None,
            "day_low": float(quote.day_low) if quote.day_low is not None else None,
            "intraday_range_pct": intraday_range_pct,
            "volume": quote.volume,
            "avg_volume_30d": quote.avg_volume_30d,
            "relative_volume": rel_volume,
            "large_trade_indicator": (
                "Elevated volume spike (>1.5x 30D avg)"
                if rel_volume and rel_volume > 1.5
                else "Normal volume regime"
                if rel_volume is not None
                else "Unavailable"
            ),
        },
        "market_depth": {
            "available": quote.order_book_available,
            "levels": quote.order_book_levels if quote.order_book_available else [],
            "historical_order_book_note": (
                "Historical tick-by-tick Level-2 order-book archives are unavailable in demo/standard feeds; "
                "only latest snapshot depth and daily volume spikes are shown."
            ),
        },
        "recent_volume_activity": volume_spikes,
        "disclaimer": (
            "Order books are dynamic and frequently include canceled or resting limit orders. "
            "Order-book imbalance is a snapshot observation and does NOT prove future buying or selling pressure."
        ),
    }
