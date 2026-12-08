from rest_framework.routers import SimpleRouter

from .api import StaffMemberViewSet

router = SimpleRouter()
router.register("staff/members", StaffMemberViewSet)

urlpatterns = router.urls
