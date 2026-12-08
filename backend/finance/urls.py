from rest_framework.routers import SimpleRouter

from .api import ExpenseCategoryViewSet, ExpenseGroupViewSet
from .expenses_api import ExpenseAttachmentViewSet, ExpenseViewSet

router = SimpleRouter()
router.register("finance/expense-groups", ExpenseGroupViewSet)
router.register("finance/expense-categories", ExpenseCategoryViewSet)
router.register("finance/expenses", ExpenseViewSet)
router.register("finance/expense-attachments", ExpenseAttachmentViewSet)

urlpatterns = router.urls
