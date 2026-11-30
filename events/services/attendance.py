"""Attendance and free-event RSVP domain service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.db import transaction

from events.models import Event
from events.services.notifications import NotificationService

if TYPE_CHECKING:
    from django.contrib.auth.models import User


class PaidEventRSVPNotAllowedError(ValueError):
    """Raised when RSVP is attempted on a paid, draft, cancelled, or past event."""


@dataclass(frozen=True)
class RSVPResult:
    """Outcome of toggling free-event attendance."""

    attending: bool
    participant_count: int
    message: str


class AttendanceService:
    """Encapsulates atomic free-event RSVP rules and deferred notifications."""

    def __init__(self, notifier: NotificationService | None = None) -> None:
        self._notifier = notifier or NotificationService()

    def toggle_free_rsvp(self, user: User, event: Event) -> RSVPResult:
        with transaction.atomic():
            locked = Event.objects.select_for_update().select_related("organizer").get(pk=event.pk)
            if not locked.is_upcoming:
                raise PaidEventRSVPNotAllowedError(
                    "Attendance registration is only permitted for upcoming published events."
                )
            if not locked.is_free:
                raise PaidEventRSVPNotAllowedError("Paid events require ticket checkout.")

            if locked.participants.filter(pk=user.pk).exists():
                locked.participants.remove(user)
                return RSVPResult(
                    False,
                    locked.participants.count(),
                    "Attendance registration cancelled.",
                )

            locked.participants.add(user)
            count = locked.participants.count()
            transaction.on_commit(
                lambda: self._notifier.enqueue_attendance_confirmation(
                    user, locked, is_paid=False
                )
            )
            return RSVPResult(True, count, "Attendance registration confirmed.")
