"""Worked examples of ``calculate`` (PAY-1). 4806 zł is the 2026 minimum wage and 4950 zł the
2027 one; 8000 zł and 4950 zł were checked against online payroll calculators."""

from dataclasses import replace
from decimal import Decimal

import pytest

from payroll.calculation import Rates, Terms, calculate

RATES_2026 = Rates(
    pension_employee=Decimal("9.76"),
    pension_employer=Decimal("9.76"),
    disability_employee=Decimal("1.50"),
    disability_employer=Decimal("6.50"),
    sickness_employee=Decimal("2.45"),
    accident_employer=Decimal("1.67"),
    health=Decimal("9.00"),
    labour_fund=Decimal("2.45"),
    fgsp=Decimal("0.10"),
    tax_rate=Decimal("12.00"),
    high_tax_rate=Decimal("32.00"),
    tax_threshold=Decimal("120000.00"),
    tax_reduction=Decimal("300.00"),
    employment_costs=Decimal("250.00"),
    mandate_costs=Decimal("20.00"),
    minimum_wage=Decimal("4806.00"),
)
EMPLOYMENT = Terms("employment")


def amounts(slip, *names):
    return tuple(str(getattr(slip, name)) for name in names)


EMPLOYEE = ("social_employee", "health", "costs", "tax_base", "tax", "net")
EMPLOYER = (
    "pension_employer",
    "disability_employer",
    "accident_employer",
    "labour_fund",
    "fgsp",
    "employer_total",
    "cost",
)


def test_the_2026_minimum_wage_on_an_employment_contract():
    slip = calculate(Decimal("4806.00"), EMPLOYMENT, RATES_2026)

    assert amounts(slip, "pension_employee", "disability_employee", "sickness_employee") == (
        "469.07",
        "72.09",
        "117.75",
    )
    assert amounts(slip, *EMPLOYEE) == ("658.91", "373.24", "250.00", "3897", "168", "3605.85")
    assert amounts(slip, *EMPLOYER) == (
        "469.07",
        "312.39",
        "80.26",
        "117.75",
        "4.81",
        "984.28",
        "5790.28",
    )


def test_8000_gross_on_an_employment_contract():
    slip = calculate(Decimal("8000.00"), EMPLOYMENT, RATES_2026)

    assert amounts(slip, *EMPLOYEE) == ("1096.80", "621.29", "250.00", "6653", "498", "5783.91")
    assert amounts(slip, "employer_total", "cost") == ("1638.40", "9638.40")


def test_the_2027_minimum_wage():
    rates = replace(RATES_2026, minimum_wage=Decimal("4950.00"))

    slip = calculate(Decimal("4950.00"), EMPLOYMENT, rates)

    assert amounts(slip, *EMPLOYEE) == ("678.65", "384.42", "250.00", "4021", "183", "3703.93")


def test_the_steps_say_how_each_amount_was_counted():
    slip = calculate(Decimal("4806.00"), EMPLOYMENT, RATES_2026)
    steps = {step.key: step for step in slip.steps}

    assert [step.key for step in slip.steps] == [
        "pension_employee",
        "disability_employee",
        "sickness_employee",
        "social_employee",
        "health",
        "costs",
        "tax_base",
        "tax",
        "tax_reduction",
        "tax_advance",
        "net",
        "pension_employer",
        "disability_employer",
        "accident_employer",
        "labour_fund",
        "fgsp",
        "employer_total",
        "cost",
    ]
    health = steps["health"]
    assert (health.base, health.rate, health.amount) == (
        Decimal("4147.09"),
        Decimal("9.00"),
        Decimal("373.24"),
    )
    assert (steps["tax"].base, steps["tax"].amount) == (Decimal("3897"), Decimal("467.64"))


@pytest.mark.parametrize(
    ("sickness", "expected"),
    [
        (True, ("411.30", "232.98", "517.74", "2071", "249", "2106.72")),
        (False, ("337.80", "239.60", "532.44", "2130", "256", "2166.60")),
    ],
)
def test_a_mandate_has_percentage_costs_and_no_tax_reduction(sickness, expected):
    terms = Terms("mandate", sickness_insurance=sickness)

    slip = calculate(Decimal("3000.00"), terms, RATES_2026)

    assert amounts(slip, *EMPLOYEE) == expected


def test_below_the_minimum_wage_there_is_no_labour_fund():
    slip = calculate(Decimal("3000.00"), Terms("mandate"), RATES_2026)

    assert amounts(slip, *EMPLOYER) == (
        "292.80",
        "195.00",
        "50.10",
        "0",
        "3.00",
        "540.90",
        "3540.90",
    )
    assert "labour_fund" not in [step.key for step in slip.steps]


@pytest.mark.parametrize(
    "terms", [Terms("mandate", student_under_26=True), Terms("b2b")], ids=["student", "b2b"]
)
def test_a_student_on_a_mandate_and_b2b_get_the_gross(terms):
    slip = calculate(Decimal("3000.00"), terms, RATES_2026)

    assert amounts(slip, "social_employee", "health", "tax", "net", "cost") == (
        "0",
        "0",
        "0",
        "3000.00",
        "3000.00",
    )
    assert slip.steps == []


def test_the_higher_rate_applies_above_the_threshold():
    slip = calculate(Decimal("8000.00"), EMPLOYMENT, RATES_2026, taxed_before=Decimal(118000))
    steps = {step.key: step for step in slip.steps}

    assert (steps["tax"].base, steps["tax"].amount) == (Decimal(2000), Decimal("240.00"))
    assert (steps["high_tax"].base, steps["high_tax"].amount) == (
        Decimal(4653),
        Decimal("1488.96"),
    )
    assert amounts(slip, "tax", "net") == ("1429", "4852.91")


def test_small_pay_never_gets_a_negative_tax():
    slip = calculate(Decimal("200.00"), EMPLOYMENT, RATES_2026)

    assert amounts(slip, "tax_base", "tax", "net") == ("0", "0", "157.05")
