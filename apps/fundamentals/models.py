from django.db import models
from apps.companies.models import Company


class FinancialStatement(models.Model):
    """Stores annual or quarterly financial statement line items without mixing periods."""

    PERIOD_CHOICES = [
        ("ANNUAL", "Annual"),
        ("QUARTERLY", "Quarterly"),
    ]

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name="financial_statements"
    )
    period_type = models.CharField(max_length=12, choices=PERIOD_CHOICES, db_index=True)
    fiscal_label = models.CharField(max_length=24)  # e.g., FY2025, Q2 FY26
    period_end_date = models.DateField(db_index=True)
    currency = models.CharField(max_length=3, default="INR")
    unit = models.CharField(max_length=24, default="Millions")

    # Income Statement (in raw currency units for arithmetic consistency; displayed with unit note)
    revenue = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    cost_of_revenue = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    gross_profit = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    operating_income = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    ebitda = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    interest_expense = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    net_income = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    eps = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    diluted_eps = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    forward_eps_estimate = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    expected_earnings_growth_pct = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True
    )

    # Balance Sheet
    total_assets = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    current_assets = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    inventory = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    cash_and_equivalents = models.DecimalField(
        max_digits=22, decimal_places=2, null=True, blank=True
    )
    total_liabilities = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    current_liabilities = models.DecimalField(
        max_digits=22, decimal_places=2, null=True, blank=True
    )
    total_debt = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    shareholders_equity = models.DecimalField(
        max_digits=22, decimal_places=2, null=True, blank=True
    )

    # Cash Flow Statement
    operating_cash_flow = models.DecimalField(
        max_digits=22, decimal_places=2, null=True, blank=True
    )
    capital_expenditure = models.DecimalField(
        max_digits=22, decimal_places=2, null=True, blank=True
    )
    free_cash_flow = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    dividends_paid = models.DecimalField(max_digits=22, decimal_places=2, null=True, blank=True)
    dividend_per_share = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)

    source = models.CharField(max_length=80, default="Demo Filings Feed")
    is_demo_data = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("company", "period_type", "fiscal_label")]
        ordering = ["-period_end_date"]

    def __str__(self) -> str:
        return f"{self.company.name} {self.period_type} {self.fiscal_label}"
