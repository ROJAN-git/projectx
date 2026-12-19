from django.db import models
from apps.market_data.models import Instrument


class ForecastRecord(models.Model):
    """Persisted statistical stock forecast with explicit uncertainty and assumptions."""

    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, related_name="forecasts"
    )
    horizon_days = models.PositiveIntegerField(default=5)
    near_flat_threshold_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0.75)
    base_price = models.DecimalField(max_digits=16, decimal_places=4)
    estimated_return_pct = models.DecimalField(max_digits=8, decimal_places=4)
    price_range_low = models.DecimalField(max_digits=16, decimal_places=4)
    price_range_high = models.DecimalField(max_digits=16, decimal_places=4)
    prob_positive = models.DecimalField(max_digits=6, decimal_places=2)
    prob_negative = models.DecimalField(max_digits=6, decimal_places=2)
    prob_near_flat = models.DecimalField(max_digits=6, decimal_places=2)
    expected_upside_pct = models.DecimalField(max_digits=8, decimal_places=4)
    expected_downside_pct = models.DecimalField(max_digits=8, decimal_places=4)
    confidence_label = models.CharField(max_length=32)
    model_name = models.CharField(max_length=80)
    sufficient_evidence = models.BooleanField(default=True)
    key_factors = models.JSONField(default=list)
    major_risks = models.JSONField(default=list)
    metadata = models.JSONField(default=dict)
    is_demo_data = models.BooleanField(default=True)
    as_of = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Forecast({self.instrument.symbol} {self.horizon_days}D: {self.estimated_return_pct}%)"


class ForecastEvaluation(models.Model):
    """Out-of-sample walk-forward backtest evaluation record for transparency."""

    forecast = models.OneToOneField(
        ForecastRecord, on_delete=models.CASCADE, related_name="evaluation"
    )
    folds_evaluated = models.PositiveIntegerField(default=0)
    directional_accuracy_pct = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True
    )
    mae_return_pct = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    rmse_return_pct = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    net_strategy_return_after_costs_pct = models.DecimalField(
        max_digits=8, decimal_places=4, null=True, blank=True
    )
    transaction_cost_bps = models.DecimalField(max_digits=6, decimal_places=2, default=10.0)
    notes = models.TextField(blank=True)
