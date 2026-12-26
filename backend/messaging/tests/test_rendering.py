import datetime as dt

from bookings.models import BookingStatus
from bookings.tests.conftest import at
from messaging.rendering import (
    date_text,
    email_body,
    joined,
    longest_values,
    render,
    time_text,
    unknown_variables,
    visit_values,
)
from messaging.templates import messaging_settings
from online.links import visit_link
from sales.tests.conftest import add_item, visit


def test_dates_and_times_look_like_the_salons_messages():
    assert date_text(dt.date(2026, 12, 22)) == "wt 22.12"
    assert date_text(dt.date(2027, 3, 21)) == "nd 21.03"
    assert time_text(dt.time(8, 5)) == "8:05"
    assert time_text(dt.time(14, 30)) == "14:30"


def test_names_are_joined_once_each():
    assert joined([]) == ""
    assert joined(["Ania"]) == "Ania"
    assert joined(["Ania", "Ola", "Ania"]) == "Ania i Ola"
    assert joined(["a", "b", "c"]) == "a, b i c"


def test_a_visit_fills_every_variable(salon):
    settings = messaging_settings(salon.tenant)
    settings.salon_phone = "512 000 111"
    settings.salon_address = "ul. Lipowa 4"
    settings.review_link = "g.page/r/demo/review"
    settings.save()
    # 9:30 UTC is 10:30 in Warsaw in March.
    booking = visit(salon, start=dt.datetime(2027, 3, 15, 9, 30, tzinfo=dt.UTC))
    add_item(salon, booking, salon.pedicure, salon.ola, at(11, 30), "150")

    values = visit_values(booking, settings)

    assert values == {
        "imie": "Zofia",
        "data": "pon 15.03",
        "godzina": "10:30",
        "usluga": "Manicure hybrydowy i Pedicure",
        "pracownica": "Ania i Ola",
        "salon": "Salon A",
        "telefon_salonu": "512 000 111",
        "adres_salonu": "ul. Lipowa 4",
        "link_opinii": "g.page/r/demo/review",
        "link_wizyty": visit_link(booking),
    }


def test_a_cancelled_visit_still_names_its_services(salon):
    booking = visit(salon, status=BookingStatus.CANCELLED_SALON)

    values = visit_values(booking, messaging_settings(salon.tenant))

    assert (values["usluga"], values["data"]) == ("Manicure hybrydowy", "pon 15.03")


def test_render_keeps_unknown_names_and_reports_them():
    assert render("{imie}, {nope} {imie}", {"imie": "Ola"}) == "Ola, {nope} Ola"
    assert unknown_variables("{imie} {nope}", "{data} {x} {nope}") == ["nope", "x"]
    assert unknown_variables("{imie} {data} {link_opinii}") == []


def test_the_longest_case_uses_the_salons_longest_names(salon):
    salon.iwona.first_name = "Maksymilianna"
    salon.iwona.save()

    values = longest_values(salon.tenant, messaging_settings(salon.tenant))

    assert values["imie"] == "Maksymilianna"
    assert values["usluga"] == "Manicure hybrydowy i Konsultacja"
    assert values["pracownica"] == "Ania"


def test_the_longest_case_of_a_new_salon_uses_long_sample_names(tenant_a):
    values = longest_values(tenant_a, messaging_settings(tenant_a))

    assert values["imie"] == "Aleksandra"
    assert values["usluga"] == "przedłużanie paznokci żelem i pedicure hybrydowy"


def test_an_email_gets_the_salons_footer():
    values = {"imie": "Ola", "salon": "Salon A", "telefon_salonu": "512 000 111"}

    assert email_body("Cześć {imie}!", values) == "Cześć Ola!\n\n—\nSalon A · 512 000 111"
