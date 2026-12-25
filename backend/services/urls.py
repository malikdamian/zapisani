from django.urls import path
from rest_framework.routers import SimpleRouter

from .add_ons_api import AddOnViewSet
from .import_api import PriceImportPreviewView, PriceImportView
from .services_api import ServiceCategoryViewSet, ServiceViewSet
from .stations_api import StationTypeViewSet, StationViewSet

router = SimpleRouter()
router.register("stations/types", StationTypeViewSet, basename="station-type")
router.register("stations/units", StationViewSet, basename="station")
# Before "services", or /services/categories/ would look like the service "categories".
router.register("services/add-ons", AddOnViewSet, basename="add-on")
router.register("services/categories", ServiceCategoryViewSet, basename="service-category")
router.register("services", ServiceViewSet, basename="service")

# Before the router, for the same reason.
urlpatterns = [
    path(
        "services/import/preview/",
        PriceImportPreviewView.as_view(),
        name="service-import-preview",
    ),
    path("services/import/", PriceImportView.as_view(), name="service-import"),
    *router.urls,
]
