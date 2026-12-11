from django.urls import path
from rest_framework.routers import SimpleRouter

from .api import ClosedDayViewSet, OpeningHoursViewSet, ScheduleSettingsView
from .shifts_api import WorkShiftViewSet

router = SimpleRouter()
router.register("scheduling/opening-hours", OpeningHoursViewSet, basename="opening-hours")
router.register("scheduling/closed-days", ClosedDayViewSet, basename="closed-day")
router.register("scheduling/shifts", WorkShiftViewSet, basename="shift")

urlpatterns = [
    path("scheduling/settings/", ScheduleSettingsView.as_view(), name="schedule-settings"),
    *router.urls,
]
