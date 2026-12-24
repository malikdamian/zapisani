from django.urls import path
from rest_framework.routers import SimpleRouter

from .records_api import TreatmentRecordViewSet
from .signing_api import SigningViewSet, VisitFormsViewSet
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
    path(
        "bookings/<int:pk>/forms/", VisitFormsViewSet.as_view({"get": "show"}), name="visit-forms"
    ),
    path(
        "bookings/<int:pk>/forms/hand-over/",
        VisitFormsViewSet.as_view({"post": "hand_over"}),
        name="visit-forms-hand-over",
    ),
    path(
        "bookings/<int:pk>/forms/cancel/",
        VisitFormsViewSet.as_view({"post": "cancel"}),
        name="visit-forms-cancel",
    ),
    path("signing/current/", SigningViewSet.as_view({"get": "current"}), name="signing-current"),
    path("signing/unlock/", SigningViewSet.as_view({"post": "unlock"}), name="signing-unlock"),
    *router.urls,
]
