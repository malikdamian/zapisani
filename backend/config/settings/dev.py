"""Local development settings."""

from .base import *  # noqa: F403
from .base import DATABASES, env

DEBUG = env.bool("DJANGO_DEBUG", default=True)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1", "backend"])

# runserver answers every request in a new thread, and each thread would keep its own connection
# open until Postgres runs out of them.
DATABASES["default"]["CONN_MAX_AGE"] = 0

# Docker Compose sends e-mails to Mailpit. Without SMTP_HOST they are printed in the log, where
# long lines are encoded (e.g. "=" shows as "=3D"), so links copied from there do not work.
if env("SMTP_HOST", default=""):
    MAILERS = {
        "default": {
            "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
            "OPTIONS": {
                "host": env("SMTP_HOST"),
                "port": env.int("SMTP_PORT", default=1025),
                "timeout": 10,
            },
        }
    }
else:
    MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}
