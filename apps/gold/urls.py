from django.urls import path
from .views import GoldConvertView, GoldForecastView, GoldOverviewView

urlpatterns = [
    path("overview/", GoldOverviewView.as_view(), name="gold-overview"),
    path("convert/", GoldConvertView.as_view(), name="gold-convert"),
    path("forecast/", GoldForecastView.as_view(), name="gold-forecast"),
]
