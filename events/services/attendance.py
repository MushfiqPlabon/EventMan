"""Attendance and free-event RSVP domain service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from events.models import Event
from events.services.notifications import NotificationService

if TYPE_CHECKING:
    from django.contrib.auth.models import User


class PaidEventRSVPNotAllowedError(ValueError):
    """Raised when a user attempts a free RSVP toggle on a paid or non-published event."""


@dataclass(frozen=True)
class RSVPResult:
    """Outcome of toggling free-event attendance."""

    attending: bool
    participant_count: int
    message: str


class AttendanceService:
    """Encapsulates free-event RSVP rules and notification triggers."""

    def __init__(self, notifier: NotificationService | None = None) -> None:
        self._notifier = notifier or NotificationService()

    def toggle_free_rsvp(self, user: User, event: Event) -> RSVPResult:
        if event.status != Event.Status.PUBLISHED:
            raise PaidEventRSVPNotAllowedError("RSVPs are only open for published events.")
        if not event.is_free:
            raise PaidEventRSVPNotAllowedError("Paid events require ticket checkout.")

        if event.participants.filter(pk=user.pk).exists():
            event.participants.remove(user)
            return RSVPResult(False, event.participants.count(), "RSVP cancelled.")

        event.participants.add(user)
        self._notifier.send_attendance_confirmation(user, event, is_paid=False)
        return RSVPResult(True, event.participants.count(), "RSVP confirmed. See you at the event.")
