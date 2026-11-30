"""Django 6.0 background task definitions for asynchronous email delivery."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.tasks import task

from events.models import Event

User = get_user_model()


@task
def send_attendance_confirmation_task(
    user_id: int,
    event_id: int,
    is_paid: bool,
    transaction_id: str = "",
) -> bool:
    """Deliver attendance or ticket confirmation email using serialized primary keys."""
    from events.services.notifications import NotificationService

    user = User.objects.filter(pk=user_id, is_active=True).first()
    event = Event.objects.select_related("organizer").filter(pk=event_id).first()
    if user is None or event is None:
        return False
    return NotificationService().send_attendance_confirmation(
        user,
        event,
        is_paid=is_paid,
        transaction_id=transaction_id,
    )


@task
def send_contact_inquiry_task(name: str, email: str, subject: str, message: str) -> bool:
    """Deliver a contact inquiry email from serialized string arguments."""
    from events.services.notifications import NotificationService

    return NotificationService().send_contact_inquiry(
        name=name,
        email=email,
        subject=subject,
        message=message,
    )
