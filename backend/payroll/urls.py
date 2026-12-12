from django.urls import path
from rest_framework.routers import SimpleRouter

from .api import PayAgreementViewSet, PayrollRatesViewSet
from .mine_api import MyPayView
from .months_api import PayrollEntryViewSet, PayrollMonthViewSet

router = SimpleRouter()
router.register("payroll/agreements", PayAgreementViewSet, basename="pay-agreement")
router.register("payroll/rates", PayrollRatesViewSet, basename="payroll-rates")
router.register("payroll/months", PayrollMonthViewSet, basename="payroll-month")
router.register("payroll/entries", PayrollEntryViewSet, basename="payroll-entry")

urlpatterns = [path("payroll/my/", MyPayView.as_view(), name="payroll-my"), *router.urls]
