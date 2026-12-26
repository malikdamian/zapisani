"""Blocking online booking for a client (ONL-2)."""

import pytest
from django.urls import reverse

from clients.models import Client
from core.models import Perm, Role

from .test_merge import make, merge

pytestmark = pytest.mark.django_db

REASON = "Trzy razy nie przyszła"


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def zofia(tenant_a):
    return make(tenant_a, "Zofia", "Lis", phone="+48601234567")


def url(client, name="client-online-block") -> str:
    return reverse(name, kwargs={"pk": client.pk})


def block(api, client, reason=REASON):
    return api.post(url(client), {"reason": reason}, format="json")


def test_the_card_says_why_who_and_when(owner, zofia):
    assert owner.get(url(zofia, "client-detail")).json()["online_block"] is None

    response = block(owner, zofia)

    assert response.status_code == 200
    assert response.json()["online_block"]["reason"] == REASON
    assert response.json()["online_block"]["blocked_at"] is not None
    assert response.json()["online_block"]["blocked_by"]["email"] == owner.user.email


def test_a_new_reason_keeps_the_day_and_the_history_shows_both(owner, zofia):
    first = block(owner, zofia).json()["online_block"]

    second = block(owner, zofia, "Obraża personel").json()["online_block"]
    unblocked = owner.delete(url(zofia))

    assert second == first | {"reason": "Obraża personel"}
    assert (unblocked.status_code, unblocked.json()["online_block"]) == (200, None)
    history = owner.get(url(zofia, "client-history")).json()
    changes = [
        (change["label"], change["old"], change["new"])
        for entry in history[:-1]
        for change in entry["changes"]
    ]
    label = "Powód blokady rezerwacji online"
    assert changes == [
        (label, "Obraża personel", None),
        (label, REASON, "Obraża personel"),
        (label, None, REASON),
    ]


def test_a_reason_is_needed(owner, zofia):
    assert block(owner, zofia, " ").status_code == 400
    assert owner.post(url(zofia), {}, format="json").status_code == 400


@pytest.mark.parametrize("blocked", ["kept", "merged"])
def test_a_merge_keeps_the_block(owner, tenant_a, zofia, blocked):
    copy = make(tenant_a, "Zosia", "Lis", phone="+48601234567")
    block(owner, zofia if blocked == "kept" else copy)

    merge(owner, zofia, copy)

    zofia.refresh_from_db()
    assert (zofia.online_block_reason, zofia.online_blocked_by) == (REASON, owner.user)
    assert zofia.online_blocked_at is not None


def test_two_blocked_cards_keep_the_reason_of_the_one_that_stays(owner, tenant_a, zofia):
    copy = make(tenant_a, "Zosia", "Lis", phone="+48601234567")
    block(owner, zofia)
    block(owner, copy, "Obraża personel")

    merge(owner, zofia, copy)

    zofia.refresh_from_db()
    assert zofia.online_block_reason == REASON


def test_a_merged_card_cannot_be_blocked(owner, tenant_a, zofia):
    copy = make(tenant_a, "Zosia", "Lis", phone="+48601234567")
    merge(owner, zofia, copy)

    assert block(owner, copy).status_code == 400


def test_the_card_itself_does_not_change_the_block(owner, zofia):
    data = {"online_block": {"reason": REASON}, "online_block_reason": REASON}

    owner.patch(url(zofia, "client-detail"), data, format="json")

    assert Client.objects.get(pk=zofia.pk).online_block is None


def test_it_needs_manage_clients(api_client_for, tenant_a, zofia):
    others = [perm for perm in Perm if perm != Perm.MANAGE_CLIENTS]
    refused = api_client_for(tenant_a, role=Role.MANAGER, permissions=others)
    allowed = api_client_for(
        tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_CLIENTS, Perm.MANAGE_ALL_BOOKINGS]
    )

    assert block(refused, zofia).status_code == 403
    assert refused.delete(url(zofia)).status_code == 403
    assert block(allowed, zofia).status_code == 200


def test_another_business_cannot_reach_it(api_client_for, tenant_b, zofia):
    other = api_client_for(tenant_b)

    assert block(other, zofia).status_code == 404
    assert other.delete(url(zofia)).status_code == 404
