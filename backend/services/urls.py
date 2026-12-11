from rest_framework.routers import SimpleRouter

from .stations_api import StationTypeViewSet, StationViewSet

router = SimpleRouter()
router.register("stations/types", StationTypeViewSet, basename="station-type")
router.register("stations/units", StationViewSet, basename="station")

urlpatterns = router.urls
