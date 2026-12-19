from django.conf import settings
from django.db import models
from apps.market_data.models import Instrument


class Watchlist(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="watchlists"
    )
    name = models.CharField(max_length=120)
    strategy_or_sector = models.CharField(max_length=100, default="General")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("user", "name")]
        ordering = ["id"]


class WatchlistItem(models.Model):
    watchlist = models.ForeignKey(
        Watchlist, on_delete=models.CASCADE, related_name="items"
    )
    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, related_name="watchlist_items"
    )
    target_price = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("watchlist", "instrument")]
