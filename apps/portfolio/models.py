from django.conf import settings
from django.db import models
from apps.market_data.models import Instrument


class Portfolio(models.Model):
    """User-owned investment portfolio."""

    COST_BASIS_CHOICES = [
        ("WEIGHTED_AVG", "Weighted Average Cost"),
        ("FIFO", "First-In, First-Out (FIFO)"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="portfolios"
    )
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    base_currency = models.CharField(max_length=3, default="INR")
    cost_basis_method = models.CharField(
        max_length=16, choices=COST_BASIS_CHOICES, default="WEIGHTED_AVG"
    )
    benchmark_symbol = models.CharField(max_length=24, default="NIFTY50")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("user", "name")]
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.name} ({self.user.username})"


class PortfolioTransaction(models.Model):
    """Immutable cash or security ledger entry inside a portfolio."""

    TX_TYPES = [
        ("BUY", "Buy"),
        ("SELL", "Sell"),
        ("DIVIDEND", "Dividend"),
        ("DEPOSIT", "Cash Deposit"),
        ("WITHDRAWAL", "Cash Withdrawal"),
    ]

    portfolio = models.ForeignKey(
        Portfolio, on_delete=models.CASCADE, related_name="transactions"
    )
    instrument = models.ForeignKey(
        Instrument, on_delete=models.PROTECT, null=True, blank=True, related_name="portfolio_txs"
    )
    tx_type = models.CharField(max_length=12, choices=TX_TYPES)
    tx_date = models.DateField(db_index=True)
    quantity = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    price = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    fees = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    taxes = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    amount = models.DecimalField(max_digits=18, decimal_places=2, default=0)  # For DEPOSIT/WITHDRAWAL/DIVIDEND
    currency = models.CharField(max_length=3, default="INR")
    notes = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["tx_date", "id"]
