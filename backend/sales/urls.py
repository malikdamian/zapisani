from rest_framework.routers import SimpleRouter

from .api import SaleViewSet
from .vouchers_api import VoucherViewSet

router = SimpleRouter()
router.register("sales", SaleViewSet, basename="sale")
router.register("vouchers", VoucherViewSet, basename="voucher")

urlpatterns = router.urls
