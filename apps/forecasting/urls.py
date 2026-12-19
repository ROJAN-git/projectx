from django.urls import path
from .views import StockForecastCreateView, StockForecastHistoryView

urlpatterns = [
    path("stock/", StockForecastCreateView.as_view(), name="forecast-stock-create"),
    path("stock/<int:instrument_id>/", StockForecastHistoryView.as_view(), name="forecast-stock-history"),
]
