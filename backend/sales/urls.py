from rest_framework.routers import SimpleRouter

from .api import SaleViewSet

router = SimpleRouter()
router.register("sales", SaleViewSet, basename="sale")

urlpatterns = router.urls
