from rest_framework.routers import SimpleRouter

from .api import ExpenseCategoryViewSet, ExpenseGroupViewSet
from .expenses_api import ExpenseAttachmentViewSet, ExpenseViewSet
from .staff_costs_api import StaffCostViewSet

router = SimpleRouter()
router.register("finance/expense-groups", ExpenseGroupViewSet)
router.register("finance/expense-categories", ExpenseCategoryViewSet)
router.register("finance/expenses", ExpenseViewSet)
router.register("finance/expense-attachments", ExpenseAttachmentViewSet)
router.register("finance/staff-costs", StaffCostViewSet)

urlpatterns = router.urls
