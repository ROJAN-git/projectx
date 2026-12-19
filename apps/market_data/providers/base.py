from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
import logging
import time
from typing import Any, Callable, Optional, TypeVar
from django.core.cache import cache

logger = logging.getLogger(__name__)
T = TypeVar("T")


class ProviderError(Exception):
    """Base error raised by market data providers."""


class ProviderRateLimitError(ProviderError):
    """Raised when an upstream provider rate limit is exceeded."""


class ProviderNotConfiguredError(ProviderError):
    """Raised when a live provider is called without an API key."""


@dataclass
class NormalizedQuote:
    symbol: str
    exchange_code: str
    price: Decimal
    previous_close: Decimal
    change: Decimal
    change_pct: Decimal
    volume: int
    currency: str
    as_of: datetime
    source: str
    is_delayed: bool = True
    is_demo_data: bool = True
    bid_price: Optional[Decimal] = None
    ask_price: Optional[Decimal] = None
    bid_qty: Optional[int] = None
    ask_qty: Optional[int] = None
    order_book_levels: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class NormalizedBar:
    date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    adjusted_close: Optional[Decimal] = None


@dataclass
class NormalizedFXRate:
    base_currency: str
    quote_currency: str
    rate: Decimal
    as_of: datetime
    source: str
    is_demo_data: bool = True


def retry_with_backoff(
    fn: Callable[[], T],
    retries: int = 2,
    base_delay_sec: float = 0.4,
    provider_name: str = "provider",
) -> T:
    """Execute a provider HTTP call with exponential backoff on transient failures."""
    last_exc: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            return fn()
        except ProviderRateLimitError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < retries:
                delay = base_delay_sec * (2**attempt)
                logger.warning(
                    "Provider %s transient error (attempt %d/%d): %s; retrying in %.2fs",
                    provider_name,
                    attempt + 1,
                    retries + 1,
                    exc,
                    delay,
                )
                time.sleep(delay)
    raise ProviderError(f"{provider_name} failed after {retries + 1} attempts: {last_exc}")


def cached_provider_call(cache_key: str, ttl_seconds: int, fn: Callable[[], T]) -> T:
    """Cache normalized provider output using Redis or LocMemCache."""
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    result = fn()
    cache.set(cache_key, result, timeout=ttl_seconds)
    return result


class BaseMarketDataProvider(ABC):
    """Unified adapter contract for external financial data vendors."""

    name: str = "base"
    timeout_seconds: float = 8.0

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if credentials and configuration permit live requests."""

    @abstractmethod
    def get_latest_quote(self, symbol: str, exchange_code: str) -> NormalizedQuote:
        """Fetch latest quote for an exchange-qualified symbol."""

    @abstractmethod
    def get_historical_prices(
        self, symbol: str, exchange_code: str, days: int = 252
    ) -> list[NormalizedBar]:
        """Fetch daily historical OHLCV bars."""

    @abstractmethod
    def get_fx_rate(self, base: str, quote: str) -> NormalizedFXRate:
        """Fetch latest currency conversion rate."""
