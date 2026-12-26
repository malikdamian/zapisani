from django.apps import AppConfig


class OnlineConfig(AppConfig):
    name = "online"
    verbose_name = "Online booking"

    def ready(self) -> None:
        # Registers what happens to remembered phones when a client is merged or removed.
        from . import clients  # noqa: F401
