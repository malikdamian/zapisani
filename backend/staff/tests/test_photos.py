"""Photos of the staff (ONL-13)."""

from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import ExifTags, Image

from core.models import Membership, Perm, Role
from staff.models import StaffMember
from staff.photos import MAX_PIXELS, SIDE

pytestmark = pytest.mark.django_db

RED, BLUE = (255, 0, 0), (0, 0, 255)


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


@pytest.fixture
def ola(tenant_a):
    return StaffMember.objects.create(tenant=tenant_a, first_name="Ola")


def url(member, action="photo"):
    return reverse(f"staffmember-{action}", kwargs={"pk": member.pk})


def picture(size=(800, 600), kind="JPEG", mode="RGB", color=RED, **options) -> bytes:
    content = BytesIO()
    Image.new(mode, size, color).save(content, kind, **options)
    return content.getvalue()


def upload(client, member, content, name="ola.jpg"):
    file = SimpleUploadedFile(name, content, content_type="image/jpeg")
    return client.post(url(member), {"file": file}, format="multipart")


def saved(client, member) -> Image.Image:
    response = client.get(url(member))
    assert (response.status_code, response["Content-Type"]) == (200, "image/jpeg")
    return Image.open(BytesIO(b"".join(response)))


def pixel(photo: Image.Image, place: tuple[int, int]) -> tuple[int, ...]:
    color = photo.getpixel(place)
    assert isinstance(color, tuple)
    return color


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP"])
def test_a_photo_becomes_a_small_square_jpeg(owner, ola, tenant_a, kind):
    response = upload(owner, ola, picture((1200, 900), kind), name="../Ola Nowak.svg")

    assert response.status_code == 200
    photo = saved(owner, ola)
    assert (photo.format, photo.size) == ("JPEG", (SIDE, SIDE))
    ola.refresh_from_db()
    assert response.json()["photo_version"] == ola.photo_version != ""
    assert ola.photo.name == f"tenants/{tenant_a.pk}/staff/{ola.photo_version}.jpg"


def test_the_photo_is_turned_upright_and_loses_everything_but_the_picture(owner, ola):
    # Saved lying on its side, as phones do: the red half is on top when it is shown upright.
    image = Image.new("RGB", (600, 600), BLUE)
    image.paste(RED, (0, 0, 300, 600))
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    exif[ExifTags.Base.Model] = "Telefon Oli"
    exif.get_ifd(ExifTags.IFD.GPSInfo)[ExifTags.GPS.GPSLatitude] = (52.0, 13.0, 47.0)
    content = BytesIO()
    image.save(content, "JPEG", exif=exif, comment=b"sekret")

    upload(owner, ola, content.getvalue() + b"<script>tajne</script>")

    photo = saved(owner, ola)
    top, bottom = pixel(photo, (240, 60)), pixel(photo, (240, 420))
    assert (top[0] > 200, bottom[2] > 200) == (True, True)
    assert dict(photo.getexif()) == {}
    raw = b"".join(owner.get(url(ola)))
    assert not any(word in raw for word in (b"Exif", b"Telefon", b"sekret", b"tajne"))


def test_a_see_through_picture_gets_a_white_background(owner, ola):
    upload(owner, ola, picture(kind="PNG", mode="RGBA", color=(0, 0, 0, 0)))

    assert pixel(saved(owner, ola), (10, 10)) == (255, 255, 255)


def test_a_small_picture_is_not_made_larger(owner, ola):
    upload(owner, ola, picture((200, 120)))

    assert saved(owner, ola).size == (120, 120)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "Dodaj plik JPEG, PNG lub WebP."),
        (b"%PDF-1.7", "Dodaj plik JPEG, PNG lub WebP."),
        (picture(kind="GIF", mode="L", color=0), "Dodaj plik JPEG, PNG lub WebP."),
        (picture() + b"0" * 2 * 1024 * 1024, "Plik jest większy niż 2 MB."),
        (picture()[:400], "Nie udało się odczytać zdjęcia. Wybierz inne."),
        (b"\x89PNG\r\n\x1a\n" + b"0" * 64, "Nie udało się odczytać zdjęcia. Wybierz inne."),
        (
            picture((MAX_PIXELS // 1000 + 1, 1000), "PNG", "L", 0),
            "Zdjęcie ma za dużo pikseli. Wybierz mniejsze.",
        ),
    ],
    ids=["svg", "pdf", "gif", "too large", "cut off", "broken", "too many pixels"],
)
def test_other_files_are_refused(owner, ola, content, message):
    response = upload(owner, ola, content)

    assert (response.status_code, response.json()) == (400, {"file": [message]})
    assert owner.get(url(ola)).status_code == 404


def test_the_photo_can_be_replaced_and_removed(owner, ola):
    first = upload(owner, ola, picture()).json()["photo_version"]
    second = upload(owner, ola, picture(color=BLUE)).json()["photo_version"]

    assert first != second
    assert pixel(saved(owner, ola), (10, 10))[2] > 200
    response = owner.delete(url(ola))
    assert (response.status_code, response.json()["photo_version"]) == (200, "")
    assert owner.get(url(ola)).status_code == 404


def test_the_history_says_what_happened_without_file_names(owner, ola):
    upload(owner, ola, picture())
    upload(owner, ola, picture(color=BLUE))
    owner.delete(url(ola))

    entries = owner.get(url(ola, "history")).json()

    changes = [change for entry in entries for change in entry["changes"]]
    photo = [change for change in changes if change["field"] == "photo"]
    assert [(change["label"], change["new"]) for change in photo] == [
        ("Zdjęcie", "usunięto zdjęcie"),
        ("Zdjęcie", "zmieniono zdjęcie"),
        ("Zdjęcie", "dodano zdjęcie"),
    ]


def test_saving_the_profile_keeps_the_photo(owner, ola):
    version = upload(owner, ola, picture()).json()["photo_version"]

    response = owner.patch(
        url(ola, "detail"), {"first_name": "Aleksandra", "photo_version": ""}, format="json"
    )

    assert response.json()["photo_version"] == version


def test_photos_need_manage_staff(api_client_for, make_member, tenant_a, ola):
    ola.membership = Membership.objects.get(user=make_member(tenant_a, role=Role.STAFF))
    ola.save()
    allowed = api_client_for(tenant_a, role=Role.STAFF, permissions=[Perm.MANAGE_STAFF])
    others = [perm for perm in Perm if perm != Perm.MANAGE_STAFF]
    refused = api_client_for(tenant_a, role=Role.MANAGER, permissions=others)

    assert upload(allowed, ola, picture()).status_code == 200
    assert allowed.get(url(ola)).status_code == 200
    answers = [refused.get(url(ola)), upload(refused, ola, picture()), refused.delete(url(ola))]
    assert [answer.status_code for answer in answers] == [403] * 3


def test_a_person_of_another_business_is_not_found(api_client_for, owner, tenant_b, ola):
    upload(owner, ola, picture())
    stranger = api_client_for(tenant_b, role=Role.OWNER)

    answers = [stranger.get(url(ola)), upload(stranger, ola, picture()), stranger.delete(url(ola))]

    assert [answer.status_code for answer in answers] == [404] * 3
    assert owner.get(url(ola)).status_code == 200
