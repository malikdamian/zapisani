from django.conf import settings
from django.contrib import admin
from django.urls import URLPattern, URLResolver, include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns: list[URLPattern | URLResolver] = [
    path("admin/", admin.site.urls),
    path("api/", include("core.urls")),
    path("api/", include("finance.urls")),
    path("api/", include("staff.urls")),
    path("api/", include("services.urls")),
    path("api/", include("scheduling.urls")),
    path("api/", include("clients.urls")),
    path("api/", include("bookings.urls")),
    path("api/", include("sales.urls")),
    path("api/", include("payroll.urls")),
    path("api/", include("reports.urls")),
    path("api/", include("messaging.urls")),
    path("api/", include("treatments.urls")),
    path("api/", include("online.urls")),
    path("api/", include("online.public_urls")),
]

if settings.DEBUG:
    urlpatterns += [
        path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
        path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="api-docs"),
    ]
