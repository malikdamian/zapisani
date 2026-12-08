from rest_framework.routers import SimpleRouter

from .api import ExpenseCategoryViewSet, ExpenseGroupViewSet

router = SimpleRouter()
router.register("finance/expense-groups", ExpenseGroupViewSet)
router.register("finance/expense-categories", ExpenseCategoryViewSet)

urlpatterns = router.urls
