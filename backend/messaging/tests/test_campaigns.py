"""SMS campaigns: who gets one, why others do not, and the price (CMP-1)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from bookings.models import BookingStatus
from bookings.tests.conftest import at
from clients.merge import merge_clients
from clients.models import Client, ClientTag, ConsentPurpose
from clients.text import PLACEHOLDER_PHONE
from core.models import Perm, Role
from messaging.campaigns import Audience, LeftOut, campaign_text, plan_campaign
from messaging.models import (
    AudienceMode,
    Campaign,
    CampaignStatus,
    Message,
    MessageKind,
    MessageStatus,
)
from messaging.recipients import Skip, recipient_for
from messaging.templates import messaging_settings
from sales.tests.conftest import visit
from services.models import ServiceCategory

from .conftest import consent

pytestmark = pytest.mark.django_db

LIST = reverse("campaign-list")
PREVIEW = reverse("campaign-preview")
NOW = at(12)


def detail(campaign, action="detail"):
    pk = campaign if isinstance(campaign, int) else campaign.pk
    return reverse(f"campaign-{action}", kwargs={"pk": pk})


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def add_client(tenant_a):
    numbers = iter(range(100, 999))

    def add(name="Anna", *, phone=None, agreed=True, **fields):
        number = f"+48600000{next(numbers)}" if phone is None else phone
        client = Client.objects.create(tenant=tenant_a, first_name=name, phone=number, **fields)
        if agreed:
            consent(client, "sms", purpose=ConsentPurpose.MARKETING)
        return client

    return add


def filters(**values):
    return Audience(AudienceMode.FILTERS, {"last_visit": "any", "last_visit_days": 60, **values})


def receiving(tenant, audience, **kwargs):
    plan = plan_campaign(tenant, audience, "Cześć {imie}!", now=NOW, **kwargs)
    return {planned.client.first_name for planned in plan.receiving}


def reasons(tenant, audience, **kwargs):
    plan = plan_campaign(tenant, audience, "Cześć {imie}!", now=NOW, **kwargs)
    return {planned.client.first_name: planned.reason for planned in plan.clients}


def sent_campaign(client, moment, status=MessageStatus.SENT):
    campaign = Campaign.objects.create(
        tenant=client.tenant, name="Wcześniejsza", status=CampaignStatus.CONFIRMED
    )
    return Message.objects.create(
        tenant=client.tenant,
        client=client,
        campaign=campaign,
        kind=MessageKind.CAMPAIGN,
        channel="sms",
        recipient=client.phone,
        status=status,
        due_at=moment,
        sent_at=moment if status == MessageStatus.SENT else None,
    )


# --- Filters ---


def test_the_last_visit_is_the_later_of_both_systems(salon, add_client):
    old, recent = NOW - dt.timedelta(days=90), NOW - dt.timedelta(days=10)
    add_client("Stara", legacy_last_visit_at=old)
    came_back = add_client("Wracająca", legacy_last_visit_at=old)
    visit(salon, client=came_back, start=recent, status=BookingStatus.COMPLETED)
    planned = add_client("Umówiona", legacy_last_visit_at=old)
    visit(salon, client=planned, start=recent, status=BookingStatus.CANCELLED_CLIENT)
    add_client("Nowa")

    assert receiving(salon.tenant, filters(last_visit="before")) == {"Stara", "Umówiona"}
    assert receiving(salon.tenant, filters(last_visit="within")) == {"Wracająca"}
    assert receiving(salon.tenant, filters()) == {"Stara", "Wracająca", "Umówiona", "Nowa"}


def test_services_categories_and_people_of_completed_visits(salon, add_client):
    other = ServiceCategory.objects.create(tenant=salon.tenant, name="Laser")
    salon.pedicure.category = other
    salon.pedicure.save()
    day = NOW - dt.timedelta(days=5)
    nails, feet, booked = add_client("Hybryda"), add_client("Pedicure"), add_client("Tylko termin")
    visit(salon, client=nails, start=day, status=BookingStatus.COMPLETED)
    visit(
        salon,
        client=feet,
        person=salon.ola,
        service=salon.pedicure,
        start=day,
        status=BookingStatus.COMPLETED,
    )
    visit(salon, client=booked, start=day + dt.timedelta(hours=2))
    tenant = salon.tenant

    assert receiving(tenant, filters(services=[salon.manicure.pk])) == {"Hybryda"}
    assert receiving(tenant, filters(categories=[other.pk])) == {"Pedicure"}
    both = filters(services=[salon.manicure.pk], categories=[other.pk])
    assert receiving(tenant, both) == {"Hybryda", "Pedicure"}
    assert receiving(tenant, filters(staff_members=[salon.ola.pk])) == {"Pedicure"}
    # Filters are combined with "and".
    none = filters(services=[salon.manicure.pk], staff_members=[salon.ola.pk])
    assert receiving(tenant, none) == set()


def test_tags_match_any_and_count_a_client_once(tenant_a, add_client):
    vip, regular = (ClientTag.objects.create(tenant=tenant_a, name=name) for name in ("VIP", "S"))
    both, one = add_client("Obie"), add_client("Jedna")
    add_client("Żadna")
    both.tags.set([vip, regular])
    one.tags.set([regular])

    plan = plan_campaign(tenant_a, filters(tags=[vip.pk, regular.pk]), "x", now=NOW)

    assert sorted(planned.client.first_name for planned in plan.clients) == ["Jedna", "Obie"]


def test_clients_with_an_upcoming_visit_can_be_left_aside(salon, add_client):
    booked, cancelled = add_client("Umówiona"), add_client("Odwołana")
    # "Upcoming" is counted by the database's clock.
    far = dt.datetime.now(dt.UTC) + dt.timedelta(days=30)
    visit(salon, client=booked, start=far)
    visit(salon, client=cancelled, start=far, status=BookingStatus.CANCELLED_CLIENT)
    add_client("Wolna")

    assert receiving(salon.tenant, filters(no_upcoming_visit=True)) == {"Odwołana", "Wolna"}


def test_archived_and_merged_clients_never_match(tenant_a, add_client):
    kept, merged = add_client("Zostaje"), add_client("Scalona")
    archived = add_client("Archiwalna", is_archived=True)
    merge_clients(kept, merged, [])
    picked = Audience(AudienceMode.PICKED, picked={kept.pk, merged.pk, archived.pk})

    assert set(reasons(tenant_a, filters())) == {"Zostaje"}
    assert set(reasons(tenant_a, picked)) == {"Zostaje"}


# --- Reasons ---


def test_every_client_left_out_has_one_reason_and_the_counts_add_up(tenant_a, add_client):
    add_client("Dostaje", last_name="A")
    add_client("Bez zgody", agreed=False)
    notified = add_client("Tylko przypomnienia", agreed=False)
    consent(notified, "sms")
    withdrawn = add_client("Wycofana")
    consent(withdrawn, "sms", granted=False, purpose=ConsentPurpose.MARKETING)
    add_client("Bez telefonu", phone="")
    add_client("Zastępczy numer", phone=PLACEHOLDER_PHONE)
    sent_campaign(add_client("Niedawno"), NOW - dt.timedelta(days=3))
    unticked = add_client("Odznaczona")
    audience = Audience(AudienceMode.FILTERS, {}, excluded={unticked.pk})

    plan = plan_campaign(tenant_a, audience, "x", now=NOW)

    assert reasons(tenant_a, audience) == {
        "Dostaje": None,
        "Bez zgody": LeftOut.NO_CONSENT,
        "Tylko przypomnienia": LeftOut.NO_CONSENT,
        "Wycofana": LeftOut.NO_CONSENT,
        "Bez telefonu": LeftOut.NO_PHONE,
        "Zastępczy numer": LeftOut.NO_PHONE,
        "Niedawno": LeftOut.RECENT_CAMPAIGN,
        "Odznaczona": LeftOut.EXCLUDED,
    }
    assert plan.left_out == {
        LeftOut.NO_CONSENT: 3,
        LeftOut.NO_PHONE: 2,
        LeftOut.RECENT_CAMPAIGN: 1,
        LeftOut.EXCLUDED: 1,
    }
    assert len(plan.receiving) + sum(plan.left_out.values()) == len(plan.clients) == 8


def test_one_sms_per_phone_goes_to_someone_who_can_get_it(tenant_a, add_client):
    phone = "+48601234567"
    mother = add_client("Mama", last_name="Adamska", phone=phone)
    add_client("Córka", last_name="Adamska-Nowak", phone=phone)

    assert reasons(tenant_a, filters()) == {"Mama": None, "Córka": LeftOut.SAME_PHONE}

    without_mother = Audience(AudienceMode.FILTERS, {}, excluded={mother.pk})
    assert reasons(tenant_a, without_mother) == {"Mama": LeftOut.EXCLUDED, "Córka": None}


@pytest.mark.parametrize(
    ("days", "status", "left_out"),
    [
        (-13, MessageStatus.SENT, True),
        (-15, MessageStatus.SENT, False),
        # One planned soon counts too: she would get two within the limit.
        (5, MessageStatus.SCHEDULED, True),
        (-3, MessageStatus.FAILED, False),
        (-3, MessageStatus.CANCELLED, False),
    ],
)
def test_the_limit_of_days_between_campaigns(tenant_a, add_client, days, status, left_out):
    sent_campaign(add_client(), NOW + dt.timedelta(days=days), status)

    expected = LeftOut.RECENT_CAMPAIGN if left_out else None
    assert reasons(tenant_a, filters()) == {"Anna": expected}


def test_the_limit_counts_from_the_planned_time_and_can_be_off(tenant_a, add_client):
    sent_campaign(add_client(), NOW - dt.timedelta(days=3))

    later = NOW + dt.timedelta(days=12)
    assert receiving(tenant_a, filters(), send_at=later) == {"Anna"}

    settings = messaging_settings(tenant_a)
    settings.campaign_min_days = 0
    settings.save()
    assert receiving(tenant_a, filters()) == {"Anna"}


def test_picked_clients_need_consent_but_a_recent_campaign_only_warns(tenant_a, add_client):
    agreed, refused = add_client("Zgoda"), add_client("Bez zgody", agreed=False)
    recent = add_client("Niedawno")
    add_client("Nie wybrana")
    sent_campaign(recent, NOW - dt.timedelta(days=3))
    picked = {agreed.pk, refused.pk, recent.pk}
    # Left over from the filters: it means nothing for a list picked by hand.
    audience = Audience(AudienceMode.PICKED, {"tags": [1]}, picked=picked, excluded=picked)

    plan = plan_campaign(tenant_a, audience, "x", now=NOW)

    assert reasons(tenant_a, audience) == {
        "Zgoda": None,
        "Bez zgody": LeftOut.NO_CONSENT,
        "Niedawno": None,
    }
    warned = [p.client.first_name for p in plan.receiving if p.recent_campaign_at]
    assert warned == ["Niedawno"]


def test_nobody_can_skip_the_marketing_consent(add_client):
    client = add_client(agreed=False)
    consent(client, "sms")

    marketing = recipient_for(client, "sms", purpose=ConsentPurpose.MARKETING)
    assert marketing == Skip("Brak zgody marketingowej.")
    with pytest.raises(ValueError, match="cannot be skipped"):
        recipient_for(client, "sms", purpose=ConsentPurpose.MARKETING, ignore_consent=True)


# --- Text and price ---


def test_the_price_counts_the_real_recipients(salon, add_client):
    add_client("Ewa")
    add_client("Aleksandra")
    # 160 characters with a three-letter name, so the long one needs a second part.
    line = "\nRezygnacja: 512 000 111"
    text = "{imie}" + "a" * (160 - 3 - len(line))

    plan = plan_campaign(salon.tenant, filters(), text, now=NOW)

    assert plan.parts == 3
    assert (plan.longest.first_name, plan.longest.count.parts) == ("Aleksandra", 2)
    assert plan.sample.text.endswith(line)
    assert plan.empty_variables == []


def test_a_campaign_ends_with_the_way_to_resign():
    assert campaign_text("Promocja  \n") == "Promocja\nRezygnacja: {telefon_salonu}"


def test_without_the_salon_phone_the_preview_says_what_is_missing(owner, tenant_a, add_client):
    data = owner.post(PREVIEW, {"text": "x", "audience_mode": "filters"}, format="json").json()

    assert data["empty_variables"] == ["telefon_salonu"]
    # Nobody gets it yet, so the example has a made-up name.
    assert (data["receiving"], data["parts"], data["sample"]["first_name"]) == (0, 0, "Natalia")


# --- API ---


def test_the_preview(owner, salon, add_client):
    add_client("Zoja")
    add_client("Bez zgody", agreed=False)
    body = {"text": "Cześć {imie}!", "audience_mode": "filters", "audience": {"last_visit": "any"}}

    response = owner.post(PREVIEW, body, format="json")

    data = response.json()
    assert response.status_code == 200, data
    # The salon fixture has two more clients without consent.
    assert (data["matching"], data["receiving"]) == (4, 1)
    assert data["left_out"] == [{"reason": "no_consent", "count": 3}]
    assert (data["parts"], Decimal(data["cost"])) == (1, Decimal("0.16"))
    assert data["sample"]["text"] == "Czesc Zoja!\nRezygnacja: 512 000 111"
    assert Campaign.objects.count() == 0


def test_a_draft_is_created_changed_and_deleted(owner, salon, add_client):
    client = add_client()
    created = owner.post(LIST, {"name": "Laser"}, format="json")
    assert created.status_code == 201, created.json()
    assert created.json()["status"] == "draft"
    assert created.json()["audience"]["last_visit_days"] == 60
    url = detail(created.json()["id"])

    changed = owner.patch(
        url,
        {
            "text": "Laser -20%. {salon}",
            "audience": {"last_visit": "before", "services": [salon.manicure.pk]},
            "audience_mode": "picked",
            "picked_clients": [client.pk, client.pk],
        },
        format="json",
    )

    assert changed.status_code == 200, changed.json()
    data = owner.get(url).json()
    assert data == changed.json()
    assert data["picked_clients"] == [client.pk]
    assert data["audience"] == {
        "last_visit": "before",
        "last_visit_days": 60,
        "services": [salon.manicure.pk],
        "categories": [],
        "staff_members": [],
        "tags": [],
        "no_upcoming_visit": False,
    }
    assert owner.delete(url).status_code == 204
    assert owner.get(LIST).json() == []


def test_only_a_draft_can_be_changed(owner, tenant_a):
    campaign = Campaign.objects.create(
        tenant=tenant_a, name="Wysłana", status=CampaignStatus.CONFIRMED
    )

    for response in (
        owner.patch(detail(campaign), {"name": "x"}, format="json"),
        owner.delete(detail(campaign)),
        owner.get(detail(campaign, "recipients")),
    ):
        assert response.status_code == 400
        assert response.json() == {"detail": "Ta promocja nie jest już szkicem."}
    assert owner.get(detail(campaign)).status_code == 200


def test_the_status_cannot_be_set_by_hand(owner):
    data = owner.post(LIST, {"name": "x", "status": "confirmed"}, format="json").json()

    assert data["status"] == "draft"


@pytest.mark.parametrize("name", ["data", "usluga", "link_opinii", "rabat"])
def test_visit_variables_are_refused(owner, name):
    body = {"name": "x", "text": f"Zapraszamy {{{name}}}", "audience_mode": "filters"}

    for url in (LIST, PREVIEW):
        response = owner.post(url, body, format="json")
        assert response.status_code == 400
        assert f"{{{name}}}" in response.json()["text"][0]


def test_records_of_another_salon_are_refused(owner, tenant_b):
    client = Client.objects.create(tenant=tenant_b, first_name="Obca")
    tag = ClientTag.objects.create(tenant=tenant_b, name="Obcy")
    base = {"name": "x", "text": "x", "audience_mode": "picked"}

    for url in (LIST, PREVIEW):
        picked = owner.post(url, base | {"picked_clients": [client.pk]}, format="json")
        tagged = owner.post(url, base | {"audience": {"tags": [tag.pk]}}, format="json")
        assert (picked.status_code, list(picked.json())) == (400, ["picked_clients"])
        assert (tagged.status_code, list(tagged.json()["audience"])) == (400, ["tags"])


def test_clients_of_another_salon_never_match(tenant_a, tenant_b, add_client):
    add_client("Nasza")
    other = Client.objects.create(tenant=tenant_b, first_name="Obca", phone="+48600999999")
    consent(other, "sms", purpose=ConsentPurpose.MARKETING)
    picked = Audience(AudienceMode.PICKED, picked={other.pk})

    assert set(reasons(tenant_a, filters())) == {"Nasza"}
    assert reasons(tenant_a, picked) == {}


def test_recipients_are_paged_with_their_reason(owner, tenant_a, add_client):
    add_client("Anna", last_name="A")
    add_client("Beata", last_name="B", agreed=False)
    add_client("Celina", last_name="C")
    campaign = Campaign.objects.create(tenant=tenant_a, name="x")

    data = owner.get(detail(campaign, "recipients"), {"page_size": 2}).json()

    assert data["count"] == 3
    rows = [(row["first_name"], row["reason"]) for row in data["results"]]
    assert rows == [("Anna", None), ("Beata", "no_consent")]


def test_the_number_of_queries_does_not_grow_with_the_clients(owner, tenant_a, add_client):
    def preview():
        picked = list(Client.objects.for_tenant(tenant_a).values_list("pk", flat=True))
        body = {"text": "{imie}", "audience_mode": "picked", "picked_clients": picked}
        with CaptureQueriesContext(
            connection,
        ) as queries:
            data = owner.post(PREVIEW, body, format="json").json()
        assert data["receiving"] == len(picked)
        return len(queries)

    add_client()
    preview()  # creates the settings
    few = preview()
    for _number in range(15):
        add_client()

    assert preview() == few


@pytest.mark.parametrize("role", [Role.RECEPTION, Role.STAFF])
def test_campaigns_need_manage_messaging(api_client_for, tenant_a, role):
    client = api_client_for(tenant_a, role=role)
    campaign = Campaign.objects.create(tenant=tenant_a, name="x")
    calls = [
        client.get(LIST),
        client.post(LIST, {"name": "x"}, format="json"),
        client.post(PREVIEW, {"text": "x", "audience_mode": "filters"}, format="json"),
        client.get(detail(campaign)),
        client.patch(detail(campaign), {"name": "y"}, format="json"),
        client.delete(detail(campaign)),
        client.get(detail(campaign, "recipients")),
        client.get(detail(campaign, "history")),
    ]

    assert [response.status_code for response in calls] == [403] * len(calls)


def test_the_flag_alone_is_enough(api_client_for, tenant_a):
    client = api_client_for(
        tenant_a, role=Role.RECEPTION, permissions={Perm.MANAGE_MESSAGING: True}
    )

    assert client.get(LIST).status_code == 200


# --- Data ---


def test_a_campaign_has_one_message_per_client_and_per_phone(tenant_a, add_client):
    first, second = add_client(), add_client()
    message = sent_campaign(first, NOW)

    def again(client, recipient):
        Message.objects.create(
            tenant=tenant_a,
            campaign=message.campaign,
            client=client,
            kind=MessageKind.CAMPAIGN,
            channel="sms",
            recipient=recipient,
        )

    with pytest.raises(IntegrityError), transaction.atomic():
        again(first, "+48600111222")
    with pytest.raises(IntegrityError), transaction.atomic():
        again(second, first.phone)


def test_merging_keeps_the_choices_of_a_draft(tenant_a, add_client):
    kept, merged = add_client(), add_client()
    draft = Campaign.objects.create(tenant=tenant_a, name="x")
    draft.picked_clients.add(merged)
    draft.excluded_clients.add(merged, kept)

    merge_clients(kept, merged, [])

    assert list(draft.picked_clients.all()) == [kept]
    assert list(draft.excluded_clients.all()) == [kept]
