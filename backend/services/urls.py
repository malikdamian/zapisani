from rest_framework.routers import SimpleRouter

from .services_api import ServiceCategoryViewSet, ServiceViewSet
from .stations_api import StationTypeViewSet, StationViewSet

router = SimpleRouter()
router.register("stations/types", StationTypeViewSet, basename="station-type")
router.register("stations/units", StationViewSet, basename="station")
# Before "services", or /services/categories/ would look like the service "categories".
router.register("services/categories", ServiceCategoryViewSet, basename="service-category")
router.register("services", ServiceViewSet, basename="service")

urlpatterns = router.urls
