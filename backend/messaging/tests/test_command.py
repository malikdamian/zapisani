import io

import pytest
from django.core.management import CommandError, call_command

from clients.models import ConsentChannel
from messaging.templates import messaging_settings
from sales.tests.conftest import visit

from .conftest import consent


def run(*args):
    out = io.StringIO()
    call_command("messaging_preview", *map(str, args), stdout=out)
    return out.getvalue()


def test_prints_the_reminder_of_a_visit_as_the_console_provider_sends_it(salon):
    salon.zofia.phone = "+48601234567"
    salon.zofia.save()
    consent(salon.zofia, ConsentChannel.SMS)
    booking = visit(salon)
    settings = messaging_settings(salon.tenant)
    settings.salon_phone = "512 000 111"
    settings.save()

    output = run(booking.pk)

    assert output == (
        "--- SMS to +48601234567 from (test sender): 117 characters, 1 part(s)\n"
        "Dzien dobry Zofia! Przypominamy o wizycie pon 15.03 o 10:00: Manicure hybrydowy. "
        "Zmiana terminu: 512 000 111. Salon A\n"
        "---\n"
        "Cost: 1 x 0.16 PLN\n"
    )


def test_says_when_the_message_would_be_skipped(salon):
    output = run(visit(salon).pk, "--kind", "confirmation", "--channel", "email")

    assert output.startswith("Would be skipped: Brak zgody na powiadomienia e-mail.\n")
    assert "Subject: Potwierdzenie wizyty pon 15.03 o 10:00" in output
    assert "Zespół Salon A\n\n—\nSalon A · ul. Testowa 1 · 512 000 111\n---" in output


def test_an_unknown_visit_is_an_error(db):
    with pytest.raises(CommandError):
        run(999999)
