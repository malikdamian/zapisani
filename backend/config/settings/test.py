"""Settings for pytest: fast and isolated."""

from .base import *  # noqa: F403
from .base import INSTALLED_APPS

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CELERY_TASK_ALWAYS_EAGER = True
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
FRONTEND_URL = "http://app.test"

# Test-only models and endpoints for the tenancy tests (see tests_support/apps.py).
INSTALLED_APPS = [*INSTALLED_APPS, "tests_support"]
ROOT_URLCONF = "tests_support.urls"
