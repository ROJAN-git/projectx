from django.urls import path
from .views import USIndicesView, USSessionView, USStocksView

urlpatterns = [
    path("indices/", USIndicesView.as_view(), name="us-indices"),
    path("stocks/", USStocksView.as_view(), name="us-stocks"),
    path("session/", USSessionView.as_view(), name="us-session"),
]
