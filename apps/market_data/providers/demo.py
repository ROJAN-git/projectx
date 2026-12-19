from datetime import datetime, timezone
from decimal import Decimal
from apps.market_data.models import CurrencyRate, HistoricalPrice, Instrument, QuoteSnapshot
from .base import (
    BaseMarketDataProvider,
    NormalizedBar,
    NormalizedFXRate,
    NormalizedQuote,
    ProviderError,
)


class DemoMarketDataProvider(BaseMarketDataProvider):
    """Deterministic demo provider backed by seeded DB snapshots.

    All responses explicitly carry is_demo_data=True and clear source attribution
    so sample data is never misrepresented as live exchange feeds.
    """

    name = "demo_provider"

    def is_available(self) -> bool:
        return True

    def get_latest_quote(self, symbol: str, exchange_code: str) -> NormalizedQuote:
        try:
            inst = Instrument.objects.select_related("exchange").get(
                symbol=symbol, exchange__code=exchange_code
            )
            q = QuoteSnapshot.objects.get(instrument=inst)
        except (Instrument.DoesNotExist, QuoteSnapshot.DoesNotExist) as exc:
            raise ProviderError(f"No demo quote found for {exchange_code}:{symbol}") from exc

        return NormalizedQuote(
            symbol=inst.symbol,
            exchange_code=inst.exchange.code,
            price=q.price,
            previous_close=q.previous_close,
            change=q.change,
            change_pct=q.change_pct,
            volume=q.volume,
            currency=inst.currency,
            as_of=q.as_of,
            source=f"{q.source} (Demo)",
            is_delayed=True,
            is_demo_data=True,
            bid_price=q.bid_price,
            ask_price=q.ask_price,
            bid_qty=q.bid_qty,
            ask_qty=q.ask_qty,
            order_book_levels=q.order_book_levels,
        )

    def get_historical_prices(
        self, symbol: str, exchange_code: str, days: int = 252
    ) -> list[NormalizedBar]:
        rows = list(
            HistoricalPrice.objects.filter(
                instrument__symbol=symbol,
                instrument__exchange__code=exchange_code,
                timeframe="1D",
            ).order_by("-date")[:days]
        )
        rows.reverse()
        return [
            NormalizedBar(
                date=r.date,
                open=r.open,
                high=r.high,
                low=r.low,
                close=r.close,
                volume=r.volume,
                adjusted_close=r.adjusted_close,
            )
            for r in rows
        ]

    def get_fx_rate(self, base: str, quote: str) -> NormalizedFXRate:
        rate_obj = CurrencyRate.objects.filter(
            base_currency=base.upper(), quote_currency=quote.upper()
        ).first()
        if not rate_obj:
            return NormalizedFXRate(
                base_currency=base.upper(),
                quote_currency=quote.upper(),
                rate=Decimal("84.6500") if (base, quote) == ("USD", "INR") else Decimal("1.0"),
                as_of=datetime.now(timezone.utc),
                source="Demo FX Fallback",
                is_demo_data=True,
            )
        return NormalizedFXRate(
            base_currency=rate_obj.base_currency,
            quote_currency=rate_obj.quote_currency,
            rate=rate_obj.rate,
            as_of=rate_obj.as_of,
            source=rate_obj.source,
            is_demo_data=rate_obj.is_demo_data,
        )
