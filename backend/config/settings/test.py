"""Settings for pytest, mypy and other tools run on the host: fast and isolated."""

import os

# Docker and CI set these; the defaults let pytest and mypy run on the host as well.
os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-secret")
os.environ.setdefault("DATABASE_URL", "postgres://zapisani:zapisani@localhost:5433/zapisani")

from .base import *  # noqa: F403
from .base import INSTALLED_APPS

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CELERY_TASK_ALWAYS_EAGER = True
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
FRONTEND_URL = "http://app.test"
BOOKING_PAGE_URL = "http://umow.test"
SMS_PROVIDER = "fake"
SMSAPI_TOKEN = ""
SMSAPI_REPORT_SECRET = ""

# Test-only models and endpoints for the tenancy tests (see tests_support/apps.py).
INSTALLED_APPS = [*INSTALLED_APPS, "tests_support"]
ROOT_URLCONF = "tests_support.urls"
