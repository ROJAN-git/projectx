from rest_framework import serializers
from .models import ForecastEvaluation, ForecastRecord


class ForecastEvaluationSerializer(serializers.ModelSerializer):
    class Meta:
        model = ForecastEvaluation
        fields = [
            "folds_evaluated",
            "directional_accuracy_pct",
            "mae_return_pct",
            "rmse_return_pct",
            "net_strategy_return_after_costs_pct",
            "transaction_cost_bps",
            "notes",
        ]


class ForecastRecordSerializer(serializers.ModelSerializer):
    symbol = serializers.CharField(source="instrument.symbol", read_only=True)
    exchange = serializers.CharField(source="instrument.exchange.code", read_only=True)
    currency = serializers.CharField(source="instrument.currency", read_only=True)
    evaluation = ForecastEvaluationSerializer(read_only=True)

    class Meta:
        model = ForecastRecord
        fields = [
            "id",
            "instrument",
            "symbol",
            "exchange",
            "currency",
            "horizon_days",
            "near_flat_threshold_pct",
            "base_price",
            "estimated_return_pct",
            "price_range_low",
            "price_range_high",
            "prob_positive",
            "prob_negative",
            "prob_near_flat",
            "expected_upside_pct",
            "expected_downside_pct",
            "confidence_label",
            "model_name",
            "sufficient_evidence",
            "key_factors",
            "major_risks",
            "metadata",
            "is_demo_data",
            "as_of",
            "created_at",
            "evaluation",
        ]
