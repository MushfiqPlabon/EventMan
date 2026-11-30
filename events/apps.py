"""Application configuration for events."""

from django.apps import AppConfig


class EventsConfig(AppConfig):
    """Django AppConfig for the events app."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "events"

    def ready(self) -> None:
        from events.models import ProfileProvisioner

        ProfileProvisioner.connect()
