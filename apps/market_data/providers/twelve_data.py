from datetime import datetime, timezone
from decimal import Decimal
import requests
from django.conf import settings

from .base import (
    BaseMarketDataProvider,
    NormalizedBar,
    NormalizedFXRate,
    NormalizedQuote,
    ProviderError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    retry_with_backoff,
)


class TwelveDataProvider(BaseMarketDataProvider):
    """Adapter for Twelve Data REST API (requires TWELVE_DATA_API_KEY)."""

    name = "twelve_data"
    BASE_URL = "https://api.twelvedata.com"

    def __init__(self, api_key: str = "") -> None:
        self.api_key = api_key or getattr(settings, "TWELVE_DATA_API_KEY", "")

    def is_available(self) -> bool:
        return bool(self.api_key)

    def _format_symbol(self, symbol: str, exchange_code: str) -> str:
        if exchange_code in {"NSE", "BSE"}:
            return f"{symbol}:{exchange_code}"
        return symbol

    def _get(self, path: str, params: dict) -> dict:
        if not self.is_available():
            raise ProviderNotConfiguredError("TWELVE_DATA_API_KEY is not configured.")
        query = {**params, "apikey": self.api_key}

        def _do():
            resp = requests.get(f"{self.BASE_URL}/{path}", params=query, timeout=self.timeout_seconds)
            if resp.status_code == 429:
                raise ProviderRateLimitError("Twelve Data rate limit reached.")
            resp.raise_for_status()
            payload = resp.json()
            if payload.get("status") == "error":
                raise ProviderError(payload.get("message", "Twelve Data error"))
            return payload

        return retry_with_backoff(_do, provider_name=self.name)

    def get_latest_quote(self, symbol: str, exchange_code: str) -> NormalizedQuote:
        data = self._get("quote", {"symbol": self._format_symbol(symbol, exchange_code)})
        price = Decimal(str(data["close"]))
        prev = Decimal(str(data.get("previous_close", data["close"])))
        return NormalizedQuote(
            symbol=symbol,
            exchange_code=exchange_code,
            price=price,
            previous_close=prev,
            change=price - prev,
            change_pct=Decimal(str(data.get("percent_change", "0"))),
            volume=int(data.get("volume") or 0),
            currency=data.get("currency", "USD"),
            as_of=datetime.now(timezone.utc),
            source="Twelve Data",
            is_delayed=True,
            is_demo_data=False,
        )

    def get_historical_prices(
        self, symbol: str, exchange_code: str, days: int = 252
    ) -> list[NormalizedBar]:
        data = self._get(
            "time_series",
            {
                "symbol": self._format_symbol(symbol, exchange_code),
                "interval": "1day",
                "outputsize": min(days, 5000),
            },
        )
        values = data.get("values", [])
        if not values:
            raise ProviderError(f"No historical values returned by Twelve Data for {symbol}")
        bars = [
            NormalizedBar(
                date=datetime.strptime(row["datetime"], "%Y-%m-%d").date(),
                open=Decimal(str(row["open"])),
                high=Decimal(str(row["high"])),
                low=Decimal(str(row["low"])),
                close=Decimal(str(row["close"])),
                volume=int(row.get("volume") or 0),
            )
            for row in reversed(values)
        ]
        return bars

    def get_fx_rate(self, base: str, quote: str) -> NormalizedFXRate:
        data = self._get("exchange_rate", {"symbol": f"{base}/{quote}"})
        return NormalizedFXRate(
            base_currency=base,
            quote_currency=quote,
            rate=Decimal(str(data["rate"])),
            as_of=datetime.now(timezone.utc),
            source="Twelve Data FX",
            is_demo_data=False,
        )
