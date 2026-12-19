from rest_framework import serializers
from .models import AlertHistory, AlertRule


class AlertRuleSerializer(serializers.ModelSerializer):
    symbol = serializers.CharField(source="instrument.symbol", read_only=True, default=None)
    exchange = serializers.CharField(source="instrument.exchange.code", read_only=True, default=None)

    class Meta:
        model = AlertRule
        fields = [
            "id",
            "instrument",
            "symbol",
            "exchange",
            "rule_type",
            "threshold_value",
            "is_active",
            "notify_email",
            "cooldown_minutes",
            "last_triggered_at",
            "created_at",
        ]


class AlertHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = AlertHistory
        fields = ["id", "rule", "message", "email_sent", "triggered_at"]
