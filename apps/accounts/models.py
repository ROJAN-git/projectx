from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    """Stores user-specific platform preferences without sensitive brokerage credentials."""

    CURRENCY_CHOICES = [
        ("INR", "Indian Rupee (INR)"),
        ("USD", "US Dollar (USD)"),
    ]
    MARKET_CHOICES = [
        ("IN", "India (NSE / BSE)"),
        ("US", "United States (NYSE / Nasdaq)"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    preferred_currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default="INR")
    default_market = models.CharField(max_length=2, choices=MARKET_CHOICES, default="IN")
    theme = models.CharField(max_length=10, default="dark")
    email_alerts_enabled = models.BooleanField(default=False)
    near_flat_threshold_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0.75)
    dashboard_layout = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Profile({self.user.username})"
