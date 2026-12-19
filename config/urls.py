from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="api-schema"), name="api-docs"),
    path("api/v1/", include("apps.market_data.urls")),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/markets/india/", include("apps.indian_markets.urls")),
    path("api/v1/markets/us/", include("apps.us_markets.urls")),
    path("api/v1/analysis/", include("apps.companies.urls")),
    path("api/v1/forecasts/", include("apps.forecasting.urls")),
    path("api/v1/gold/", include("apps.gold.urls")),
    path("api/v1/news/", include("apps.news.urls")),
    path("api/v1/order-flow/", include("apps.technical_analysis.urls")),
    path("api/v1/portfolio/", include("apps.portfolio.urls")),
    path("api/v1/calculators/", include("apps.portfolio.calculator_urls")),
    path("api/v1/risk/", include("apps.risk.urls")),
    path("api/v1/watchlists/", include("apps.watchlists.urls")),
    path("api/v1/alerts/", include("apps.notifications.urls")),
]
