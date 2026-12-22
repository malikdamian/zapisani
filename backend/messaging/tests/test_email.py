"""E-mail messages: the salon as the sender, the layout and the fallback from SMS (MSG-7)."""

import pytest
from django.core import mail
from django.core.mail import EmailMessage, EmailMultiAlternatives
from django.urls import reverse

from bookings.tests.conftest import at
from clients.models import ConsentChannel
from messaging.models import MessageStatus
from messaging.outbox import run_outbox
from messaging.providers import email_sender, send_email
from messaging.templates import messaging_settings
from sales.tests.conftest import visit

from .conftest import consent
from .test_outbox import DUE, TUESDAY

pytestmark = pytest.mark.django_db

SETTINGS_URL = reverse("messaging-settings")


def html_of(email: EmailMessage) -> str:
    assert isinstance(email, EmailMultiAlternatives)
    [(html, kind)] = email.alternatives
    assert kind == "text/html"
    assert isinstance(html, str)
    return html


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def ewa(salon):
    """A client who agreed to e-mails only."""
    salon.zofia.first_name = "Ewa"
    salon.zofia.phone = "+48601234567"
    salon.zofia.email = "ewa@example.com"
    salon.zofia.save()
    consent(salon.zofia, ConsentChannel.EMAIL)
    return salon.zofia


def test_a_client_with_only_email_consent_gets_the_reminder_by_email(owner, salon, ewa):
    settings = messaging_settings(salon.tenant)
    settings.salon_address = "ul. Lipowa 4, Poznań"
    settings.email_reply_to = "kontakt@salondemo.pl"
    settings.save()
    visit(salon, start=at(10, date=TUESDAY))

    run_outbox(DUE)

    [email] = mail.outbox
    assert email.to == ["ewa@example.com"]
    assert email.from_email == "Salon A <no-reply@localhost>"
    assert email.reply_to == ["kontakt@salondemo.pl"]
    assert email.subject == "Przypomnienie o wizycie wt 16.03 o 10:00"
    # Polish letters stay in e-mails; the salon's data closes it.
    assert "Dzień dobry Ewa!" in email.body
    assert email.body.endswith("—\nSalon A · ul. Lipowa 4, Poznań · 512 000 111")
    assert "Dzień dobry Ewa!" in html_of(email)
    row = owner.get(reverse("message-list"), {"date_from": "2027-03-15"}).json()["results"][0]
    assert (row["kind"], row["channel"], row["status"]) == ("reminder", "email", "sent")
    assert row["recipient"] == "ewa@example.com"


def test_neither_channel_says_what_was_tried(owner, salon):
    salon.zofia.phone = ""
    salon.zofia.save()
    consent(salon.zofia, ConsentChannel.SMS)
    consent(salon.zofia, ConsentChannel.EMAIL)
    visit(salon, start=at(10, date=TUESDAY))

    run_outbox(DUE)

    row = owner.get(reverse("message-list"), {"date_from": "2027-03-15"}).json()["results"][0]
    assert row["status"] == MessageStatus.SKIPPED
    assert row["error"] == "SMS: Brak numeru telefonu. E-mail: Brak adresu e-mail."
    assert mail.outbox == []


def test_the_sender_name_comes_from_the_settings(salon):
    settings = messaging_settings(salon.tenant)
    assert email_sender(settings) == "Salon A <no-reply@localhost>"

    settings.email_sender_name = "Studio Urody, Poznań"
    assert email_sender(settings) == '"Studio Urody, Poznań" <no-reply@localhost>'


def test_the_layout_escapes_the_text_and_links_addresses(salon):
    settings = messaging_settings(salon.tenant)

    send_email(
        "ewa@example.com",
        "Dziękujemy",
        "Dziękujemy! <b>Opinia</b>: https://g.page/r/demo/review\nDo zobaczenia",
        settings,
    )

    [email] = mail.outbox
    html = html_of(email)
    assert "&lt;b&gt;Opinia&lt;/b&gt;" in html
    assert '<a href="https://g.page/r/demo/review"' in html
    assert "review</a><br>Do zobaczenia" in html
    assert ">Salon A<" in html
    assert email.reply_to == []


def test_the_sender_and_reply_to_are_set_in_the_settings(owner):
    response = owner.patch(
        SETTINGS_URL,
        {"email_sender_name": "Salon Demo", "email_reply_to": "kontakt@salondemo.pl"},
        format="json",
    )

    data = response.json()
    assert response.status_code == 200, data
    assert data["email_sender"] == "Salon Demo <no-reply@localhost>"
    assert data["email_reply_to"] == "kontakt@salondemo.pl"


def test_a_wrong_reply_to_address(owner):
    response = owner.patch(SETTINGS_URL, {"email_reply_to": "kontakt@"}, format="json")

    assert response.status_code == 400
    assert response.json()["email_reply_to"] == ["Podaj poprawny adres e-mail."]
