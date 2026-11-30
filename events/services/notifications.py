"""Notification formatting, header sanitization, and task enqueueing."""

from __future__ import annotations

import logging
from smtplib import SMTPException
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.core.mail import BadHeaderError, EmailMessage, send_mail
from django.template.loader import render_to_string
from django.urls import reverse

if TYPE_CHECKING:
    from django.contrib.auth.models import User

    from events.models import Event

logger = logging.getLogger(__name__)


class NotificationDeliveryError(Exception):
    """Raised when an outbound user-triggered email fails validation or delivery."""


class NotificationService:
    """Centralized email rendering, header safety, and background task enqueueing."""

    @staticmethod
    def sanitize_header(value: str) -> str:
        if "\r" in value or "\n" in value:
            raise NotificationDeliveryError("Invalid line break detected in email header.")
        return value.strip()

    @staticmethod
    def build_event_url(event: Event) -> str:
        return f"{settings.SITE_BASE_URL}{reverse('events-detail', kwargs={'pk': event.pk})}"

    def _build_attendance_context(
        self,
        user: User,
        event: Event,
        *,
        is_paid: bool,
        transaction_id: str,
    ) -> dict[str, Any]:
        organizer_name = ""
        if event.organizer is not None:
            organizer_name = (
                event.organizer.get_full_name().strip() or event.organizer.get_username()
            )
        return {
            "user": user,
            "event": event,
            "is_paid": is_paid,
            "transaction_id": transaction_id,
            "currency_symbol": settings.CURRENCY_SYMBOL,
            "currency_code": settings.CURRENCY_CODE,
            "organizer_name": organizer_name,
            "support_email": settings.CONTACT_EMAIL,
            "event_url": self.build_event_url(event),
            "site_name": settings.SITE_NAME,
        }

    def send_attendance_confirmation(
        self,
        user: User,
        event: Event,
        *,
        is_paid: bool,
        transaction_id: str = "",
    ) -> bool:
        recipient = (user.email or "").strip()
        if not recipient:
            return False
        context = self._build_attendance_context(
            user, event, is_paid=is_paid, transaction_id=transaction_id
        )
        kind = "Ticket Confirmation" if is_paid else "Attendance Confirmation"
        try:
            clean_subject = self.sanitize_header(f"{kind} - {event.name}")
            send_mail(
                subject=clean_subject,
                message=render_to_string("emails/attendance_confirmation.txt", context),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[recipient],
                html_message=render_to_string("emails/attendance_confirmation.html", context),
                fail_silently=False,
            )
        except (OSError, SMTPException, BadHeaderError, NotificationDeliveryError):
            logger.exception("Failed sending confirmation email to %s", recipient)
            return False
        return True

    def enqueue_attendance_confirmation(
        self,
        user: User,
        event: Event,
        *,
        is_paid: bool,
        transaction_id: str = "",
    ) -> Any:
        if not (user.email or "").strip():
            return None
        from events.tasks import send_attendance_confirmation_task

        return send_attendance_confirmation_task.enqueue(
            user_id=user.pk,
            event_id=event.pk,
            is_paid=is_paid,
            transaction_id=transaction_id,
        )

    def send_contact_inquiry(
        self, *, name: str, email: str, subject: str, message: str
    ) -> bool:
        clean_name = self.sanitize_header(name)
        clean_email = self.sanitize_header(email)
        clean_subject = self.sanitize_header(subject)
        outbound = EmailMessage(
            subject=f"[{settings.SITE_NAME}] {clean_subject}",
            body=f"From: {clean_name} <{clean_email}>\n\n{message}",
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[settings.CONTACT_EMAIL],
            reply_to=[clean_email],
        )
        try:
            outbound.send(fail_silently=False)
        except (OSError, SMTPException, BadHeaderError) as exc:
            logger.exception("Contact form delivery failed for %s", clean_email)
            raise NotificationDeliveryError("Unable to deliver message at this time.") from exc
        return True

    def enqueue_contact_inquiry(
        self, *, name: str, email: str, subject: str, message: str
    ) -> Any:
        from events.tasks import send_contact_inquiry_task

        clean_name = self.sanitize_header(name)
        clean_email = self.sanitize_header(email)
        clean_subject = self.sanitize_header(subject)
        return send_contact_inquiry_task.enqueue(
            name=clean_name,
            email=clean_email,
            subject=clean_subject,
            message=message,
        )
