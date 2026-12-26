"""Addresses that need no login, for the public booking page only (ADR 016)."""

from django.urls import path

from .public_api import OnlineLogoView, OnlineSalonView, OnlineTimesView

urlpatterns = [
    path("public/<slug:salon>/info/", OnlineSalonView.as_view(), name="online-salon"),
    path("public/<slug:salon>/logo/", OnlineLogoView.as_view(), name="online-logo"),
    path("public/<slug:salon>/times/", OnlineTimesView.as_view(), name="online-times"),
]
