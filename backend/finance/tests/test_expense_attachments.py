import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from core.models import Perm, Role
from finance.attachments import MAX_ATTACHMENT_SIZE
from finance.models import ExpenseAttachment

from .helpers import make_expense

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 32
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32


@pytest.fixture
def owner(api_client_for, tenant_a):
    return api_client_for(tenant_a, role=Role.OWNER)


def upload(client, expense, content=PDF, name="faktura.pdf"):
    file = SimpleUploadedFile(name, content, content_type="application/octet-stream")
    return client.post(
        reverse("expenseattachment-list"), {"expense": expense.pk, "file": file}, format="multipart"
    )


def download(client, attachment_id):
    response = client.get(reverse("expenseattachment-file", kwargs={"pk": attachment_id}))
    # Reading the whole content closes the file; the test client then keeps the database open.
    content = b"".join(response.streaming_content) if response.status_code == 200 else None
    return response, content


def test_an_invoice_is_uploaded_and_listed_with_its_expense(owner, tenant_a):
    expense = make_expense(tenant_a)

    response = upload(owner, expense, name="Faktura 11-2026.pdf")

    assert response.status_code == 201
    body = response.json()
    assert body | {"id": None, "created_at": None} == {
        "id": None,
        "expense": expense.pk,
        "name": "Faktura 11-2026.pdf",
        "content_type": "application/pdf",
        "size": len(PDF),
        "is_archived": False,
        "created_at": None,
        "file_url": f"/api/finance/expense-attachments/{body['id']}/file/",
    }
    stored = ExpenseAttachment.objects.get(pk=body["id"])
    path = str(stored.file.name)
    assert path.startswith(f"tenants/{tenant_a.pk}/expenses/")
    assert path.endswith(".pdf")
    assert "Faktura" not in path
    assert stored.created_by == owner.user
    detail = owner.get(reverse("expense-detail", kwargs={"pk": expense.pk})).json()
    assert [item["id"] for item in detail["attachments"]] == [body["id"]]


@pytest.mark.parametrize(
    "content, content_type, extension",
    [
        (PDF, "application/pdf", ".pdf"),
        (JPEG, "image/jpeg", ".jpg"),
        (PNG, "image/png", ".png"),
        (WEBP, "image/webp", ".webp"),
    ],
)
def test_the_type_comes_from_the_content_not_the_name(
    owner, tenant_a, content, content_type, extension
):
    response = upload(owner, make_expense(tenant_a), content=content, name="skan.pdf")

    assert response.status_code == 201
    assert response.json()["content_type"] == content_type
    assert str(ExpenseAttachment.objects.get().file.name).endswith(extension)


@pytest.mark.parametrize(
    "content",
    [
        b"<html><script>alert(1)</script></html>",
        b'<svg xmlns="http://www.w3.org/2000/svg"/>',
        b"GIF89a" + b"\x00" * 16,
    ],
)
def test_other_files_are_rejected(owner, tenant_a, content):
    response = upload(owner, make_expense(tenant_a), content=content, name="faktura.pdf")

    assert response.status_code == 400
    assert response.json() == {"file": ["Dodaj plik PDF, JPEG, PNG lub WebP."]}
    assert not ExpenseAttachment.objects.exists()


def test_files_over_10_mb_are_rejected(owner, tenant_a):
    too_big = PDF + b"0" * (MAX_ATTACHMENT_SIZE - len(PDF) + 1)

    response = upload(owner, make_expense(tenant_a), content=too_big)

    assert response.status_code == 400
    assert response.json() == {"file": ["Plik jest większy niż 10 MB."]}


def test_an_expense_of_another_business_cannot_get_files(owner, tenant_b):
    response = upload(owner, make_expense(tenant_b))

    assert response.status_code == 400
    assert "expense" in response.json()


def test_the_file_is_shown_in_the_browser(owner, tenant_a):
    attachment_id = upload(owner, make_expense(tenant_a), name="faktura.pdf").json()["id"]

    response, content = download(owner, attachment_id)

    assert response.status_code == 200
    assert content == PDF
    assert response["Content-Type"] == "application/pdf"
    assert response["Content-Disposition"] == 'inline; filename="faktura.pdf"'
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Cache-Control"] == "private, max-age=3600"


@pytest.mark.parametrize(
    "role, permissions, can_read, can_upload",
    [
        (Role.MANAGER, None, True, True),
        (Role.STAFF, [Perm.VIEW_FINANCE], True, False),
        (Role.RECEPTION, None, False, False),
    ],
)
def test_files_need_view_finance_and_uploads_manage_finance(
    role, permissions, can_read, can_upload, owner, api_client_for, tenant_a
):
    expense = make_expense(tenant_a)
    attachment_id = upload(owner, expense).json()["id"]
    client = api_client_for(tenant_a, role=role, permissions=permissions)

    assert download(client, attachment_id)[0].status_code == (200 if can_read else 403)
    assert upload(client, expense).status_code == (201 if can_upload else 403)


def test_a_removed_attachment_is_hidden_and_can_be_restored(owner, tenant_a):
    expense = make_expense(tenant_a)
    attachment_id = upload(owner, expense).json()["id"]
    url = reverse("expenseattachment-detail", kwargs={"pk": attachment_id})

    assert owner.patch(url, {"is_archived": True}, format="json").status_code == 200

    detail = owner.get(reverse("expense-detail", kwargs={"pk": expense.pk})).json()
    assert detail["attachments"] == []
    assert download(owner, attachment_id)[0].status_code == 404
    stored = ExpenseAttachment.objects.get().file
    assert stored.storage.exists(str(stored.name))

    owner.patch(url, {"is_archived": False}, format="json")
    assert download(owner, attachment_id)[0].status_code == 200


def test_an_attachment_cannot_be_moved_or_replaced(owner, tenant_a):
    attachment_id = upload(owner, make_expense(tenant_a)).json()["id"]
    other = make_expense(tenant_a)
    url = reverse("expenseattachment-detail", kwargs={"pk": attachment_id})

    owner.patch(url, {"expense": other.pk, "name": "x.pdf"}, format="json")

    attachment = ExpenseAttachment.objects.get()
    assert (attachment.expense_id, attachment.name) != (other.pk, "x.pdf")
    assert owner.delete(url).status_code == 405
