from rest_framework.routers import SimpleRouter

from .api import BookingViewSet
from .waitlist_api import WaitlistViewSet

router = SimpleRouter()
router.register("bookings", BookingViewSet, basename="booking")
router.register("waitlist", WaitlistViewSet, basename="waitlist")

urlpatterns = router.urls
