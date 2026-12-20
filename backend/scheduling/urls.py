from django.urls import path
from rest_framework.routers import SimpleRouter

from .api import ClosedDayViewSet, OpeningHoursViewSet, ScheduleSettingsView
from .blocks_api import BlockKindViewSet, CalendarBlockViewSet
from .calendar_api import ScheduleCalendarView
from .shifts_api import WorkShiftViewSet
from .time_off_api import TimeOffViewSet

router = SimpleRouter()
router.register("scheduling/opening-hours", OpeningHoursViewSet, basename="opening-hours")
router.register("scheduling/closed-days", ClosedDayViewSet, basename="closed-day")
router.register("scheduling/shifts", WorkShiftViewSet, basename="shift")
router.register("scheduling/time-off", TimeOffViewSet, basename="time-off")
router.register("scheduling/block-kinds", BlockKindViewSet, basename="block-kind")
router.register("scheduling/blocks", CalendarBlockViewSet, basename="block")

urlpatterns = [
    path("scheduling/settings/", ScheduleSettingsView.as_view(), name="schedule-settings"),
    path("scheduling/calendar/", ScheduleCalendarView.as_view(), name="schedule-calendar"),
    *router.urls,
]
