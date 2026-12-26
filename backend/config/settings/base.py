"""Settings shared by every environment. Values that differ come from environment variables."""

from pathlib import Path
from typing import Any

import django_stubs_ext
import environ
from celery.schedules import crontab

# Lets classes such as ModelAdmin take type parameters at runtime (ModelAdmin[Tenant]).
django_stubs_ext.monkeypatch()

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
if (BASE_DIR / ".env").exists():
    environ.Env.read_env(BASE_DIR / ".env", overwrite=False)

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "drf_spectacular",
    "simple_history",
    "core",
    "finance",
    "staff",
    "services",
    "scheduling",
    "clients",
    "bookings",
    "sales",
    "payroll",
    "reports",
    "messaging",
    "treatments",
    "online",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "treatments.device_lock.SigningLockMiddleware",
    "core.tenancy.TenantMiddleware",
    # Records the logged-in user as the author of history entries.
    "simple_history.middleware.HistoryRequestMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DATABASE_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "core.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Polish UI, ready for more languages. Datetimes are stored in UTC and shown in Europe/Warsaw.
LANGUAGE_CODE = "pl"
LANGUAGES = [("pl", "Polski"), ("en", "English")]
LOCALE_PATHS = [BASE_DIR / "locale"]
USE_I18N = True
TIME_ZONE = "Europe/Warsaw"
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Uploaded files are private: without MEDIA_URL nothing serves them directly, the API sends
# them after checking permissions (ADR 006).
MEDIA_ROOT = env.path("MEDIA_ROOT", default=BASE_DIR / "media")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "password_reset": "5/hour",
        "set_password": "20/hour",
        # Per IP address; phones in one mobile network can share an address.
        "online_page": "120/min",
        "online_code": "20/hour",
    },
    # How many proxies in front of the app add the client's address to X-Forwarded-For. With 0 the
    # header is ignored, because anybody can send it.
    "NUM_PROXIES": env.int("TRUSTED_PROXIES", default=0),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Zapisani API",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": "/api",
    "PREPROCESSING_HOOKS": ["online.schema.staff_endpoints"],
    "ENUM_NAME_OVERRIDES": {
        "CareStateEnum": "messaging.care_visits.CareState",
        "CareMomentEnum": "messaging.models.CareMoment",
        "VisitFormStateEnum": "treatments.visit_states.VisitFormState",
        "FormAnswerEnum": "treatments.signed_forms.Answer",
        "GuardianRoleEnum": "treatments.models.GuardianRole",
        "TreatmentDecisionEnum": "treatments.models.TreatmentDecision",
        "SigningModeEnum": "treatments.models.SigningMode",
        "HealthDataAccessEnum": "treatments.models.AccessKind",
        "SigningStateEnum": "treatments.signing_api.SigningState",
        "SkinReactionEnum": "treatments.models.SkinReaction",
        "ReturnSmsStateEnum": "messaging.returns.ReturnSmsState",
        "ImportFieldEnum": "services.price_import.ImportField",
        "OnlineMissingEnum": "online.offer.Missing",
        "RoleEnum": "core.models.Role",
        "PermissionEnum": "core.models.Perm",
        "InvitableRoleEnum": "core.team_api.INVITABLE_ROLES",
        "MembershipStatusEnum": "core.team_api.MembershipStatus",
        "HistoryActionEnum": "core.history.HistoryAction",
        "MoveDirectionEnum": [("up", "Up"), ("down", "Down")],
        "PaymentMethodEnum": "finance.models.PaymentMethod",
        "VatRateEnum": "finance.models.VatRate",
        "TimeOffKindEnum": "scheduling.models.TimeOffKind",
        "TimeOffStatusEnum": "scheduling.models.TimeOffStatus",
        "ExpenseBulkActionEnum": "finance.expenses_api.ExpenseBulkAction",
        "ServiceVatRateEnum": "services.models.ServiceVatRate",
        "ArchivedCategoryServicesEnum": "services.services_api.ArchivedCategoryServices",
        "ImportRowStatusEnum": "services.price_import.ImportRowStatus",
        "ImportIssueEnum": "services.price_import.ImportIssue",
        "GenderEnum": "clients.models.Gender",
        "ConsentChannelEnum": "clients.models.ConsentChannel",
        "MessageKindEnum": "messaging.models.MessageKind",
        "MessageStatusEnum": "messaging.models.MessageStatus",
        "CampaignStatusEnum": "messaging.models.CampaignStatus",
        "AudienceModeEnum": "messaging.models.AudienceMode",
        "LastVisitFilterEnum": "messaging.campaigns.LastVisit",
        "LeftOutReasonEnum": "messaging.campaigns.LeftOut",
        "MessageTemplateKindEnum": "messaging.models.TEMPLATE_KIND_CHOICES",
        "SmsModeEnum": "messaging.api.SMS_MODES",
        "ConsentPurposeEnum": "clients.models.ConsentPurpose",
        "ConsentSourceEnum": "clients.models.ConsentSource",
        "ClientBulkActionEnum": "clients.api.ClientBulkAction",
        "ClientImportKindEnum": "clients.bm_import.ClientImportKind",
        "ClientImportIssueEnum": "clients.bm_import.ClientImportIssue",
        "DuplicateReasonEnum": "clients.merge.DuplicateReason",
        "MergeFieldGroupEnum": "clients.merge.MERGE_FIELD_CHOICES",
        "BookingStatusEnum": "bookings.models.BookingStatus",
        "WaitlistStatusEnum": "bookings.models.WaitlistStatus",
        "WaitlistStateEnum": "bookings.waitlist_api.WaitlistState",
        "ContactResultEnum": "bookings.models.ContactResult",
        "BookingWarningEnum": "bookings.models.BookingWarning",
        "CancelReasonEnum": "bookings.models.CancelReason",
        "BookingSourceEnum": "bookings.models.BookingSource",
        "SaleMethodEnum": "sales.models.SaleMethod",
        "SaleItemKindEnum": "sales.models.SaleItemKind",
        "MessageChannelChoiceEnum": "messaging.models.ChannelChoice",
        "VoucherKindEnum": "sales.models.VoucherKind",
        "VoucherStatusEnum": "sales.models.VoucherStatus",
        "VoucherStatusFilterEnum": "sales.vouchers_api.STATUS_FILTERS",
        "VoucherEventEnum": "sales.vouchers_api.VoucherEvent",
        "PackageStatusEnum": "sales.models.PackageStatus",
        "PackageStatusFilterEnum": "sales.packages_api.PACKAGE_FILTERS",
        "PackageUseKindEnum": "sales.models.PackageUseKind",
        "PayStepEnum": "payroll.api.PAY_STEP_CHOICES",
        "PayrollStatusEnum": "payroll.models.PayrollStatus",
        "ReportPeriodEnum": "reports.reports.PeriodKind",
        "ReportKindEnum": "reports.api.ReportKind",
        "FormKindEnum": "treatments.models.FormKind",
        "FormFlagEnum": "treatments.blocks.Flag",
        "AdviceTimeEnum": "treatments.blocks.AdviceTime",
        "FormSignerEnum": "treatments.blocks.Signer",
        "FieldValueEnum": "treatments.blocks.FieldValue",
    },
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("CACHE_URL", default="redis://localhost:6379/1"),
    }
}

# Product name in e-mails; the working name may change, so it is not hard-coded elsewhere.
APP_NAME = env("APP_NAME", default="Zapisani")
# Links in e-mails point to the SPA.
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:5173").rstrip("/")
# The public booking page has its own host (ADR 016); each salon is at /<slug>.
BOOKING_PAGE_URL = env("BOOKING_PAGE_URL", default="http://localhost:5174").rstrip("/")

# Accounts and login. Sessions are per device, so one person can be logged in on many devices.
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24
INVITATION_TIMEOUT = 60 * 60 * 24 * 7
LOGIN_FAILURE_LIMIT = 5
LOGIN_FAILURE_LIMIT_PER_IP = 20
LOGIN_LOCKOUT_SECONDS = 15 * 60

# E-mail (Django 6.1 MAILERS). Production uses Brevo SMTP; dev sends e-mails to Mailpit.
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="Zapisani <no-reply@localhost>")
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {
            "host": env("SMTP_HOST", default="smtp-relay.brevo.com"),
            "port": env.int("SMTP_PORT", default=587),
            "username": env("SMTP_USERNAME", default=""),
            "password": env("SMTP_PASSWORD", default=""),
            "use_tls": True,
            "timeout": 10,
        },
    }
}

# SMS (ADR 005): "console" prints messages and sends nothing until SMSAPI is set up.
SMS_PROVIDER = env("SMS_PROVIDER", default="console")
SMSAPI_TOKEN = env("SMSAPI_TOKEN", default="")
# Part of the delivery-report URL given to SMSAPI; without it no reports are asked for.
SMSAPI_REPORT_SECRET = env("SMSAPI_REPORT_SECRET", default="")

# Cloudflare Turnstile checks that a person asks for a booking code (ADR 017). The defaults are
# Cloudflare's public test keys, which let everybody through; ``prod.py`` has no default.
TURNSTILE_SITE_KEY = env("TURNSTILE_SITE_KEY", default="1x00000000000000000000AA")
TURNSTILE_SECRET_KEY = env("TURNSTILE_SECRET_KEY", default="1x0000000000000000000000000000000AA")

CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ALWAYS_EAGER = False
CELERY_BEAT_SCHEDULE: dict[str, Any] = {
    # Hourly, so entries appear soon after midnight in every business's time zone.
    "create-due-recurring-expenses": {
        "task": "finance.tasks.create_due_recurring_expenses",
        "schedule": crontab(minute=5),
    },
    "run-message-outbox": {
        "task": "messaging.tasks.run_message_outbox",
        "schedule": crontab(minute="*/5"),
    },
    "delete-old-phone-checks": {
        "task": "online.tasks.delete_old_phone_checks",
        "schedule": crontab(hour=3, minute=30),
    },
}
