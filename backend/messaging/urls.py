from django.urls import path
from rest_framework.routers import SimpleRouter

from .api import (
    MessageTemplateViewSet,
    MessagingSettingsViewSet,
    MessagingStatusView,
    MessagingTestView,
)
from .reports import DeliveryReportView

router = SimpleRouter()
router.register("messaging/templates", MessageTemplateViewSet, basename="message-template")

urlpatterns = [
    path(
        "messaging/settings/",
        MessagingSettingsViewSet.as_view({"get": "show", "patch": "change"}),
        name="messaging-settings",
    ),
    path("messaging/status/", MessagingStatusView.as_view(), name="messaging-status"),
    path("messaging/test/", MessagingTestView.as_view(), name="messaging-test"),
    path(
        "messaging/sms/callback/<str:secret>/",
        DeliveryReportView.as_view(),
        name="messaging-delivery-report",
    ),
    *router.urls,
]
