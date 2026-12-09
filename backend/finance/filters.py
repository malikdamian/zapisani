from django.db.models import Q, QuerySet
from django_filters import rest_framework as filters

from .models import Expense, PaymentMethod, Revenue


# django-filter has no type hints.
class ExpenseFilter(filters.FilterSet):  # type: ignore[misc]
    date = filters.DateFromToRangeFilter()
    group = filters.NumberFilter(field_name="category__group")
    category = filters.NumberFilter()
    payment_method = filters.ChoiceFilter(choices=PaymentMethod.choices)
    is_archived = filters.BooleanFilter()
    search = filters.CharFilter(method="filter_search", label="Supplier, description or category")

    class Meta:
        model = Expense
        fields: list[str] = []

    def filter_search(
        self, queryset: QuerySet[Expense], name: str, value: str
    ) -> QuerySet[Expense]:
        return queryset.filter(
            Q(supplier__icontains=value)
            | Q(description__icontains=value)
            | Q(category__name__icontains=value)
        )


class RevenueFilter(filters.FilterSet):  # type: ignore[misc]
    date = filters.DateFromToRangeFilter()
    source = filters.NumberFilter()
    payment_method = filters.ChoiceFilter(choices=PaymentMethod.choices)
    is_archived = filters.BooleanFilter()

    class Meta:
        model = Revenue
        fields: list[str] = []
