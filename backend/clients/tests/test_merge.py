import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from clients.merge import _hooks, on_merge, similar_phones
from clients.models import Client, ClientConsent, ClientNotDuplicate, ClientTag
from core.models import Perm, Role
from finance.recurring import add_months, tenant_today
from sales.models import Package, Voucher

pytestmark = pytest.mark.django_db

DUPLICATES = "client-duplicates"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def make(tenant, first_name, last_name="", **fields) -> Client:
    return Client.objects.create(
        tenant=tenant, first_name=first_name, last_name=last_name, **fields
    )


def merge(client, kept, other, take=()):
    return client.post(
        reverse("client-merge", kwargs={"pk": kept.pk}),
        {"other": other.pk, "take": list(take)},
        format="json",
    )


def pairs(response) -> list[tuple[str, str, str]]:
    return [
        (item["reason"], item["first"]["first_name"], item["second"]["first_name"])
        for item in response.json()
    ]


# --- Suggestions -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("first", "second", "similar"),
    [
        ("+48601234567", "+48601234576", True),
        ("+48601234567", "", True),
        ("+48601234567", "+48601999999", False),
        ("+48601234567", "+4860123456", False),
    ],
)
def test_similar_phones_differ_in_two_digits_at_most(first, second, similar):
    assert similar_phones(first, second) is similar


def test_suggestions_are_the_same_phone_or_the_same_name_with_a_similar_phone(
    owner, tenant_a, tenant_b
):
    make(tenant_a, "Zofia", "Lis", phone="+48601234567")
    make(tenant_a, "Paulina", "Kos", phone="+48601234567")
    make(tenant_a, "Marta", "Kowalczyk", phone="+48512880431")
    make(tenant_a, "Marta", "Kowalczyk", phone="+48512880413")
    make(tenant_a, "Anna", "Nowak", phone="+48692101202")
    make(tenant_a, "Anna", "Nowak", phone="+48500000000")
    make(tenant_a, "Ewa", "Duda", phone="+48601234567", is_archived=True)
    make(tenant_b, "Obca", phone="+48601234567")

    response = owner.get(reverse(DUPLICATES))

    assert response.status_code == 200
    assert pairs(response) == [
        ("same_name", "Marta", "Marta"),
        ("same_phone", "Zofia", "Paulina"),
    ]
    assert response.json()[1]["first"]["same_phone"][0]["first_name"] == "Paulina"


def test_a_pair_marked_as_different_people_is_not_suggested_again(owner, tenant_a):
    mother = make(tenant_a, "Zofia", "Lis", phone="+48601234567")
    daughter = make(tenant_a, "Ola", "Lis", phone="+48601234567")

    response = owner.post(
        reverse("client-dismiss-duplicate"),
        {"first": daughter.pk, "second": mother.pk},
        format="json",
    )

    assert response.status_code == 204
    assert owner.get(reverse(DUPLICATES)).json() == []
    assert ClientNotDuplicate.objects.get().first == mother


def test_clients_of_another_business_cannot_be_dismissed(owner, tenant_a, tenant_b):
    own = make(tenant_a, "Zofia")
    other = make(tenant_b, "Obca")

    response = owner.post(
        reverse("client-dismiss-duplicate"), {"first": own.pk, "second": other.pk}, format="json"
    )

    assert response.json().keys() == {"second"}


# --- Merge -------------------------------------------------------------------------------------


def test_the_merge_takes_the_chosen_values_and_archives_the_other(owner, tenant_a):
    zofia = make(tenant_a, "Zofia", "Lis", phone="+48601234567", alert="Uczulenie na lateks")
    copy = make(
        tenant_a,
        "Zosia",
        "Lis",
        phone="+48601234567",
        email="zofia@example.com",
        birth_day=14,
        birth_month=3,
        external_id="10482",
    )

    response = merge(owner, zofia, copy, take=["email", "birthday", "external_id"])

    assert response.status_code == 200, response.json()
    zofia.refresh_from_db()
    copy.refresh_from_db()
    assert (zofia.first_name, zofia.email, zofia.birth_day, zofia.birth_month) == (
        "Zofia",
        "zofia@example.com",
        14,
        3,
    )
    assert zofia.alert == "Uczulenie na lateks"
    assert zofia.external_id == "10482"
    assert (copy.is_archived, copy.merged_into, copy.external_id) == (True, zofia, "")
    assert response.json()["same_phone"] == []


def test_tags_and_consents_are_combined_and_the_newest_consent_wins(owner, tenant_a):
    zofia = make(tenant_a, "Zofia", phone="+48601234567")
    copy = make(tenant_a, "Zofia", phone="+48601234567")
    vip, laser = (ClientTag.objects.create(tenant=tenant_a, name=name) for name in ("VIP", "Laser"))
    zofia.tags.add(vip)
    copy.tags.add(vip, laser)
    now = timezone.now()

    def consent(client, granted, days_ago):
        ClientConsent.objects.create(
            tenant=tenant_a,
            client=client,
            channel="sms",
            purpose="marketing",
            granted=granted,
            source="reception",
            recorded_at=now - dt.timedelta(days=days_ago),
        )

    consent(zofia, True, days_ago=10)
    consent(copy, False, days_ago=1)

    body = merge(owner, zofia, copy).json()

    assert sorted(body["tags"]) == sorted([vip.pk, laser.pk])
    sms_marketing = next(
        c for c in body["consents"] if (c["channel"], c["purpose"]) == ("sms", "marketing")
    )
    assert sms_marketing["granted"] is False
    assert ClientConsent.objects.filter(client=zofia).count() == 2


def test_referrals_follow_the_kept_client(owner, tenant_a):
    zofia = make(tenant_a, "Zofia", phone="+48601234567")
    copy = make(tenant_a, "Zofia", phone="+48601234567", referred_by=zofia)
    friend = make(tenant_a, "Iwona", phone="+48504300781", referred_by=copy)

    merge(owner, zofia, copy, take=["referred_by"])

    zofia.refresh_from_db()
    friend.refresh_from_db()
    assert zofia.referred_by is None
    assert friend.referred_by == zofia


def test_the_merge_is_in_the_history_of_both_clients(owner, tenant_a):
    zofia = make(tenant_a, "Zofia", "Lis", phone="+48601234567")
    copy = make(tenant_a, "Zosia", "Lis", phone="+48601234567")

    merge(owner, zofia, copy)

    kept_history = owner.get(reverse("client-history", kwargs={"pk": zofia.pk})).json()
    merged_history = owner.get(reverse("client-history", kwargs={"pk": copy.pk})).json()
    assert kept_history[0]["changes"] == [
        {"field": "merged_from", "label": "Połączono z", "old": None, "new": "Zosia Lis"}
    ]
    assert {(c["label"], c["new"]) for c in merged_history[0]["changes"]} == {
        ("Zarchiwizowana", "Tak"),
        ("Połączona z", "Zofia Lis"),
    }


def test_hooks_run_with_the_merge(owner, tenant_a):
    seen = []
    hook = on_merge(lambda kept, merged: seen.append((kept.first_name, merged.first_name)))
    try:
        merge(owner, make(tenant_a, "Zofia"), make(tenant_a, "Zosia"))
    finally:
        _hooks.remove(hook)

    assert seen == [("Zofia", "Zosia")]


def test_a_client_cannot_be_merged_with_herself_or_twice(owner, tenant_a):
    zofia = make(tenant_a, "Zofia")
    merged = make(tenant_a, "Zosia", is_archived=True)
    merged.merged_into = zofia
    merged.save()

    assert merge(owner, zofia, zofia).json().keys() == {"other"}
    assert merge(owner, zofia, merged).json().keys() == {"other"}


def test_an_unknown_field_group_is_refused(owner, tenant_a):
    response = merge(owner, make(tenant_a, "Zofia"), make(tenant_a, "Zosia"), take=["tenant"])

    assert response.json().keys() == {"take"}


def test_clients_of_another_business_cannot_be_merged(owner, tenant_a, tenant_b):
    response = merge(owner, make(tenant_a, "Zofia"), make(tenant_b, "Obca"))

    assert response.json().keys() == {"other"}


def test_merging_needs_manage_clients(api_client_for, tenant_a):
    viewer = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.VIEW_ALL_BOOKINGS])
    zofia, copy = make(tenant_a, "Zofia"), make(tenant_a, "Zosia")

    assert viewer.get(reverse(DUPLICATES)).status_code == 200
    assert merge(viewer, zofia, copy).status_code == 403
    dismiss = {"first": zofia.pk, "second": copy.pk}
    assert (
        viewer.post(reverse("client-dismiss-duplicate"), dismiss, format="json").status_code == 403
    )


def test_merging_moves_the_vouchers_bought_by_or_for_the_client(api_client_for, tenant_a):
    kept = make(tenant_a, "Zofia", "Lis", phone="+48601234567")
    other = make(tenant_a, "Zosia", "Lis", phone="+48601234567")
    until = add_months(tenant_today(tenant_a), 6)
    values = {"value": Decimal(100), "balance": Decimal(100), "valid_until": until}
    bought = Voucher.objects.create(tenant=tenant_a, code="BUY1", buyer=other, **values)
    gift = Voucher.objects.create(tenant=tenant_a, code="GIFT1", recipient=other, **values)

    assert merge(api_client_for(tenant_a), kept, other).status_code == 200
    bought.refresh_from_db()
    gift.refresh_from_db()
    assert (bought.buyer, gift.recipient) == (kept, kept)


def test_merging_moves_the_karnety(owner, tenant_a):
    kept, other = make(tenant_a, "Zofia", "Lis"), make(tenant_a, "Zosia", "Lis")
    until = add_months(tenant_today(tenant_a), 6)
    package = Package.objects.create(
        tenant=tenant_a, client=other, name="Laser", treatments=6, price=600, vat_rate="8",
        valid_until=until,
    )  # fmt: skip

    assert merge(owner, kept, other).status_code == 200
    package.refresh_from_db()
    assert package.client == kept
