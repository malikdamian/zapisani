from django.urls import path
from rest_framework.routers import SimpleRouter

from .api import (
    MessageTemplateViewSet,
    MessagingSettingsViewSet,
    MessagingStatusView,
    MessagingTestView,
)
from .campaigns_api import CampaignViewSet
from .care_api import CareSetViewSet
from .log_api import MessageViewSet, MessagingSummaryView
from .reports import DeliveryReportView
from .returns_api import ReturnSmsSummaryView, ReturnSmsView
from .send_api import ClientMessagesView, SendPreviewView, SendView
from .visits_api import AfterVisitActionView, CareActionView, VisitMessagesView

router = SimpleRouter()
router.register("messaging/templates", MessageTemplateViewSet, basename="message-template")
router.register("messaging/campaigns", CampaignViewSet, basename="campaign")
router.register("messaging/care-sets", CareSetViewSet, basename="care-set")
router.register("messaging/messages", MessageViewSet, basename="message")

urlpatterns = [
    path(
        "messaging/settings/",
        MessagingSettingsViewSet.as_view({"get": "show", "patch": "change"}),
        name="messaging-settings",
    ),
    path("messaging/status/", MessagingStatusView.as_view(), name="messaging-status"),
    path("messaging/summary/", MessagingSummaryView.as_view(), name="messaging-summary"),
    path("messaging/test/", MessagingTestView.as_view(), name="messaging-test"),
    path("messaging/send/", SendView.as_view(), name="messaging-send"),
    path("messaging/send/preview/", SendPreviewView.as_view(), name="messaging-send-preview"),
    path(
        "messaging/returns/summary/",
        ReturnSmsSummaryView.as_view(),
        name="messaging-returns-summary",
    ),
    path(
        "messaging/returns/<int:client_id>/",
        ReturnSmsView.as_view(),
        name="messaging-return",
    ),
    path(
        "messaging/clients/<int:client_id>/",
        ClientMessagesView.as_view(),
        name="messaging-client",
    ),
    path(
        "messaging/visits/<int:booking_id>/",
        VisitMessagesView.as_view(),
        name="messaging-visit",
    ),
    path(
        "messaging/visits/<int:booking_id>/after-visit/",
        AfterVisitActionView.as_view(),
        name="messaging-visit-after-visit",
    ),
    path(
        "messaging/visits/<int:booking_id>/care/<int:care_message_id>/",
        CareActionView.as_view(),
        name="messaging-visit-care",
    ),
    path(
        "messaging/sms/callback/<str:secret>/",
        DeliveryReportView.as_view(),
        name="messaging-delivery-report",
    ),
    *router.urls,
]
