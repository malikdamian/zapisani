from datetime import date
from decimal import Decimal

from finance.models import Expense, ExpenseCategory


def category(tenant, name="Czynsz za wynajem") -> ExpenseCategory:
    return ExpenseCategory.objects.get(tenant=tenant, name=name)


def make_expense(tenant, **fields) -> Expense:
    values = {
        "date": date(2026, 11, 10),
        "gross_amount": Decimal("100.00"),
        "category": category(tenant),
        "payment_method": "card",
    } | fields
    return Expense.objects.create(tenant=tenant, **values)
