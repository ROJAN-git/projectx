from django.core.cache import cache
from rest_framework import serializers
from apps.companies.serializers import CompanySerializer
from .models import (
    CorporateAction,
    CurrencyRate,
    DataIngestionLog,
    Exchange,
    HistoricalPrice,
    Instrument,
    Market,
    ProviderConfig,
    QuoteSnapshot,
)


class MarketSerializer(serializers.ModelSerializer):
    class Meta:
        model = Market
        fields = ["id", "code", "name", "default_currency", "timezone"]


class ExchangeSerializer(serializers.ModelSerializer):
    market_code = serializers.CharField(source="market.code", read_only=True)

    class Meta:
        model = Exchange
        fields = [
            "id",
            "code",
            "name",
            "market_code",
            "country",
            "currency",
            "timezone",
            "open_time_local",
            "close_time_local",
        ]


class QuoteSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuoteSnapshot
        fields = [
            "price",
            "previous_close",
            "change",
            "change_pct",
            "open_price",
            "day_high",
            "day_low",
            "week_52_high",
            "week_52_low",
            "volume",
            "avg_volume_30d",
            "market_cap",
            "bid_price",
            "ask_price",
            "bid_qty",
            "ask_qty",
            "order_book_levels",
            "order_book_available",
            "session_status",
            "source",
            "is_delayed",
            "is_demo_data",
            "as_of",
            "fetched_at",
        ]


class InstrumentListSerializer(serializers.ModelSerializer):
    exchange_code = serializers.CharField(source="exchange.code", read_only=True)
    market_code = serializers.CharField(source="exchange.market.code", read_only=True)
    company_name = serializers.CharField(source="company.name", read_only=True, default=None)
    sector = serializers.CharField(source="company.sector", read_only=True, default="")
    industry = serializers.CharField(source="company.industry", read_only=True, default="")
    quote = QuoteSnapshotSerializer(read_only=True)
    sparkline = serializers.SerializerMethodField()

    class Meta:
        model = Instrument
        fields = [
            "id",
            "symbol",
            "display_name",
            "instrument_type",
            "isin",
            "currency",
            "exchange_code",
            "market_code",
            "company_name",
            "sector",
            "industry",
            "shares_outstanding",
            "float_shares",
            "data_source",
            "is_demo_data",
            "quote",
            "sparkline",
        ]

    def get_sparkline(self, obj) -> list[float]:
        cache_key = f"sparkline_20d:{obj.id}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        closes = list(
            HistoricalPrice.objects.filter(instrument=obj, timeframe="1D")
            .order_by("-date")
            .values_list("close", flat=True)[:20]
        )
        closes.reverse()
        vals = [round(float(c), 2) for c in closes]
        cache.set(cache_key, vals, timeout=300)
        return vals


class InstrumentDetailSerializer(InstrumentListSerializer):
    company = CompanySerializer(read_only=True)
    exchange = ExchangeSerializer(read_only=True)

    class Meta(InstrumentListSerializer.Meta):
        fields = InstrumentListSerializer.Meta.fields + [
            "company",
            "exchange",
            "lot_size",
            "is_active",
        ]


class HistoricalPriceSerializer(serializers.ModelSerializer):
    class Meta:
        model = HistoricalPrice
        fields = [
            "date",
            "timeframe",
            "open",
            "high",
            "low",
            "close",
            "adjusted_close",
            "volume",
            "delivery_volume",
            "delivery_pct",
            "source",
            "is_demo_data",
        ]


class CurrencyRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = CurrencyRate
        fields = [
            "base_currency",
            "quote_currency",
            "rate",
            "change",
            "change_pct",
            "source",
            "is_demo_data",
            "as_of",
        ]


class CorporateActionSerializer(serializers.ModelSerializer):
    instrument_symbol = serializers.CharField(source="instrument.symbol", read_only=True)
    exchange_code = serializers.CharField(source="instrument.exchange.code", read_only=True)

    class Meta:
        model = CorporateAction
        fields = [
            "id",
            "instrument",
            "instrument_symbol",
            "exchange_code",
            "action_type",
            "ex_date",
            "record_date",
            "title",
            "details",
            "value",
            "currency",
            "source",
            "is_demo_data",
        ]


class ProviderConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProviderConfig
        fields = [
            "name",
            "provider_type",
            "supports_india",
            "supports_us",
            "supports_gold",
            "supports_fx",
            "supports_news",
            "is_configured",
            "is_enabled",
            "status",
            "last_checked_at",
            "last_error",
            "notes",
        ]


class DataIngestionLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataIngestionLog
        fields = [
            "id",
            "provider_name",
            "endpoint",
            "status",
            "records_processed",
            "latency_ms",
            "message",
            "created_at",
        ]
