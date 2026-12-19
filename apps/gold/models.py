from django.db import models


class GoldObservation(models.Model):
    """Timestamped international spot gold and Indian domestic gold observations."""

    date = models.DateField(db_index=True)
    city = models.CharField(max_length=64, default="Mumbai")
    intl_spot_usd_per_oz = models.DecimalField(max_digits=12, decimal_places=2)
    gold_futures_usd_per_oz = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    usd_inr_rate = models.DecimalField(max_digits=10, decimal_places=4)
    domestic_24k_per_10g_inr = models.DecimalField(max_digits=12, decimal_places=2)
    domestic_22k_per_10g_inr = models.DecimalField(max_digits=12, decimal_places=2)
    domestic_premium_pct = models.DecimalField(max_digits=6, decimal_places=2, default=0.50)
    import_duty_pct = models.DecimalField(max_digits=6, decimal_places=2, default=6.00)
    gst_pct = models.DecimalField(max_digits=5, decimal_places=2, default=3.00)
    dxy_index = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    us_10y_yield_pct = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    source = models.CharField(max_length=120, default="Demo Bullion & FX Feed")
    is_demo_data = models.BooleanField(default=True)
    observed_at = models.DateTimeField()

    class Meta:
        unique_together = [("date", "city")]
        ordering = ["-date"]

    def __str__(self) -> str:
        return f"Gold({self.city} {self.date}: 24K ₹{self.domestic_24k_per_10g_inr}/10g)"


class GoldForecast(models.Model):
    """Persisted one-week Indian gold price forecast record."""

    city = models.CharField(max_length=64, default="Mumbai")
    purity = models.CharField(max_length=8, default="24K")
    forecast_start_date = models.DateField()
    forecast_end_date = models.DateField()
    last_domestic_per_10g_inr = models.DecimalField(max_digits=12, decimal_places=2)
    intl_spot_usd_per_oz = models.DecimalField(max_digits=12, decimal_places=2)
    usd_inr_rate = models.DecimalField(max_digits=10, decimal_places=4)
    estimated_change_pct = models.DecimalField(max_digits=6, decimal_places=2)
    estimated_range_low_10g_inr = models.DecimalField(max_digits=12, decimal_places=2)
    estimated_range_high_10g_inr = models.DecimalField(max_digits=12, decimal_places=2)
    prob_bullish = models.DecimalField(max_digits=5, decimal_places=2)
    prob_neutral = models.DecimalField(max_digits=5, decimal_places=2)
    prob_bearish = models.DecimalField(max_digits=5, decimal_places=2)
    drivers_up = models.JSONField(default=list)
    drivers_down = models.JSONField(default=list)
    missing_inputs = models.JSONField(default=list)
    is_demo_data = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
