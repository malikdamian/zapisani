import pytest
from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError

from .helpers import random_password

pytestmark = pytest.mark.django_db

User = get_user_model()
PASSWORD = random_password()


def test_user_logs_in_with_email_and_has_no_username():
    user = User.objects.create_user(email="anna@example.com", password=PASSWORD)

    assert User.USERNAME_FIELD == "email"
    assert not hasattr(user, "username") or user.username is None
    assert authenticate(email="anna@example.com", password=PASSWORD) == user


def test_email_is_normalised_to_lower_case():
    user = User.objects.create_user(email="  Anna@Example.COM ", password="x")

    assert user.email == "anna@example.com"


def test_email_login_is_case_insensitive():
    user = User.objects.create_user(email="anna@example.com", password=PASSWORD)

    assert authenticate(email="ANNA@example.com", password=PASSWORD) == user


def test_email_must_be_unique_ignoring_case():
    User.objects.create_user(email="anna@example.com", password="x")

    with pytest.raises(IntegrityError):
        User.objects.bulk_create([User(email="ANNA@example.com")])


def test_email_is_required():
    with pytest.raises(ValueError):
        User.objects.create_user(email="", password="x")


def test_create_superuser_sets_flags():
    admin = User.objects.create_superuser(email="owner@example.com", password="x")

    assert admin.is_staff
    assert admin.is_superuser
