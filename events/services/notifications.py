"""Notification and email delivery service."""

from __future__ import annotations

import logging
from smtplib import SMTPException
from typing import TYPE_CHECKING

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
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
        """Build an absolute event URL using env-configured SITE_BASE_URL."""
        return f"{settings.SITE_BASE_URL}{reverse('event_detail', kwargs={'pk': event.pk})}"

    def send_attendance_confirmation(
        self,
        user: User,
        event: Event,
        *,
        is_paid: bool,
    ) -> bool:
        """Send HTML and plain-text attendance confirmation to the participant."""
        recipient = (user.email or "").strip()
        if not recipient:
            logger.info("Skipping attendance email for user %s without email address", user.pk)
            return False

        context = {
            "user": user,
            "event": event,
            "is_paid": is_paid,
            "event_url": self.build_event_url(event),
            "site_name": settings.SITE_NAME,
        }
        kind = "Ticket Confirmation" if is_paid else "RSVP Confirmation"
        subject = f"{kind} for {event.name}"
        text_body = render_to_string("emails/attendance_confirmation.txt", context)
        html_body = render_to_string("emails/attendance_confirmation.html", context)

        message = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient],
        )
        message.attach_alternative(html_body, "text/html")

        try:
            message.send(fail_silently=False)
        except (OSError, SMTPException) as exc:
            logger.error("Failed sending confirmation email to %s: %s", recipient, exc)
            return False
        return True

    def send_contact_inquiry(
        self,
        *,
        name: str,
        email: str,
        subject: str,
        message: str,
    ) -> None:
        """Forward a contact form inquiry to the configured site contact address."""
        body = f"From: {name} <{email}>\n\n{message}"
        outbound = EmailMultiAlternatives(
            subject=f"[{settings.SITE_NAME}] {subject}",
            body=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[settings.CONTACT_EMAIL],
            reply_to=[email],
        )
        try:
            outbound.send(fail_silently=False)
        except (OSError, SMTPException) as exc:
            logger.error("Contact form delivery failed for %s: %s", email, exc)
            raise NotificationDeliveryError("Unable to send your message right now.") from exc
