from django.urls import path
from .views import RiskAnalysisPostView, StockRiskAnalysisView

urlpatterns = [
    path("analyze/", RiskAnalysisPostView.as_view(), name="risk-analyze"),
    path("stock/<int:instrument_id>/", StockRiskAnalysisView.as_view(), name="risk-stock"),
]
