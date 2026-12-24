from django.apps import AppConfig


class TreatmentsConfig(AppConfig):
    name = "treatments"
    verbose_name = "Treatments"

    def ready(self) -> None:
        # Registers the hooks for merging clients and for removing a client's data.
        from . import access, retention, signed_forms  # noqa: F401
