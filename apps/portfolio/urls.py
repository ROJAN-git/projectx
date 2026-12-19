from django.urls import path
from .views import (
    PortfolioCSVExportView,
    PortfolioCSVImportView,
    PortfolioDetailView,
    PortfolioListCreateView,
    PortfolioPerformanceView,
    PortfolioTransactionCreateView,
)

urlpatterns = [
    path("", PortfolioListCreateView.as_view(), name="portfolio-list-create"),
    path("<int:pk>/", PortfolioDetailView.as_view(), name="portfolio-detail"),
    path("transactions/", PortfolioTransactionCreateView.as_view(), name="portfolio-tx-create"),
    path("performance/", PortfolioPerformanceView.as_view(), name="portfolio-performance"),
    path("<int:pk>/export-csv/", PortfolioCSVExportView.as_view(), name="portfolio-export-csv"),
    path("<int:pk>/import-csv/", PortfolioCSVImportView.as_view(), name="portfolio-import-csv"),
]
