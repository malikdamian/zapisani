import pytest

from bookings.tests.conftest import MONDAY, WARSAW, Salon, at, salon  # noqa: F401
from clients.models import ClientConsent, ConsentPurpose, ConsentSource
from messaging import providers
from sales.tests.conftest import add_item, visit  # noqa: F401


@pytest.fixture(autouse=True)
def _empty_sms_outbox():
    providers.outbox.clear()
    yield
    providers.outbox.clear()


def consent(client, channel, granted=True, purpose=ConsentPurpose.NOTIFICATIONS):
    return ClientConsent.objects.create(
        tenant=client.tenant,
        client=client,
        channel=channel,
        purpose=purpose,
        granted=granted,
        source=ConsentSource.RECEPTION,
    )
