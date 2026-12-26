"""Addresses that need no login, for the public booking page only (ADR 016)."""

from django.urls import path

from .phone_api import ConfirmCodeView, OnlineClientView, OnlineLogoutView, PhoneCheckView
from .public_api import OnlineLogoView, OnlineSalonView, OnlineTimesView

urlpatterns = [
    path("public/<slug:salon>/info/", OnlineSalonView.as_view(), name="online-salon"),
    path("public/<slug:salon>/logo/", OnlineLogoView.as_view(), name="online-logo"),
    path("public/<slug:salon>/times/", OnlineTimesView.as_view(), name="online-times"),
    path("public/<slug:salon>/phone-checks/", PhoneCheckView.as_view(), name="online-phone-checks"),
    path(
        "public/<slug:salon>/phone-checks/<uuid:check_id>/confirm/",
        ConfirmCodeView.as_view(),
        name="online-phone-check-confirm",
    ),
    path("public/<slug:salon>/me/", OnlineClientView.as_view(), name="online-me"),
    path("public/<slug:salon>/logout/", OnlineLogoutView.as_view(), name="online-logout"),
]
