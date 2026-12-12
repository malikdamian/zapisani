"""Contracts and the year's payroll rates (PAY-1, DECISIONS.md "Pay")."""

from decimal import Decimal
from typing import Any

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from core.models import TenantScopedModel
from staff.models import StaffMember

from .calculation import Rates


class ContractType(models.TextChoices):
    EMPLOYMENT = "employment", _("Employment contract")
    MANDATE = "mandate", _("Contract of mandate")
    B2B = "b2b", _("B2B")


class PayAgreement(TenantScopedModel):
    """A person's contract from a date. The row valid on a month's first day sets that month's
    pay; a change adds a row, so past months keep theirs."""

    staff_member = models.ForeignKey(
        StaffMember,
        on_delete=models.PROTECT,
        related_name="pay_agreements",
        verbose_name=_("person"),
    )
    contract_type = models.CharField(
        _("contract"),
        max_length=12,
        choices=ContractType.choices,
        default=ContractType.EMPLOYMENT,
    )
    gross_salary = models.DecimalField(
        _("gross salary"),
        max_digits=10,
        decimal_places=2,
        default=Decimal(0),
        validators=[MinValueValidator(0)],
    )
    valid_from = models.DateField(_("valid from"))
    # A student under 26 on a mandate pays no ZUS, no health insurance and no tax (PIT-0).
    student_under_26 = models.BooleanField(_("student under 26"), default=False)
    # Voluntary on a mandate; an employment contract always has it.
    sickness_insurance = models.BooleanField(_("sickness insurance"), default=False)

    class Meta:
        verbose_name = _("contract")
        verbose_name_plural = _("contracts")
        ordering = ["staff_member", "valid_from", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["staff_member", "valid_from"], name="pay_agreement_one_per_day"
            ),
            models.CheckConstraint(condition=Q(gross_salary__gte=0), name="pay_agreement_gross"),
            models.CheckConstraint(
                condition=Q(contract_type=ContractType.MANDATE)
                | Q(student_under_26=False, sickness_insurance=False),
                name="pay_agreement_mandate_options",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.staff_member} {self.contract_type} from {self.valid_from}"


def _percent(label: Any, default: str) -> Any:
    return models.DecimalField(
        label,
        max_digits=5,
        decimal_places=2,
        default=Decimal(default),
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )


def _amount(label: Any, default: str) -> Any:
    return models.DecimalField(
        label,
        max_digits=10,
        decimal_places=2,
        default=Decimal(default),
        validators=[MinValueValidator(0)],
    )


class PayrollRates(TenantScopedModel):
    """One year's rates. New years start from the previous year's row with the law's changes
    from ``rates.py``; the salon's accountant confirms them and the owner corrects them."""

    year = models.PositiveSmallIntegerField(_("year"))
    pension_employee = _percent(_("pension, employee (%)"), "9.76")
    pension_employer = _percent(_("pension, employer (%)"), "9.76")
    disability_employee = _percent(_("disability, employee (%)"), "1.50")
    disability_employer = _percent(_("disability, employer (%)"), "6.50")
    sickness_employee = _percent(_("sickness (%)"), "2.45")
    # 1.67% for a business that reports at most nine insured people.
    accident_employer = _percent(_("accident (%)"), "1.67")
    health = _percent(_("health insurance (%)"), "9.00")
    labour_fund = _percent(_("Labour Fund (%)"), "2.45")
    fgsp = _percent(_("FGŚP (%)"), "0.10")
    tax_rate = _percent(_("tax rate (%)"), "12.00")
    high_tax_rate = _percent(_("higher tax rate (%)"), "32.00")
    tax_threshold = _amount(_("higher rate from (yearly income)"), "120000.00")
    tax_reduction = _amount(_("monthly tax reduction"), "300.00")
    employment_costs = _amount(_("monthly costs of earning income"), "250.00")
    mandate_costs = _percent(_("mandate costs of earning income (%)"), "20.00")
    minimum_wage = _amount(_("minimum wage"), "4806.00")

    class Meta:
        verbose_name = _("payroll rates")
        verbose_name_plural = _("payroll rates")
        ordering = ["-year"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "year"], name="payroll_rates_one_per_year")
        ]

    def __str__(self) -> str:
        return f"Payroll rates {self.year}"

    def rates(self) -> Rates:
        return Rates(**{name: getattr(self, name) for name in Rates.__dataclass_fields__})
