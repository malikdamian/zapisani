from django.apps import AppConfig


class BookingsConfig(AppConfig):
    name = "bookings"
    verbose_name = "Bookings"

    def ready(self) -> None:
        # Registers the merge hook that moves a merged client's visits.
        from . import clients  # noqa: F401
