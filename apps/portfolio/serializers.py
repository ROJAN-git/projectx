from rest_framework import serializers
from .models import Portfolio, PortfolioTransaction


class PortfolioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Portfolio
        fields = [
            "id",
            "name",
            "description",
            "base_currency",
            "cost_basis_method",
            "benchmark_symbol",
            "created_at",
            "updated_at",
        ]


class PortfolioTransactionSerializer(serializers.ModelSerializer):
    instrument_symbol = serializers.CharField(
        source="instrument.symbol", read_only=True, default=None
    )
    exchange_code = serializers.CharField(
        source="instrument.exchange.code", read_only=True, default=None
    )

    class Meta:
        model = PortfolioTransaction
        fields = [
            "id",
            "portfolio",
            "instrument",
            "instrument_symbol",
            "exchange_code",
            "tx_type",
            "tx_date",
            "quantity",
            "price",
            "fees",
            "taxes",
            "amount",
            "currency",
            "notes",
            "created_at",
        ]

    def validate(self, attrs):
        tx_type = attrs.get("tx_type")
        if tx_type in {"BUY", "SELL"}:
            if not attrs.get("instrument"):
                raise serializers.ValidationError("instrument is required for BUY/SELL transactions.")
            if float(attrs.get("quantity", 0)) <= 0 or float(attrs.get("price", 0)) <= 0:
                raise serializers.ValidationError("quantity and price must be positive for BUY/SELL.")
        return attrs
