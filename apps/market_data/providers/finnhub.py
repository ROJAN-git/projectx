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


class FinnhubProvider(BaseMarketDataProvider):
    """Adapter for Finnhub REST API (primarily US equities; requires FINNHUB_API_KEY)."""

    name = "finnhub"
    BASE_URL = "https://finnhub.io/api/v1"

    def __init__(self, api_key: str = "") -> None:
        self.api_key = api_key or getattr(settings, "FINNHUB_API_KEY", "")

    def is_available(self) -> bool:
        return bool(self.api_key)

    def _get(self, path: str, params: dict) -> dict:
        if not self.is_available():
            raise ProviderNotConfiguredError("FINNHUB_API_KEY is not configured.")
        query = {**params, "token": self.api_key}

        def _do():
            resp = requests.get(f"{self.BASE_URL}/{path}", params=query, timeout=self.timeout_seconds)
            if resp.status_code == 429:
                raise ProviderRateLimitError("Finnhub rate limit reached.")
            resp.raise_for_status()
            return resp.json()

        return retry_with_backoff(_do, provider_name=self.name)

    def get_latest_quote(self, symbol: str, exchange_code: str) -> NormalizedQuote:
        if exchange_code in {"NSE", "BSE"}:
            raise ProviderError("Finnhub free tier targets US listings.")
        data = self._get("quote", {"symbol": symbol})
        if not data.get("c"):
            raise ProviderError(f"Finnhub returned empty quote for {symbol}")
        price = Decimal(str(data["c"]))
        prev = Decimal(str(data.get("pc", data["c"])))
        return NormalizedQuote(
            symbol=symbol,
            exchange_code=exchange_code,
            price=price,
            previous_close=prev,
            change=Decimal(str(data.get("d", price - prev))),
            change_pct=Decimal(str(data.get("dp", 0))),
            volume=0,
            currency="USD",
            as_of=datetime.now(timezone.utc),
            source="Finnhub",
            is_delayed=True,
            is_demo_data=False,
        )

    def get_historical_prices(
        self, symbol: str, exchange_code: str, days: int = 252
    ) -> list[NormalizedBar]:
        raise ProviderError("Finnhub candle endpoint requires paid tier; use TwelveData/AlphaVantage or Demo.")

    def get_fx_rate(self, base: str, quote: str) -> NormalizedFXRate:
        raise ProviderError("Finnhub FX requires specialized endpoint; use AlphaVantage/TwelveData.")
