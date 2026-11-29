"""Notification and email delivery service."""

from __future__ import annotations

import logging
from smtplib import SMTPException
from typing import TYPE_CHECKING

from django.conf import settings
from django.core.mail import EmailMessage, send_mail
from django.template.loader import render_to_string
from django.urls import reverse

if TYPE_CHECKING:
    from django.contrib.auth.models import User

    from events.models import Event

logger = logging.getLogger(__name__)


class NotificationDeliveryError(Exception):
    """Raised when an outbound user-triggered email fails to deliver."""


class NotificationService:
    """Centralized email rendering and resilient delivery."""

    @staticmethod
    def build_event_url(event: Event) -> str:
        return f"{settings.SITE_BASE_URL}{reverse('events-detail', kwargs={'pk': event.pk})}"

    def send_attendance_confirmation(self, user: User, event: Event, *, is_paid: bool) -> bool:
        recipient = (user.email or "").strip()
        if not recipient:
            return False
        context = {
            "user": user,
            "event": event,
            "is_paid": is_paid,
            "event_url": self.build_event_url(event),
            "site_name": settings.SITE_NAME,
        }
        kind = "Ticket Confirmation" if is_paid else "RSVP Confirmation"
        try:
            send_mail(
                subject=f"{kind} for {event.name}",
                message=render_to_string("emails/attendance_confirmation.txt", context),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[recipient],
                html_message=render_to_string("emails/attendance_confirmation.html", context),
                fail_silently=False,
            )
        except (OSError, SMTPException) as exc:
            logger.error("Failed sending confirmation email to %s: %s", recipient, exc)
            return False
        return True

    def send_contact_inquiry(self, *, name: str, email: str, subject: str, message: str) -> None:
        outbound = EmailMessage(
            subject=f"[{settings.SITE_NAME}] {subject}",
            body=f"From: {name} <{email}>\n\n{message}",
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[settings.CONTACT_EMAIL],
            reply_to=[email],
        )
        try:
            outbound.send(fail_silently=False)
        except (OSError, SMTPException) as exc:
            logger.error("Contact form delivery failed for %s: %s", email, exc)
            raise NotificationDeliveryError("Unable to send your message right now.") from exc
