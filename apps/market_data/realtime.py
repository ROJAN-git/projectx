from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal, ROUND_HALF_UP
import random
from typing import Any
from django.conf import settings
from django.core.cache import cache

from apps.market_data.models import Instrument, QuoteSnapshot
from apps.market_data.providers.registry import ProviderRegistry

STALE_AFTER_SECONDS = 300


def _fmt_dec(val: Decimal, places: int = 2) -> str:
    q = Decimal(10) ** -places
    return str(val.quantize(q, rounding=ROUND_HALF_UP))


def is_timestamp_stale(observed_at: datetime, threshold_seconds: int = STALE_AFTER_SECONDS) -> bool:
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=dt_timezone.utc)
    now = datetime.now(dt_timezone.utc)
    return (now - observed_at) > timedelta(seconds=threshold_seconds)


def build_price_update_payload(
    instrument: Instrument,
    quote: QuoteSnapshot,
    simulate_demo_tick: bool = False,
) -> dict[str, Any]:
    """Build normalized real-time tick payload using Decimal arithmetic.

    Strictly distinguishes live vs demo_snapshot vs demo_simulated.
    Never labels demo or simulated data as live.
    """
    now = datetime.now(dt_timezone.utc)
    is_demo = bool(getattr(settings, "DEMO_MODE", True) or quote.is_demo_data)

    cache_key = f"rt_tick:{instrument.id}"
    cached = cache.get(cache_key)

    base_prev_close = Decimal(quote.previous_close)
    current_px = Decimal(cached["price"]) if (cached and simulate_demo_tick and is_demo) else Decimal(quote.price)

    if is_demo and simulate_demo_tick:
        # Controlled, bounded micro-tick isolated to demo mode for UI responsiveness verification
        rng = random.Random()
        step_bps = Decimal(str(rng.uniform(-0.0006, 0.0006)))
        candidate = (current_px * (Decimal("1") + step_bps)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if candidate > Decimal("0"):
            current_px = candidate
        observed_at = now
        data_mode = "demo_simulated"
        source = f"{quote.source} (Demo Simulated)"
        is_stale = False
    else:
        observed_at = quote.as_of
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=dt_timezone.utc)
        data_mode = "demo_snapshot" if is_demo else "live"
        source = f"{quote.source} (Demo)" if is_demo and "Demo" not in quote.source else quote.source
        is_stale = False if is_demo else is_timestamp_stale(observed_at)

    change = current_px - base_prev_close
    change_pct = (
        ((change / base_prev_close) * Decimal("100"))
        if base_prev_close > Decimal("0")
        else Decimal("0")
    )

    payload = {
        "type": "price_update",
        "instrument_id": instrument.id,
        "symbol": instrument.symbol,
        "exchange": instrument.exchange.code,
        "price": _fmt_dec(current_px, 2),
        "previous_price": _fmt_dec(base_prev_close, 2),
        "change": _fmt_dec(change, 2),
        "change_percent": _fmt_dec(change_pct, 4),
        "currency": instrument.currency,
        "volume": int(quote.volume),
        "market_status": quote.session_status,
        "source": source,
        "observed_at": observed_at.isoformat(),
        "received_at": now.isoformat(),
        "data_mode": data_mode,
        "is_stale": is_stale,
    }
    cache.set(cache_key, payload, timeout=30)
    return payload


def get_batch_quotes(instrument_ids: list[int], simulate_demo_tick: bool = False) -> list[dict[str, Any]]:
    """Return normalized price updates for a batch of instruments in one query."""
    if not instrument_ids:
        return []

    instruments = (
        Instrument.objects.select_related("exchange", "quote")
        .filter(id__in=instrument_ids[:60], quote__isnull=False)
    )
    registry = ProviderRegistry()
    updates: list[dict[str, Any]] = []

    for inst in instruments:
        quote = inst.quote
        if not getattr(settings, "DEMO_MODE", True):
            try:
                live_q = registry.get_quote(inst.symbol, inst.exchange.code)
                if not live_q.is_demo_data:
                    quote.price = live_q.price
                    quote.previous_close = live_q.previous_close
                    quote.change = live_q.change
                    quote.change_pct = live_q.change_pct
                    quote.as_of = live_q.as_of
                    quote.source = live_q.source
                    quote.is_demo_data = False
            except Exception:
                pass
        updates.append(build_price_update_payload(inst, quote, simulate_demo_tick=simulate_demo_tick))

    return updates
