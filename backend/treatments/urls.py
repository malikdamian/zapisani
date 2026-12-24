from django.urls import path
from rest_framework.routers import SimpleRouter

from .templates_api import FormTemplateViewSet, TreatmentSettingsViewSet

router = SimpleRouter()
router.register("form-templates", FormTemplateViewSet, basename="form-template")

urlpatterns = [
    path(
        "treatments/settings/",
        TreatmentSettingsViewSet.as_view({"get": "show", "patch": "change"}),
        name="treatment-settings",
    ),
    *router.urls,
]
