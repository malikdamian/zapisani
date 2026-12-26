from django.urls import path

from .api import OnlineBookingSettingsViewSet

urlpatterns = [
    path(
        "online/settings/",
        OnlineBookingSettingsViewSet.as_view({"get": "show", "patch": "change"}),
        name="online-settings",
    ),
    path(
        "online/settings/logo/",
        OnlineBookingSettingsViewSet.as_view(
            {"get": "logo", "post": "upload_logo", "delete": "remove_logo"}
        ),
        name="online-settings-logo",
    ),
]
