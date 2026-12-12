from rest_framework.routers import SimpleRouter

from .api import PayAgreementViewSet, PayrollRatesViewSet

router = SimpleRouter()
router.register("payroll/agreements", PayAgreementViewSet, basename="pay-agreement")
router.register("payroll/rates", PayrollRatesViewSet, basename="payroll-rates")

urlpatterns = router.urls
