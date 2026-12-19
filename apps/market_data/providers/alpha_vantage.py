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


class AlphaVantageProvider(BaseMarketDataProvider):
    """Adapter for Alpha Vantage REST API (requires ALPHA_VANTAGE_API_KEY)."""

    name = "alpha_vantage"
    BASE_URL = "https://www.alphavantage.co/query"

    def __init__(self, api_key: str = "") -> None:
        self.api_key = api_key or getattr(settings, "ALPHA_VANTAGE_API_KEY", "")

    def is_available(self) -> bool:
        return bool(self.api_key)

    def _format_symbol(self, symbol: str, exchange_code: str) -> str:
        if exchange_code == "NSE":
            return f"{symbol}.NS"
        if exchange_code == "BSE":
            return f"{symbol}.BO"
        return symbol

    def _request(self, params: dict) -> dict:
        if not self.is_available():
            raise ProviderNotConfiguredError("ALPHA_VANTAGE_API_KEY is not configured.")
        query = {**params, "apikey": self.api_key}

        def _do():
            resp = requests.get(self.BASE_URL, params=query, timeout=self.timeout_seconds)
            resp.raise_for_status()
            payload = resp.json()
            if "Note" in payload or "Information" in payload:
                raise ProviderRateLimitError(payload.get("Note") or payload.get("Information"))
            if "Error Message" in payload:
                raise ProviderError(payload["Error Message"])
            return payload

        return retry_with_backoff(_do, provider_name=self.name)

    def get_latest_quote(self, symbol: str, exchange_code: str) -> NormalizedQuote:
        payload = self._request(
            {"function": "GLOBAL_QUOTE", "symbol": self._format_symbol(symbol, exchange_code)}
        )
        quote = payload.get("Global Quote", {})
        if not quote or "05. price" not in quote:
            raise ProviderError(f"No quote returned by Alpha Vantage for {exchange_code}:{symbol}")
        price = Decimal(quote["05. price"])
        prev_close = Decimal(quote.get("08. previous close", quote["05. price"]))
        change = price - prev_close
        pct = Decimal(quote.get("10. change percent", "0%").replace("%", ""))
        return NormalizedQuote(
            symbol=symbol,
            exchange_code=exchange_code,
            price=price,
            previous_close=prev_close,
            change=change,
            change_pct=pct,
            volume=int(quote.get("06. volume", 0)),
            currency="INR" if exchange_code in {"NSE", "BSE"} else "USD",
            as_of=datetime.now(timezone.utc),
            source="Alpha Vantage",
            is_delayed=True,
            is_demo_data=False,
        )

    def get_historical_prices(
        self, symbol: str, exchange_code: str, days: int = 252
    ) -> list[NormalizedBar]:
        outputsize = "full" if days > 100 else "compact"
        payload = self._request(
            {
                "function": "TIME_SERIES_DAILY",
                "symbol": self._format_symbol(symbol, exchange_code),
                "outputsize": outputsize,
            }
        )
        series = payload.get("Time Series (Daily)", {})
        if not series:
            raise ProviderError(f"No daily series returned by Alpha Vantage for {symbol}")
        bars: list[NormalizedBar] = []
        for dt_str, vals in sorted(series.items())[-days:]:
            bars.append(
                NormalizedBar(
                    date=datetime.strptime(dt_str, "%Y-%m-%d").date(),
                    open=Decimal(vals["1. open"]),
                    high=Decimal(vals["2. high"]),
                    low=Decimal(vals["3. low"]),
                    close=Decimal(vals["4. close"]),
                    volume=int(vals["5. volume"]),
                )
            )
        return bars

    def get_fx_rate(self, base: str, quote: str) -> NormalizedFXRate:
        payload = self._request(
            {
                "function": "CURRENCY_EXCHANGE_RATE",
                "from_currency": base,
                "to_currency": quote,
            }
        )
        data = payload.get("Realtime Currency Exchange Rate", {})
        if "5. Exchange Rate" not in data:
            raise ProviderError(f"FX rate missing for {base}/{quote}")
        return NormalizedFXRate(
            base_currency=base,
            quote_currency=quote,
            rate=Decimal(data["5. Exchange Rate"]),
            as_of=datetime.now(timezone.utc),
            source="Alpha Vantage FX",
            is_demo_data=False,
        )
