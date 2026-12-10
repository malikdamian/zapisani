"""Recurring expenses (FIN-4): due dates, entries to confirm, confirming and skipping."""

import calendar
import itertools
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from core.models import Tenant, User

from .models import (
    Expense,
    Frequency,
    OccurrenceStatus,
    RecurringExpense,
    RecurringExpenseOccurrence,
    net_from_gross,
)

MONTHS_BETWEEN = {Frequency.MONTHLY: 1, Frequency.QUARTERLY: 3, Frequency.YEARLY: 12}


class NotPending(Exception):
    """The entry was already confirmed or skipped."""


def tenant_today(tenant: Tenant) -> date:
    return timezone.localdate(timezone=ZoneInfo(tenant.time_zone))


def add_months(day: date, months: int) -> date:
    """The same day ``months`` later; days 29 to 31 fall on the last day of shorter months."""
    years, month_index = divmod(day.month - 1 + months, 12)
    year, month = day.year + years, month_index + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def due_dates(recurring: RecurringExpense, *, after: date | None, until: date) -> Iterator[date]:
    """Due dates up to ``until`` (and the end date), in months later than the one of ``after``.

    Comparing months, not days, keeps a changed payment day from adding a second entry to a
    month that already has one.
    """
    last = min(until, recurring.end_date) if recurring.end_date else until
    step = MONTHS_BETWEEN[Frequency(recurring.frequency)]
    for number in itertools.count():
        due = add_months(recurring.first_due_date, number * step)
        if due > last:
            return
        if after is None or (due.year, due.month) > (after.year, after.month):
            yield due


def last_due_date(recurring: RecurringExpense) -> date | None:
    if hasattr(recurring, "last_due_date"):
        annotated: date | None = recurring.last_due_date
        return annotated
    latest: date | None = recurring.occurrences.aggregate(latest=Max("due_date"))["latest"]
    return latest


def next_due_date(recurring: RecurringExpense) -> date | None:
    """The first due date without an entry yet; empty when the expense ended or is archived."""
    if recurring.is_archived:
        return None
    return next(due_dates(recurring, after=last_due_date(recurring), until=date.max), None)


def create_due_entries(
    recurring: RecurringExpense, today: date | None = None, *, skip_past_months: bool = False
) -> int:
    """Create the entries to confirm that are due by ``today``. Returns how many were made.

    With ``skip_past_months`` the ones of months before the current one are made as skipped:
    they still exist, so no later run adds them again.
    """
    if recurring.is_archived:
        return 0
    today = today or tenant_today(recurring.tenant)
    month_start = today.replace(day=1)
    latest = recurring.occurrences.aggregate(latest=Max("due_date"))["latest"]
    created = 0
    for due in due_dates(recurring, after=latest, until=today):
        status = (
            OccurrenceStatus.SKIPPED
            if skip_past_months and due < month_start
            else OccurrenceStatus.PENDING
        )
        try:
            with transaction.atomic():
                RecurringExpenseOccurrence.objects.create(
                    tenant=recurring.tenant,
                    recurring_expense=recurring,
                    due_date=due,
                    status=status,
                )
        except IntegrityError:
            # The hourly task and a save of the recurring expense made it at the same time.
            continue
        created += 1
    return created


def _lock_pending(occurrence: RecurringExpenseOccurrence) -> RecurringExpenseOccurrence:
    locked = (
        RecurringExpenseOccurrence.objects.select_for_update()
        .select_related("recurring_expense__category")
        .get(pk=occurrence.pk)
    )
    if locked.status != OccurrenceStatus.PENDING:
        raise NotPending
    return locked


@transaction.atomic
def confirm(
    occurrence: RecurringExpenseOccurrence,
    *,
    user: User,
    gross_amount: Decimal | None = None,
    on: date | None = None,
) -> RecurringExpenseOccurrence:
    """Turn an entry into an expense with the current values of its recurring expense."""
    occurrence = _lock_pending(occurrence)
    recurring = occurrence.recurring_expense
    gross = recurring.gross_amount if gross_amount is None else gross_amount
    occurrence.expense = Expense.objects.create(
        tenant=occurrence.tenant,
        date=on or occurrence.due_date,
        gross_amount=gross,
        vat_rate=recurring.vat_rate,
        net_amount=net_from_gross(gross, recurring.vat_rate),
        category=recurring.category,
        supplier=recurring.supplier,
        payment_method=recurring.payment_method,
        description=recurring.name,
        created_by=user,
    )
    occurrence.status = OccurrenceStatus.CONFIRMED
    occurrence.save(update_fields=["status", "expense", "updated_at"])
    return occurrence


@transaction.atomic
def skip(occurrence: RecurringExpenseOccurrence) -> RecurringExpenseOccurrence:
    occurrence = _lock_pending(occurrence)
    occurrence.status = OccurrenceStatus.SKIPPED
    occurrence.save(update_fields=["status", "updated_at"])
    return occurrence
