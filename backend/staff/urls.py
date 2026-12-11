from rest_framework.routers import SimpleRouter

from .api import StaffMemberViewSet
from .commission_api import CommissionRateViewSet

router = SimpleRouter()
router.register("staff/members", StaffMemberViewSet)
router.register("staff/commission-rates", CommissionRateViewSet, basename="commission-rate")

urlpatterns = router.urls
