"""SMS i e-mail > Zalecenia (CARE-1): care sets, their messages, examples and the preview."""

import datetime as dt
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from core.models import Perm, Role
from messaging.care import EXAMPLES, load_examples
from messaging.models import CareMessage, CareSet, CareSetService
from messaging.sms_text import count_sms, sms_text
from messaging.templates import messaging_settings
from services.models import Service, ServiceCategory

pytestmark = pytest.mark.django_db

SETS = reverse("care-set-list")
LOAD = reverse("care-set-load-examples")
PREVIEW = reverse("care-set-preview")

BEFORE = {
    "moment": "before",
    "days": 28,
    "sms_text": "{imie}, od dziś bez słońca. {salon}",
    "email_subject": "Przed wizytą",
    "email_text": "Dzień dobry {imie}! Od dziś prosimy się nie opalać.",
}
REMINDER = {
    "moment": "with_reminder",
    "sms_text": "Ogól miejsce zabiegu.",
    "email_text": "Prosimy ogolić miejsce zabiegu.",
}
AFTER = {
    "moment": "after",
    "hours": 0,
    "sms_text": "48 godz. bez sauny. {salon}",
    "email_subject": "Po wizycie",
    "email_text": "Przez 48 godzin bez sauny.",
}


def set_url(care_set, action="detail"):
    return reverse(f"care-set-{action}", args=[care_set["id"]])


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a)


@pytest.fixture
def add_service():
    def add(tenant, name, **values):
        category, _created = ServiceCategory.objects.get_or_create(tenant=tenant, name="Laser")
        return Service.objects.create(tenant=tenant, category=category, name=name, **values)

    return add


@pytest.fixture
def legs(tenant_a, add_service):
    return add_service(tenant_a, "Laser łydki")


@pytest.fixture
def add_set(owner):
    def add(**values):
        data = {"name": "Laser", "messages": [BEFORE]} | values
        response = owner.post(SETS, data, format="json")
        assert response.status_code == 201, response.json()
        return response.json()

    return add


def change(client, care_set, **values):
    return client.patch(set_url(care_set), values, format="json")


# --- Permissions ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("role", "allowed"),
    [(Role.OWNER, True), (Role.MANAGER, True), (Role.RECEPTION, False), (Role.STAFF, False)],
)
def test_care_sets_need_manage_messaging(api_client_for, tenant_a, add_set, role, allowed):
    care_set = add_set()
    client = api_client_for(tenant_a, role=role)
    preview = {"moment": "before", "channel": "sms", "text": "x"}

    codes = [
        client.get(SETS).status_code,
        client.post(SETS, {"name": "RF", "messages": []}, format="json").status_code,
        change(client, care_set, name="Laser 2").status_code,
        client.post(set_url(care_set, "approve")).status_code,
        client.post(LOAD).status_code,
        client.post(PREVIEW, preview, format="json").status_code,
    ]

    assert codes == ([200, 201, 200, 200, 200, 200] if allowed else [403] * 6)


def test_the_flag_alone_is_enough(api_client_for, tenant_a):
    client = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_MESSAGING])

    assert client.get(SETS).status_code == 200


def test_other_business_is_out_of_reach(owner, api_client_for, tenant_b, add_set):
    care_set = add_set()
    other = api_client_for(tenant_b)

    assert change(other, care_set, name="X").status_code == 404
    assert other.post(set_url(care_set, "approve")).status_code == 404

    theirs = other.post(SETS, {"name": "B", "messages": [BEFORE]}, format="json").json()
    response = change(owner, care_set, messages=[BEFORE | {"id": theirs["messages"][0]["id"]}])
    assert response.status_code == 400


def test_service_of_another_business_is_refused(owner, tenant_b, add_set, add_service):
    foreign = add_service(tenant_b, "Laser")

    assert "services" in change(owner, add_set(), services=[foreign.pk]).json()


# --- Sets and messages ---------------------------------------------------------------------------


def test_a_new_set_is_not_approved_and_keeps_the_order_of_going(add_set, legs):
    after_two_days = AFTER | {"hours": 48}
    week = BEFORE | {"days": 7}

    care_set = add_set(services=[legs.pk], messages=[after_two_days, REMINDER, week, AFTER, BEFORE])

    assert care_set["services"] == [legs.pk]
    assert (care_set["approved_at"], care_set["is_example"], care_set["is_active"]) == (
        None,
        False,
        True,
    )
    assert [(m["moment"], m["days"], m["hours"]) for m in care_set["messages"]] == [
        ("before", 28, None),
        ("before", 7, None),
        ("with_reminder", None, None),
        ("after", None, 0),
        ("after", None, 48),
    ]


@pytest.mark.parametrize(
    ("message", "field"),
    [
        (BEFORE | {"days": 0}, "days"),
        (BEFORE | {"days": 61}, "days"),
        (BEFORE | {"days": None}, "days"),
        (AFTER | {"hours": -1}, "hours"),
        (AFTER | {"hours": 73}, "hours"),
        (AFTER | {"hours": None}, "hours"),
        (AFTER | {"sms_text": ""}, "sms_text"),
        (AFTER | {"email_text": ""}, "email_text"),
        (AFTER | {"email_subject": ""}, "email_subject"),
        (AFTER | {"sms_text": "{nope}"}, "sms_text"),
        (AFTER | {"email_subject": "{nope}"}, "email_subject"),
        (REMINDER | {"email_text": "{link_opinii}"}, "email_text"),
        ({"moment": "before", "days": 3, "email_text": "x"}, "sms_text"),
        ({"sms_text": "x", "email_text": "x"}, "moment"),
    ],
)
def test_wrong_message_is_refused(owner, add_set, message, field):
    care_set = add_set()

    created = owner.post(SETS, {"name": "RF", "messages": [message]}, format="json")
    changed = change(owner, care_set, messages=[BEFORE, message])

    assert list(created.json()["messages"]["0"]) == [field]
    assert list(changed.json()["messages"]) == ["1"]
    assert field in changed.json()["messages"]["1"]
    assert CareMessage.objects.count() == 1


@pytest.mark.parametrize("message", [BEFORE | {"days": 1}, BEFORE | {"days": 60}])
def test_limits_of_the_days_are_allowed(add_set, message):
    add_set(messages=[message, AFTER | {"hours": 72}])


def test_a_set_has_at_most_five_messages_and_one_with_the_reminder(owner):
    six = owner.post(SETS, {"name": "A", "messages": [BEFORE] * 6}, format="json")
    two = owner.post(SETS, {"name": "A", "messages": [REMINDER] * 2}, format="json")

    assert six.json() == {"messages": ["Zestaw ma najwyżej 5 wiadomości."]}
    assert two.json() == {
        "messages": ["Tylko jeden tekst z zestawu może iść razem z przypomnieniem."]
    }


def test_changing_the_list_updates_adds_and_archives(owner, add_set):
    care_set = add_set(messages=[BEFORE, AFTER])
    before, after = care_set["messages"]

    changed = change(
        owner, care_set, messages=[before | {"sms_text": "Nowy tekst"}, REMINDER]
    ).json()

    assert [m["sms_text"] for m in changed["messages"]] == ["Nowy tekst", REMINDER["sms_text"]]
    assert changed["messages"][0]["id"] == before["id"]
    assert CareMessage.objects.get(pk=after["id"]).is_archived


def test_a_text_with_the_reminder_can_swap_places(owner, add_set):
    care_set = add_set(messages=[BEFORE, REMINDER])
    before, reminder = care_set["messages"]

    response = change(
        owner,
        care_set,
        messages=[
            REMINDER | {"id": before["id"]},
            BEFORE | {"id": reminder["id"]},
        ],
    )

    assert [m["id"] for m in response.json()["messages"]] == [reminder["id"], before["id"]]


def test_a_message_deleted_by_somebody_else_is_not_brought_back(owner, add_set):
    care_set = add_set(messages=[BEFORE, AFTER])
    change(owner, care_set, messages=care_set["messages"][:1])

    response = change(owner, care_set, messages=care_set["messages"])

    assert response.status_code == 400
    assert CareMessage.objects.filter(is_archived=False).count() == 1


def test_only_a_new_moment_starts_the_time_again(owner, add_set):
    message = add_set()["messages"][0]
    care_set = {"id": CareSet.objects.get().pk}
    old = timezone.now() - dt.timedelta(days=10)
    CareMessage.objects.update(timing_since=old)

    change(owner, care_set, messages=[message | {"sms_text": "Nowy tekst"}])
    assert CareMessage.objects.get().timing_since == old

    change(owner, care_set, messages=[message | {"days": 14}])
    assert CareMessage.objects.get().timing_since > old


def test_the_name_is_unique_in_a_business(owner, add_set):
    add_set()

    assert owner.post(SETS, {"name": "laser"}, format="json").json() == {
        "name": ["Zestaw o tej nazwie już istnieje."]
    }


# --- Services ------------------------------------------------------------------------------------


def test_a_service_belongs_to_one_set(owner, tenant_a, add_set, add_service, legs):
    add_set(services=[legs.pk])
    arms = add_service(tenant_a, "Laser ręce")

    response = owner.post(SETS, {"name": "RF", "services": [legs.pk, arms.pk]}, format="json")

    assert response.json() == {
        "services": ["Te usługi mają już inne zalecenia: Laser łydki (Laser)."]
    }
    assert not CareSet.objects.filter(name="RF").exists()
    with pytest.raises(IntegrityError), transaction.atomic():
        CareSetService.objects.create(
            care_set=CareSet.objects.create(tenant=tenant_a, name="RF"), service=legs
        )


def test_services_that_stay_keep_the_day_they_were_added(
    owner, tenant_a, add_set, add_service, legs
):
    care_set = add_set(services=[legs.pk])
    old = timezone.now() - dt.timedelta(days=10)
    CareSetService.objects.update(added_at=old)
    arms = add_service(tenant_a, "Laser ręce")

    assert change(owner, care_set, services=[legs.pk, arms.pk]).status_code == 200

    assert CareSetService.objects.get(service=legs).added_at == old
    assert CareSetService.objects.get(service=arms).added_at > old


def test_archived_service_can_stay_but_not_be_added(owner, tenant_a, add_set, add_service, legs):
    care_set = add_set(services=[legs.pk])
    legs.is_archived = True
    legs.save()
    gone = add_service(tenant_a, "Laser ręce", is_archived=True)

    assert change(owner, care_set, services=[legs.pk]).status_code == 200
    assert change(owner, care_set, services=[legs.pk, gone.pk]).json() == {
        "services": ["Laser ręce jest w archiwum."]
    }


# --- Approving and switching off -----------------------------------------------------------------


def test_approving_says_who_and_when(owner, add_set):
    care_set = add_set()

    approved = owner.post(set_url(care_set, "approve")).json()

    assert approved["approved_at"] is not None
    assert approved["approved_by"]
    assert CareSet.objects.get().active_since is not None
    again = owner.post(set_url(care_set, "approve"))
    assert again.json() == {"detail": "Te zalecenia są już zatwierdzone."}


def test_a_set_without_messages_is_not_approved(owner, add_set):
    care_set = add_set(messages=[])

    assert owner.post(set_url(care_set, "approve")).json() == {
        "detail": "Najpierw dodaj wiadomość."
    }


def test_approval_cannot_be_written_by_hand(owner, add_set):
    changed = change(owner, add_set(), approved_at="2026-01-01T10:00:00Z", is_example=True).json()

    assert (changed["approved_at"], changed["is_example"]) == (None, False)


def test_switching_on_again_starts_the_time_again(owner, add_set):
    care_set = add_set()
    owner.post(set_url(care_set, "approve"))
    old = timezone.now() - dt.timedelta(days=10)
    CareSet.objects.update(active_since=old)

    change(owner, care_set, is_active=True)
    assert CareSet.objects.get().active_since == old

    change(owner, care_set, is_active=False)
    assert change(owner, care_set, is_active=True).json()["is_active"] is True
    assert CareSet.objects.filter(active_since__gt=old).exists()


def test_history_shows_the_change(owner, add_set):
    care_set = add_set()
    change(owner, care_set, name="Epilacja laserowa")

    entries = owner.get(set_url(care_set, "history")).json()

    assert "Epilacja laserowa" in str(entries)


# --- Examples ------------------------------------------------------------------------------------


def test_examples_are_not_approved(owner):
    sets = owner.post(LOAD).json()

    assert [(care_set["name"], len(care_set["messages"])) for care_set in sets] == [
        ("Epilacja laserowa", 3),
        ("Henna i laminacja brwi lub rzęs", 2),
        ("RF mikroigłowa", 2),
        ("Zabieg na twarz z kwasami", 2),
    ]
    assert all(s["is_example"] and s["approved_at"] is None for s in sets)


def test_loading_examples_twice_adds_nothing(owner):
    first = owner.post(LOAD).json()
    change(owner, first[0], name="Laser")

    owner.post(LOAD)

    assert CareSet.objects.count() == len(first)


def test_an_approved_example_is_not_an_example_any_more(owner):
    care_set = owner.post(LOAD).json()[0]

    assert owner.post(set_url(care_set, "approve")).json()["is_example"] is False


def test_every_example_passes_the_checks_of_the_editor(owner):
    for care_set in owner.post(LOAD).json():
        response = change(owner, care_set, messages=care_set["messages"])
        assert response.status_code == 200, response.json()


def test_every_separate_example_fits_in_one_sms(tenant_a):
    assert EXAMPLES.exists()
    load_examples(tenant_a)
    values = {"{imie}": "Natalia", "{salon}": "Salon Demo", "{telefon_salonu}": "22 123 45 67"}

    for message in CareMessage.objects.exclude(moment="with_reminder"):
        text = message.sms_text
        for name, value in values.items():
            text = text.replace(name, value)
        assert count_sms(sms_text(text, True)).parts == 1, text


# --- Settings and preview ------------------------------------------------------------------------


def test_settings_have_the_channel_and_the_hour(owner):
    url = reverse("messaging-settings")
    settings = owner.get(url).json()
    assert (settings["care_channel"], settings["care_send_time"]) == ("sms_or_email", "11:00:00")

    changed = owner.patch(url, {"care_channel": "email", "care_send_time": "9:30"}, format="json")

    assert changed.json()["care_channel"] == "email"
    assert changed.json()["care_send_time"] == "09:30:00"


def preview(client, **values):
    data = {"moment": "before", "channel": "sms", "text": "{imie}, bez słońca."} | values
    return client.post(PREVIEW, data, format="json")


def test_preview_counts_a_message_of_its_own(owner):
    sample = preview(owner).json()["sample"]

    assert sample["text"] == sample["added"] == "Natalia, bez slonca."
    assert (sample["sms"]["parts"], sample["sms"]["cost"]) == (1, "0.16")


def test_preview_counts_the_text_with_the_reminder_together(owner, tenant_a):
    settings = messaging_settings(tenant_a)
    settings.salon_phone = "512 000 111"
    settings.save()
    text = "Ogól miejsce zabiegu dzień wcześniej. W dniu wizyty bez kremów i dezodorantu."

    alone = preview(owner, moment="with_reminder", text="").json()["sample"]
    sample = preview(owner, moment="with_reminder", text=text).json()["sample"]

    assert sample["added"] == sms_text(text, True)
    assert sample["text"] == f"{alone['text']} {sample['added']}"
    assert sample["sms"]["characters"] == len(sample["text"])
    assert Decimal(sample["sms"]["cost"]) == Decimal("0.16") * sample["sms"]["parts"]


def test_preview_of_an_email_with_the_reminder_has_its_subject(owner):
    sample = preview(owner, moment="with_reminder", channel="email", text="Ogól nogi.").json()[
        "sample"
    ]

    assert sample["subject"]
    assert "\n\nOgól nogi.\n\n—\n" in sample["text"]
    assert sample["sms"] is None


def test_preview_refuses_the_link_to_reviews(owner):
    assert "text" in preview(owner, text="{link_opinii}").json()
