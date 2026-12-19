from django.conf import settings
from django.db import models
from apps.market_data.models import Instrument


class AlertRule(models.Model):
    RULE_TYPES = [
        ("PRICE_ABOVE", "Target Price Above"),
        ("PRICE_BELOW", "Target Price Below"),
        ("PCT_MOVE", "Daily % Movement Threshold"),
        ("VOLUME_SPIKE", "Volume Relative Spike"),
        ("RATIO_PE_BELOW", "P/E Ratio Below Threshold"),
        ("GOLD_ABOVE_10G", "Indian 24K Gold Above (INR/10g)"),
        ("NEWS_SENTIMENT", "Negative/Positive News Alert"),
        ("EARNINGS_UPCOMING", "Upcoming Earnings Reminder"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alert_rules"
    )
    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, null=True, blank=True, related_name="alert_rules"
    )
    rule_type = models.CharField(max_length=24, choices=RULE_TYPES)
    threshold_value = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    is_active = models.BooleanField(default=True)
    notify_email = models.BooleanField(default=False)
    cooldown_minutes = models.PositiveIntegerField(default=60)
    last_triggered_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class AlertHistory(models.Model):
    rule = models.ForeignKey(AlertRule, on_delete=models.CASCADE, related_name="history")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alert_history"
    )
    message = models.TextField()
    dedup_key = models.CharField(max_length=120, db_index=True)
    email_sent = models.BooleanField(default=False)
    triggered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-triggered_at"]
