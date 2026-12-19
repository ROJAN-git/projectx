from rest_framework import serializers
from .models import FinancialStatement


class FinancialStatementSerializer(serializers.ModelSerializer):
    class Meta:
        model = FinancialStatement
        fields = [
            "id",
            "period_type",
            "fiscal_label",
            "period_end_date",
            "currency",
            "unit",
            "revenue",
            "cost_of_revenue",
            "gross_profit",
            "operating_income",
            "ebitda",
            "interest_expense",
            "net_income",
            "eps",
            "diluted_eps",
            "forward_eps_estimate",
            "expected_earnings_growth_pct",
            "total_assets",
            "current_assets",
            "inventory",
            "cash_and_equivalents",
            "total_liabilities",
            "current_liabilities",
            "total_debt",
            "shareholders_equity",
            "operating_cash_flow",
            "capital_expenditure",
            "free_cash_flow",
            "dividends_paid",
            "dividend_per_share",
            "source",
            "is_demo_data",
        ]
