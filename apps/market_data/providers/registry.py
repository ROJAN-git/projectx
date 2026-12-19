import logging
import time
from django.conf import settings

from apps.market_data.models import DataIngestionLog
from .alpha_vantage import AlphaVantageProvider
from .base import (
    BaseMarketDataProvider,
    NormalizedBar,
    NormalizedFXRate,
    NormalizedQuote,
    ProviderError,
    cached_provider_call,
)
from .demo import DemoMarketDataProvider
from .finnhub import FinnhubProvider
from .twelve_data import TwelveDataProvider

logger = logging.getLogger(__name__)


class ProviderRegistry:
    """Resolves configured live providers with caching, logging, and safe demo fallback."""

    def __init__(self) -> None:
        self.demo = DemoMarketDataProvider()
        self.live_providers: list[BaseMarketDataProvider] = [
            TwelveDataProvider(),
            AlphaVantageProvider(),
            FinnhubProvider(),
        ]

    def active_providers(self) -> list[BaseMarketDataProvider]:
        if getattr(settings, "DEMO_MODE", True):
            return [self.demo]
        configured = [p for p in self.live_providers if p.is_available()]
        return configured + [self.demo]

    def get_quote(self, symbol: str, exchange_code: str) -> NormalizedQuote:
        cache_key = f"quote:{exchange_code}:{symbol}"

        def _fetch() -> NormalizedQuote:
            for provider in self.active_providers():
                start = time.monotonic()
                try:
                    quote = provider.get_latest_quote(symbol, exchange_code)
                    latency = int((time.monotonic() - start) * 1000)
                    self._log(
                        provider.name,
                        f"quote/{exchange_code}:{symbol}",
                        "DEMO_FALLBACK" if quote.is_demo_data else "SUCCESS",
                        1,
                        latency,
                    )
                    return quote
                except ProviderError as exc:
                    latency = int((time.monotonic() - start) * 1000)
                    logger.warning("Provider %s failed for %s:%s: %s", provider.name, exchange_code, symbol, exc)
                    self._log(provider.name, f"quote/{exchange_code}:{symbol}", "FAILED", 0, latency, str(exc))
            return self.demo.get_latest_quote(symbol, exchange_code)

        return cached_provider_call(cache_key, ttl_seconds=60, fn=_fetch)

    def get_historical(self, symbol: str, exchange_code: str, days: int = 252) -> list[NormalizedBar]:
        cache_key = f"hist:{exchange_code}:{symbol}:{days}"

        def _fetch() -> list[NormalizedBar]:
            for provider in self.active_providers():
                try:
                    bars = provider.get_historical_prices(symbol, exchange_code, days=days)
                    if bars:
                        return bars
                except ProviderError as exc:
                    logger.warning("Historical fetch failed (%s) for %s:%s: %s", provider.name, exchange_code, symbol, exc)
            return self.demo.get_historical_prices(symbol, exchange_code, days=days)

        return cached_provider_call(cache_key, ttl_seconds=300, fn=_fetch)

    def get_fx_rate(self, base: str, quote: str) -> NormalizedFXRate:
        cache_key = f"fx:{base}:{quote}"

        def _fetch() -> NormalizedFXRate:
            for provider in self.active_providers():
                try:
                    return provider.get_fx_rate(base, quote)
                except ProviderError:
                    continue
            return self.demo.get_fx_rate(base, quote)

        return cached_provider_call(cache_key, ttl_seconds=120, fn=_fetch)

    @staticmethod
    def _log(
        provider_name: str,
        endpoint: str,
        status: str,
        records: int,
        latency_ms: int,
        message: str = "",
    ) -> None:
        try:
            DataIngestionLog.objects.create(
                provider_name=provider_name,
                endpoint=endpoint,
                status=status,
                records_processed=records,
                latency_ms=latency_ms,
                message=message[:500],
            )
        except Exception:
            pass
