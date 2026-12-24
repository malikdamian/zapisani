from django.urls import path
from rest_framework.routers import SimpleRouter

from .records_api import TreatmentRecordViewSet
from .templates_api import FormTemplateViewSet, TreatmentSettingsViewSet

router = SimpleRouter()
router.register("form-templates", FormTemplateViewSet, basename="form-template")
router.register("treatment-records", TreatmentRecordViewSet, basename="treatment-record")

urlpatterns = [
    path(
        "treatments/settings/",
        TreatmentSettingsViewSet.as_view({"get": "show", "patch": "change"}),
        name="treatment-settings",
    ),
    *router.urls,
]
