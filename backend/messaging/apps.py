from django.apps import AppConfig


class MessagingConfig(AppConfig):
    name = "messaging"
    verbose_name = "Messaging"

    def ready(self) -> None:
        # Registers the hook that clears the messages of a client whose data is removed.
        from . import clients  # noqa: F401
