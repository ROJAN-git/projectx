from django.urls import path
from .views import (
    IndianCorporateActionsView,
    IndianIndicesView,
    IndianMoversView,
    IndianStocksView,
)

urlpatterns = [
    path("indices/", IndianIndicesView.as_view(), name="india-indices"),
    path("stocks/", IndianStocksView.as_view(), name="india-stocks"),
    path("movers/", IndianMoversView.as_view(), name="india-movers"),
    path("corporate-actions/", IndianCorporateActionsView.as_view(), name="india-corporate-actions"),
]
