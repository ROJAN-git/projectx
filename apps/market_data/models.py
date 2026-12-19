from django.db import models
from apps.companies.models import Company


class Market(models.Model):
    """Macro geographic market (India, US, Global)."""

    code = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=100)
    default_currency = models.CharField(max_length=3, default="INR")
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class Exchange(models.Model):
    """Exchange metadata (NSE, BSE, NYSE, NASDAQ, etc.)."""

    market = models.ForeignKey(Market, on_delete=models.CASCADE, related_name="exchanges")
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=120)
    country = models.CharField(max_length=60)
    currency = models.CharField(max_length=3)
    timezone = models.CharField(max_length=64)
    open_time_local = models.CharField(max_length=16, default="09:15")
    close_time_local = models.CharField(max_length=16, default="15:30")

    def __str__(self) -> str:
        return f"{self.code} ({self.currency})"


class Instrument(models.Model):
    """Exchange-aware tradable or tracked financial instrument.

    NSE and BSE listings for the same company remain distinct Instrument records
    to prevent accidental merging or portfolio cross-exchange duplication.
    """

    TYPE_CHOICES = [
        ("EQUITY", "Equity"),
        ("INDEX", "Index"),
        ("ETF", "ETF"),
        ("FX", "Foreign Exchange"),
        ("COMMODITY", "Commodity"),
    ]

    company = models.ForeignKey(
        Company, on_delete=models.SET_NULL, null=True, blank=True, related_name="instruments"
    )
    exchange = models.ForeignKey(Exchange, on_delete=models.CASCADE, related_name="instruments")
    symbol = models.CharField(max_length=32, db_index=True)
    display_name = models.CharField(max_length=255)
    instrument_type = models.CharField(max_length=16, choices=TYPE_CHOICES, default="EQUITY")
    isin = models.CharField(max_length=20, blank=True, db_index=True)
    currency = models.CharField(max_length=3, default="INR")
    shares_outstanding = models.BigIntegerField(null=True, blank=True)
    float_shares = models.BigIntegerField(null=True, blank=True)
    lot_size = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    data_source = models.CharField(max_length=80, default="Demo Market Feed")
    is_demo_data = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("exchange", "symbol")]
        indexes = [
            models.Index(fields=["symbol", "instrument_type"]),
            models.Index(fields=["isin"]),
        ]
        ordering = ["exchange__code", "symbol"]

    def __str__(self) -> str:
        return f"{self.exchange.code}:{self.symbol}"


class HistoricalPrice(models.Model):
    """Historical OHLCV bar for an instrument."""

    TIMEFRAME_CHOICES = [
        ("1D", "Daily"),
        ("1W", "Weekly"),
        ("1H", "Hourly"),
    ]

    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, related_name="historical_prices"
    )
    date = models.DateField(db_index=True)
    timeframe = models.CharField(max_length=4, choices=TIMEFRAME_CHOICES, default="1D")
    open = models.DecimalField(max_digits=16, decimal_places=4)
    high = models.DecimalField(max_digits=16, decimal_places=4)
    low = models.DecimalField(max_digits=16, decimal_places=4)
    close = models.DecimalField(max_digits=16, decimal_places=4)
    adjusted_close = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    volume = models.BigIntegerField(default=0)
    delivery_volume = models.BigIntegerField(null=True, blank=True)
    delivery_pct = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    source = models.CharField(max_length=80, default="Demo Historical Feed")
    is_demo_data = models.BooleanField(default=True)
    fetched_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("instrument", "date", "timeframe")]
        ordering = ["date"]
        indexes = [
            models.Index(fields=["instrument", "timeframe", "date"]),
        ]

    def __str__(self) -> str:
        return f"{self.instrument} {self.date} ({self.close})"


class QuoteSnapshot(models.Model):
    """Latest quote & available order-book snapshot for an instrument."""

    SESSION_CHOICES = [
        ("OPEN", "Market Open"),
        ("CLOSED", "Market Closed"),
        ("PRE_MARKET", "Pre-Market"),
        ("AFTER_HOURS", "After-Hours"),
        ("DEMO_SNAPSHOT", "Demo Snapshot"),
    ]

    instrument = models.OneToOneField(
        Instrument, on_delete=models.CASCADE, related_name="quote"
    )
    price = models.DecimalField(max_digits=16, decimal_places=4)
    previous_close = models.DecimalField(max_digits=16, decimal_places=4)
    change = models.DecimalField(max_digits=16, decimal_places=4)
    change_pct = models.DecimalField(max_digits=8, decimal_places=4)
    open_price = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    day_high = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    day_low = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    week_52_high = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    week_52_low = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    volume = models.BigIntegerField(default=0)
    avg_volume_30d = models.BigIntegerField(default=0)
    market_cap = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    bid_price = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    ask_price = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    bid_qty = models.BigIntegerField(null=True, blank=True)
    ask_qty = models.BigIntegerField(null=True, blank=True)
    order_book_levels = models.JSONField(default=list, blank=True)
    order_book_available = models.BooleanField(default=False)
    session_status = models.CharField(max_length=20, choices=SESSION_CHOICES, default="DEMO_SNAPSHOT")
    source = models.CharField(max_length=80, default="Demo Market Feed")
    is_delayed = models.BooleanField(default=True)
    is_demo_data = models.BooleanField(default=True)
    as_of = models.DateTimeField()
    fetched_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Quote({self.instrument}: {self.price})"


class CurrencyRate(models.Model):
    """FX observation with source and freshness timestamp."""

    base_currency = models.CharField(max_length=3)
    quote_currency = models.CharField(max_length=3)
    rate = models.DecimalField(max_digits=14, decimal_places=6)
    change = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    change_pct = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    source = models.CharField(max_length=80, default="Demo FX Feed")
    is_demo_data = models.BooleanField(default=True)
    as_of = models.DateTimeField()
    fetched_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-as_of"]
        indexes = [models.Index(fields=["base_currency", "quote_currency", "-as_of"])]

    def __str__(self) -> str:
        return f"{self.base_currency}/{self.quote_currency}={self.rate}"


class CorporateAction(models.Model):
    """Dividends, splits, bonuses, and upcoming earnings events."""

    ACTION_CHOICES = [
        ("DIVIDEND", "Dividend"),
        ("SPLIT", "Stock Split"),
        ("BONUS", "Bonus Issue"),
        ("EARNINGS", "Earnings Release"),
        ("AGM", "Annual General Meeting"),
    ]

    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, related_name="corporate_actions"
    )
    action_type = models.CharField(max_length=16, choices=ACTION_CHOICES)
    ex_date = models.DateField(db_index=True)
    record_date = models.DateField(null=True, blank=True)
    title = models.CharField(max_length=200)
    details = models.TextField(blank=True)
    value = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    currency = models.CharField(max_length=3, default="INR")
    source = models.CharField(max_length=80, default="Demo Corporate Feed")
    is_demo_data = models.BooleanField(default=True)

    class Meta:
        ordering = ["-ex_date"]


class ProviderConfig(models.Model):
    """Tracks external provider health, capability, and configuration without storing secrets in DB."""

    name = models.CharField(max_length=60, unique=True)
    provider_type = models.CharField(max_length=40)
    supports_india = models.BooleanField(default=False)
    supports_us = models.BooleanField(default=False)
    supports_gold = models.BooleanField(default=False)
    supports_fx = models.BooleanField(default=False)
    supports_news = models.BooleanField(default=False)
    is_configured = models.BooleanField(default=False)
    is_enabled = models.BooleanField(default=True)
    status = models.CharField(max_length=32, default="DEMO_FALLBACK")
    last_checked_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)
    notes = models.TextField(blank=True)

    def __str__(self) -> str:
        return f"{self.name} ({self.status})"


class DataIngestionLog(models.Model):
    """Audit log for provider fetches, cache hits, and error handling."""

    provider_name = models.CharField(max_length=60)
    endpoint = models.CharField(max_length=160)
    status = models.CharField(max_length=24)  # SUCCESS, FAILED, DEMO_FALLBACK, RATE_LIMITED
    records_processed = models.PositiveIntegerField(default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
