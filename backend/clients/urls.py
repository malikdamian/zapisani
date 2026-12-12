from rest_framework.routers import SimpleRouter

from .api import ClientSourceViewSet, ClientTagViewSet, ClientViewSet

router = SimpleRouter()
# Before "clients", or /clients/tags/ would look like the client "tags".
router.register("clients/tags", ClientTagViewSet, basename="client-tag")
router.register("clients/sources", ClientSourceViewSet, basename="client-source")
router.register("clients", ClientViewSet, basename="client")

urlpatterns = router.urls
