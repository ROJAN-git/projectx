from django.urls import path
from apps.risk.views import RiskAnalysisPostView
from .views import CompanyComparisonView

urlpatterns = [
    path("compare/", CompanyComparisonView.as_view(), name="company-compare"),
    path("risk/", RiskAnalysisPostView.as_view(), name="analysis-risk"),
]
