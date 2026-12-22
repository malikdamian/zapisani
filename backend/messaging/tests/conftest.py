import pytest

from bookings.tests.conftest import MONDAY, WARSAW, Salon, at, salon  # noqa: F401
from clients.models import ClientConsent, ConsentPurpose, ConsentSource
from messaging import providers
from messaging.templates import messaging_settings
from sales.tests.conftest import add_item, visit  # noqa: F401


@pytest.fixture(autouse=True)
def _empty_sms_outbox():
    providers.outbox.clear()
    yield
    providers.outbox.clear()


@pytest.fixture(autouse=True)
def _salon_data(request):
    """The salon data of the default templates, without which their messages do not go."""
    if "salon" in request.fixturenames:
        settings = messaging_settings(request.getfixturevalue("salon").tenant)
        settings.salon_phone = "512 000 111"
        settings.salon_address = "ul. Testowa 1"
        settings.review_link = "g.page/r/demo/review"
        settings.save()


def consent(client, channel, granted=True, purpose=ConsentPurpose.NOTIFICATIONS):
    return ClientConsent.objects.create(
        tenant=client.tenant,
        client=client,
        channel=channel,
        purpose=purpose,
        granted=granted,
        source=ConsentSource.RECEPTION,
    )
