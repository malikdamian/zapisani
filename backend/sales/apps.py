from django.apps import AppConfig


class SalesConfig(AppConfig):
    name = "sales"
    verbose_name = "Sales"

    def ready(self) -> None:
        # Registers the merge hook that moves a merged client's sales.
        from . import clients  # noqa: F401
