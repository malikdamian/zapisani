from django.apps import AppConfig


class TestsSupportConfig(AppConfig):
    """Test-only app: small tenant-scoped models and endpoints used by the tenancy tests.

    Installed only in ``config.settings.test``; never in dev or production.
    """

    name = "tests_support"
