from django.urls import path
from rest_framework.routers import SimpleRouter

from .api import BookingViewSet
from .returns_api import DueClientsView, ReturnDecisionViewSet
from .waitlist_api import WaitlistViewSet

router = SimpleRouter()
router.register("bookings", BookingViewSet, basename="booking")
router.register("waitlist", WaitlistViewSet, basename="waitlist")
router.register("return-decisions", ReturnDecisionViewSet, basename="return-decision")

urlpatterns = [path("returns/", DueClientsView.as_view(), name="returns"), *router.urls]
