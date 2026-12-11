from rest_framework.routers import SimpleRouter

from .api import ExpenseCategoryViewSet, ExpenseGroupViewSet
from .cash_desk_api import (
    CashDayCloseViewSet,
    CashDeskExpenseViewSet,
    CashDeskPaymentViewSet,
    CashDeskViewSet,
)
from .dashboard_api import DashboardViewSet
from .expenses_api import ExpenseAttachmentViewSet, ExpenseViewSet
from .recurring_api import RecurringExpenseOccurrenceViewSet, RecurringExpenseViewSet
from .revenue_api import RevenueSourceViewSet, RevenueViewSet
from .staff_costs_api import StaffCostViewSet

router = SimpleRouter()
router.register("finance/expense-groups", ExpenseGroupViewSet)
router.register("finance/expense-categories", ExpenseCategoryViewSet)
router.register("finance/expenses", ExpenseViewSet)
router.register("finance/expense-attachments", ExpenseAttachmentViewSet)
router.register("finance/staff-costs", StaffCostViewSet)
router.register("finance/recurring-expenses", RecurringExpenseViewSet)
router.register("finance/recurring-expense-entries", RecurringExpenseOccurrenceViewSet)
router.register("finance/revenue-sources", RevenueSourceViewSet)
router.register("finance/revenue", RevenueViewSet)
router.register("finance/dashboard", DashboardViewSet, basename="finance-dashboard")
router.register("finance/cash-desk/payments", CashDeskPaymentViewSet, basename="cash-desk-payment")
router.register("finance/cash-desk/expenses", CashDeskExpenseViewSet, basename="cash-desk-expense")
router.register("finance/cash-desk/closes", CashDayCloseViewSet, basename="cash-day-close")
router.register("finance/cash-desk", CashDeskViewSet, basename="cash-desk")

urlpatterns = router.urls
