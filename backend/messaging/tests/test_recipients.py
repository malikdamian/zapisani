import pytest

from clients.models import Client, ConsentChannel, ConsentPurpose
from messaging.recipients import Recipient, Skip, recipient_for

from .conftest import consent


@pytest.fixture
def natalia(tenant_a):
    return Client.objects.create(
        tenant=tenant_a,
        first_name="Natalia",
        last_name="Sowa",
        phone="+48601234567",
        email="natalia@example.com",
    )


def test_a_client_with_consent_gets_sms_and_email(natalia):
    consent(natalia, ConsentChannel.SMS)
    consent(natalia, ConsentChannel.EMAIL)

    assert recipient_for(natalia, "sms") == Recipient("+48601234567")
    assert recipient_for(natalia, "email") == Recipient("natalia@example.com")


def test_no_consent_is_a_skip(natalia):
    consent(natalia, ConsentChannel.EMAIL)
    consent(natalia, ConsentChannel.SMS, purpose=ConsentPurpose.MARKETING)

    assert recipient_for(natalia, "sms") == Skip("Brak zgody na powiadomienia SMS.")


def test_the_newest_answer_counts(natalia):
    consent(natalia, ConsentChannel.SMS)
    consent(natalia, ConsentChannel.SMS, granted=False)

    assert isinstance(recipient_for(natalia, "sms"), Skip)


@pytest.mark.parametrize("phone", ["", "+48123123123"])
def test_no_phone_or_the_import_placeholder_is_a_skip(natalia, phone):
    natalia.phone = phone
    natalia.save()
    consent(natalia, ConsentChannel.SMS)

    assert recipient_for(natalia, "sms") == Skip("Brak numeru telefonu.")


def test_no_email_is_a_skip(natalia):
    natalia.email = ""
    natalia.save()
    consent(natalia, ConsentChannel.EMAIL)

    assert recipient_for(natalia, "email") == Skip("Brak adresu e-mail.")


def test_a_confirmed_manual_message_ignores_consent_but_needs_a_phone(natalia):
    assert recipient_for(natalia, "sms", ignore_consent=True) == Recipient("+48601234567")

    natalia.phone = ""
    natalia.save()
    assert recipient_for(natalia, "sms", ignore_consent=True) == Skip("Brak numeru telefonu.")
