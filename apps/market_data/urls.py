from django.urls import path
from .views import (
    BatchQuotesView,
    ComparePricesView,
    DashboardOverviewView,
    HealthCheckView,
    InstrumentDetailView,
    InstrumentFundamentalsView,
    InstrumentListView,
    InstrumentPricesView,
    InstrumentRatiosView,
    ProviderStatusView,
)

urlpatterns = [
    path("health/", HealthCheckView.as_view(), name="health-check"),
    path("dashboard/overview/", DashboardOverviewView.as_view(), name="dashboard-overview"),
    path("quotes/batch/", BatchQuotesView.as_view(), name="batch-quotes"),
    path("instruments/compare-prices/", ComparePricesView.as_view(), name="compare-prices"),
    path("instruments/", InstrumentListView.as_view(), name="instrument-list"),
    path("instruments/<int:pk>/", InstrumentDetailView.as_view(), name="instrument-detail"),
    path("instruments/<int:pk>/prices/", InstrumentPricesView.as_view(), name="instrument-prices"),
    path("instruments/<int:pk>/fundamentals/", InstrumentFundamentalsView.as_view(), name="instrument-fundamentals"),
    path("instruments/<int:pk>/ratios/", InstrumentRatiosView.as_view(), name="instrument-ratios"),
    path("providers/status/", ProviderStatusView.as_view(), name="provider-status"),
]
