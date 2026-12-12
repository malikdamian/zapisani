"""Pay from gross (PAY-1): ZUS, health insurance, tax advance and net, by contract type.

No database here: amounts and rates in, amounts and their steps out. The rules are Polish
payroll for 2026 and 2027 with the rates of ``PayrollRates``, which the salon's accountant confirms.

Not covered, so the accountant corrects these by hand (DECISIONS.md "Pay"): the health
insurance cap at the 2021 tax advance, the yearly ZUS base limit (30 times the average pay),
PIT-0 for employees under 26, the tax reduction on a mandate (PIT-2), the flat tax on mandates
up to 200 zł, PPK, and the Labour Fund exemptions for people over 55 or 60.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

CENT = Decimal("0.01")
ZERO = Decimal(0)

Contract = Literal["employment", "mandate", "b2b"]


@dataclass(frozen=True)
class Rates:
    """Percents (9.76 is 9.76%) and monthly amounts in zł; ``tax_threshold`` is yearly."""

    pension_employee: Decimal
    pension_employer: Decimal
    disability_employee: Decimal
    disability_employer: Decimal
    sickness_employee: Decimal
    accident_employer: Decimal
    health: Decimal
    labour_fund: Decimal
    fgsp: Decimal
    tax_rate: Decimal
    high_tax_rate: Decimal
    tax_threshold: Decimal
    tax_reduction: Decimal
    employment_costs: Decimal
    mandate_costs: Decimal
    minimum_wage: Decimal


@dataclass(frozen=True)
class Terms:
    contract_type: Contract
    student_under_26: bool = False
    sickness_insurance: bool = False


@dataclass(frozen=True)
class Step:
    """One line of the calculation: ``amount`` is ``rate``% of ``base`` when both are set."""

    key: str
    amount: Decimal
    base: Decimal | None = None
    rate: Decimal | None = None


@dataclass
class Payslip:
    gross: Decimal
    pension_employee: Decimal = ZERO
    disability_employee: Decimal = ZERO
    sickness_employee: Decimal = ZERO
    social_employee: Decimal = ZERO
    health: Decimal = ZERO
    costs: Decimal = ZERO
    tax_base: Decimal = ZERO
    tax: Decimal = ZERO
    net: Decimal = ZERO
    pension_employer: Decimal = ZERO
    disability_employer: Decimal = ZERO
    accident_employer: Decimal = ZERO
    labour_fund: Decimal = ZERO
    fgsp: Decimal = ZERO
    employer_total: Decimal = ZERO
    # What the month costs the salon: gross plus the employer's contributions.
    cost: Decimal = ZERO
    steps: list[Step] = field(default_factory=list)

    def add(
        self, key: str, amount: Decimal, base: Decimal | None = None, rate: Decimal | None = None
    ) -> Decimal:
        self.steps.append(Step(key, amount, base, rate))
        return amount

    def part(self, key: str, base: Decimal, rate: Decimal) -> Decimal:
        """``rate``% of ``base`` to the grosz, as ZUS counts each contribution."""
        return self.add(key, (base * rate / 100).quantize(CENT, ROUND_HALF_UP), base, rate)


def _zloty(amount: Decimal) -> Decimal:
    """The tax base and the tax advance are whole złoty (Ordynacja podatkowa, art. 63)."""
    return amount.quantize(Decimal(1), ROUND_HALF_UP)


def calculate(gross: Decimal, terms: Terms, rates: Rates, taxed_before: Decimal = ZERO) -> Payslip:
    """The month's pay from its gross (fixed salary plus commission).

    ``taxed_before`` is this year's tax base of earlier months; above ``tax_threshold`` the
    higher rate applies.
    """
    slip = Payslip(gross=gross)
    if terms.contract_type == "b2b" or (
        terms.contract_type == "mandate" and terms.student_under_26
    ):
        # B2B: the person pays ZUS and tax from the invoice. A student under 26 on a mandate
        # pays none of them.
        slip.net = slip.cost = gross
        return slip

    employment = terms.contract_type == "employment"
    slip.pension_employee = slip.part("pension_employee", gross, rates.pension_employee)
    slip.disability_employee = slip.part("disability_employee", gross, rates.disability_employee)
    if employment or terms.sickness_insurance:
        slip.sickness_employee = slip.part("sickness_employee", gross, rates.sickness_employee)
    slip.social_employee = slip.add(
        "social_employee",
        slip.pension_employee + slip.disability_employee + slip.sickness_employee,
    )
    after_social = gross - slip.social_employee
    slip.health = slip.part("health", after_social, rates.health)
    if employment:
        slip.costs = slip.add("costs", rates.employment_costs)
    else:
        slip.costs = slip.part("costs", after_social, rates.mandate_costs)
    slip.tax_base = slip.add("tax_base", _zloty(max(after_social - slip.costs, ZERO)))

    room = max(rates.tax_threshold - taxed_before, ZERO)
    low = min(slip.tax_base, room)
    tax = slip.part("tax", low, rates.tax_rate)
    if slip.tax_base > low:
        tax += slip.part("high_tax", slip.tax_base - low, rates.high_tax_rate)
    if employment:
        tax -= slip.add("tax_reduction", rates.tax_reduction)
    slip.tax = slip.add("tax_advance", _zloty(max(tax, ZERO)))
    slip.net = slip.add("net", gross - slip.social_employee - slip.health - slip.tax)

    slip.pension_employer = slip.part("pension_employer", gross, rates.pension_employer)
    slip.disability_employer = slip.part("disability_employer", gross, rates.disability_employer)
    slip.accident_employer = slip.part("accident_employer", gross, rates.accident_employer)
    # The Labour Fund is due only from a base of at least the minimum wage.
    if gross >= rates.minimum_wage:
        slip.labour_fund = slip.part("labour_fund", gross, rates.labour_fund)
    slip.fgsp = slip.part("fgsp", gross, rates.fgsp)
    slip.employer_total = slip.add(
        "employer_total",
        slip.pension_employer
        + slip.disability_employer
        + slip.accident_employer
        + slip.labour_fund
        + slip.fgsp,
    )
    slip.cost = slip.add("cost", gross + slip.employer_total)
    return slip
