from rest_framework.routers import SimpleRouter

from .api import ExpenseCategoryViewSet, ExpenseGroupViewSet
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

urlpatterns = router.urls
