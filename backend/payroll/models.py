"""Contracts and the year's payroll rates (PAY-1, DECISIONS.md "Pay")."""

from decimal import Decimal
from typing import Any

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from core.models import TenantScopedModel, User
from finance.models import StaffCost
from staff.models import StaffMember

from .calculation import ZERO, Rates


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


class PayrollStatus(models.TextChoices):
    DRAFT = "draft", pgettext_lazy("payroll", "Draft")
    APPROVED = "approved", pgettext_lazy("payroll", "Approved")


class PayrollMonth(TenantScopedModel):
    """Everyone's pay for a month (PAY-2): a draft that follows the month's sales, then
    approved, which writes the staff costs in Finance and locks the month's sales."""

    month = models.DateField(_("month"))
    status = models.CharField(
        _("status"), max_length=10, choices=PayrollStatus.choices, default=PayrollStatus.DRAFT
    )
    approved_at = models.DateTimeField(_("approved at"), null=True, blank=True)
    approved_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("approved by"),
    )

    class Meta:
        verbose_name = _("payroll month")
        verbose_name_plural = _("payroll months")
        ordering = ["-month"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "month"], name="payroll_month_one_per_month"),
            models.CheckConstraint(condition=Q(month__day=1), name="payroll_month_start"),
        ]

    def __str__(self) -> str:
        return f"Payroll {self.month:%Y-%m}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.month = self.month.replace(day=1)
        super().save(*args, **kwargs)


class PayrollEntry(TenantScopedModel):
    """One person's pay in a payroll month. The calculated amounts follow the month while it is
    a draft; a correction replaces one of them and needs a note (DECISIONS.md "Pay")."""

    CORRECTIONS = ("zus_correction", "tax_correction", "net_correction")
    history_hidden_fields = ("payroll", "staff_member", "steps", "tax_base", "staff_cost")

    payroll = models.ForeignKey(
        PayrollMonth, on_delete=models.PROTECT, related_name="entries", verbose_name=_("month")
    )
    staff_member = models.ForeignKey(
        StaffMember, on_delete=models.PROTECT, related_name="+", verbose_name=_("person")
    )
    agreement = models.ForeignKey(
        PayAgreement,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("contract"),
    )
    services_count = models.PositiveIntegerField(_("services"), default=0)
    services_value = models.DecimalField(
        _("value of services"), max_digits=10, decimal_places=2, default=ZERO
    )
    base_salary = models.DecimalField(
        _("gross salary"), max_digits=10, decimal_places=2, default=ZERO
    )
    commission = models.DecimalField(_("commission"), max_digits=10, decimal_places=2, default=ZERO)
    gross = models.DecimalField(_("gross"), max_digits=10, decimal_places=2, default=ZERO)
    # This year's later months pay the higher tax rate above the threshold.
    tax_base = models.DecimalField(_("tax base"), max_digits=10, decimal_places=2, default=ZERO)
    # The employee's ZUS and health insurance plus the employer's contributions.
    zus = models.DecimalField("ZUS", max_digits=10, decimal_places=2, default=ZERO)
    tax = models.DecimalField(_("tax advance"), max_digits=10, decimal_places=2, default=ZERO)
    net = models.DecimalField(_("net pay"), max_digits=10, decimal_places=2, default=ZERO)
    steps = models.JSONField(_("calculation"), default=list, blank=True)
    zus_correction = models.DecimalField(
        _("ZUS (corrected)"), max_digits=10, decimal_places=2, null=True, blank=True
    )
    tax_correction = models.DecimalField(
        _("tax advance (corrected)"), max_digits=10, decimal_places=2, null=True, blank=True
    )
    net_correction = models.DecimalField(
        _("net pay (corrected)"), max_digits=10, decimal_places=2, null=True, blank=True
    )
    # Paid beside the contract, e.g. a bonus; it goes to "other" in the staff costs.
    other = models.DecimalField(
        pgettext_lazy("staff cost", "other"), max_digits=10, decimal_places=2, default=ZERO
    )
    correction_note = models.TextField(_("correction note"), blank=True, default="")
    staff_cost = models.OneToOneField(
        StaffCost,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payroll_entry",
        verbose_name=_("staff cost"),
    )

    class Meta:
        verbose_name = _("pay")
        verbose_name_plural = _("pay")
        ordering = ["payroll", "staff_member"]
        constraints = [
            models.UniqueConstraint(
                fields=["payroll", "staff_member"], name="payroll_entry_one_per_person"
            ),
            models.CheckConstraint(
                condition=(Q(zus_correction__isnull=True) | Q(zus_correction__gte=0))
                & (Q(tax_correction__isnull=True) | Q(tax_correction__gte=0))
                & (Q(net_correction__isnull=True) | Q(net_correction__gte=0))
                & Q(other__gte=0),
                name="payroll_entry_corrections_not_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.staff_member} {self.payroll.month:%Y-%m}"

    @property
    def final_zus(self) -> Decimal:
        return self.zus if self.zus_correction is None else self.zus_correction

    @property
    def final_tax(self) -> Decimal:
        return self.tax if self.tax_correction is None else self.tax_correction

    @property
    def final_net(self) -> Decimal:
        return self.net if self.net_correction is None else self.net_correction

    @property
    def cost(self) -> Decimal:
        """What the month costs the salon: as Finance counts it, the sum of what is paid out."""
        return self.final_net + self.final_zus + self.final_tax + self.other

    @property
    def is_corrected(self) -> bool:
        return any(getattr(self, name) is not None for name in self.CORRECTIONS) or self.other > 0
