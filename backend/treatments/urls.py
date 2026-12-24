from django.urls import path
from rest_framework.routers import SimpleRouter

from .client_api import AccessLogViewSet, ClientTreatmentsViewSet, HealthConsentViewSet
from .records_api import TreatmentRecordViewSet
from .retention_api import RetentionViewSet
from .signed_forms_api import SignedFormViewSet
from .signing_api import SigningViewSet, VisitFormsViewSet
from .templates_api import FormTemplateViewSet, TreatmentSettingsViewSet

router = SimpleRouter()
router.register("form-templates", FormTemplateViewSet, basename="form-template")
router.register("treatment-records", TreatmentRecordViewSet, basename="treatment-record")
router.register("signed-forms", SignedFormViewSet, basename="signed-form")

urlpatterns = [
    path(
        "treatments/settings/",
        TreatmentSettingsViewSet.as_view({"get": "show", "patch": "change"}),
        name="treatment-settings",
    ),
    path(
        "treatments/retention/",
        RetentionViewSet.as_view({"get": "show", "post": "erase"}),
        name="treatment-retention",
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
    path(
        "clients/<int:pk>/treatments/",
        ClientTreatmentsViewSet.as_view({"get": "show"}),
        name="client-treatments",
    ),
    path(
        "clients/<int:pk>/treatments/log/",
        AccessLogViewSet.as_view({"get": "show"}),
        name="client-treatments-log",
    ),
    path(
        "clients/<int:pk>/health-consent/",
        HealthConsentViewSet.as_view({"get": "show", "post": "withdraw"}),
        name="client-health-consent",
    ),
    path("signing/current/", SigningViewSet.as_view({"get": "current"}), name="signing-current"),
    path("signing/open/", SigningViewSet.as_view({"post": "open"}), name="signing-open"),
    path("signing/sign/", SigningViewSet.as_view({"post": "sign"}), name="signing-sign"),
    path(
        "signing/no-guardian/",
        SigningViewSet.as_view({"post": "no_guardian"}),
        name="signing-no-guardian",
    ),
    path("signing/unlock/", SigningViewSet.as_view({"post": "unlock"}), name="signing-unlock"),
    *router.urls,
]
