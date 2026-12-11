from django.urls import path
from rest_framework.routers import SimpleRouter

from .api import ClosedDayViewSet, OpeningHoursViewSet, ScheduleSettingsView

router = SimpleRouter()
router.register("scheduling/opening-hours", OpeningHoursViewSet, basename="opening-hours")
router.register("scheduling/closed-days", ClosedDayViewSet, basename="closed-day")

urlpatterns = [
    path("scheduling/settings/", ScheduleSettingsView.as_view(), name="schedule-settings"),
    *router.urls,
]
