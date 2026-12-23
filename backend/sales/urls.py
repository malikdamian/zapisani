from rest_framework.routers import SimpleRouter

from .api import SaleViewSet
from .packages_api import PackageOfferViewSet, PackageViewSet
from .vouchers_api import VoucherViewSet

router = SimpleRouter()
router.register("sales", SaleViewSet, basename="sale")
router.register("vouchers", VoucherViewSet, basename="voucher")
router.register("package-offers", PackageOfferViewSet, basename="package-offer")
router.register("packages", PackageViewSet, basename="package")

urlpatterns = router.urls
