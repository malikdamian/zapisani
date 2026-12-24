from django.apps import AppConfig


class TreatmentsConfig(AppConfig):
    name = "treatments"
    verbose_name = "Treatments"

    def ready(self) -> None:
        # Registers the hook that clears records when a client's data is removed.
        from . import records  # noqa: F401
