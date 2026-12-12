from django.urls import path
from rest_framework.routers import SimpleRouter

from .api import ClientSourceViewSet, ClientTagViewSet, ClientViewSet
from .import_api import ClientImportNextVisitsView, ClientImportPreviewView, ClientImportView

router = SimpleRouter()
# Before "clients", or /clients/tags/ would look like the client "tags".
router.register("clients/tags", ClientTagViewSet, basename="client-tag")
router.register("clients/sources", ClientSourceViewSet, basename="client-source")
router.register("clients", ClientViewSet, basename="client")

# Before the router, for the same reason.
urlpatterns = [
    path(
        "clients/import/preview/", ClientImportPreviewView.as_view(), name="client-import-preview"
    ),
    path(
        "clients/import/next-visits/",
        ClientImportNextVisitsView.as_view(),
        name="client-import-next-visits",
    ),
    path("clients/import/", ClientImportView.as_view(), name="client-import"),
    *router.urls,
]
