"""Atomic, idempotent payment orchestration backed by SSLCommerz."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.http import HttpRequest
from django.urls import reverse
from django.utils import timezone
from sslcommerz_python_api import SSLCommerzService
from sslcommerz_python_api.exceptions import SSLCommerzError
from sslcommerz_python_api.models import CustomerInfo, PaymentRequest

from events.models import Event, Payment
from events.services.analytics import AnalyticsService
from events.services.notifications import NotificationService

if TYPE_CHECKING:
    from django.contrib.auth.models import User

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CheckoutSessionResult:
    success: bool
    gateway_url: str | None = None
    payment: Payment | None = None
    error: str | None = None


@dataclass(frozen=True)
class PaymentValidationResult:
    success: bool
    payment: Payment | None = None
    event: Event | None = None
    error: str | None = None


class PaymentService:
    """Handles checkout creation, off-lock verification, and atomic settlement."""

    def __init__(
        self,
        gateway: SSLCommerzService | None = None,
        notifier: NotificationService | None = None,
    ) -> None:
        self._gateway = gateway
        self._notifier = notifier or NotificationService()

    def _get_gateway(self) -> SSLCommerzService:
        if self._gateway is not None:
            return self._gateway
        if not settings.SSLCOMMERZ_STORE_ID or not settings.SSLCOMMERZ_STORE_PASS:
            raise ValueError("Payment gateway credentials are not configured.")
        self._gateway = SSLCommerzService.create(
            store_id=settings.SSLCOMMERZ_STORE_ID,
            store_pass=settings.SSLCOMMERZ_STORE_PASS,
            is_sandbox=settings.SSLCOMMERZ_IS_SANDBOX,
            timeout=settings.SSLCOMMERZ_TIMEOUT_SECONDS,
        )
        return self._gateway

    @staticmethod
    def _build_customer(user: User) -> CustomerInfo:
        profile = getattr(user, "profile", None)
        phone = str(getattr(profile, "phone_number", "") or "").strip()
        return CustomerInfo(
            name=user.get_full_name().strip() or user.get_username(),
            email=user.email or settings.DEFAULT_FROM_EMAIL,
            address1=settings.SSLCOMMERZ_DEFAULT_ADDRESS,
            city=settings.SSLCOMMERZ_DEFAULT_CITY,
            postcode=settings.SSLCOMMERZ_DEFAULT_POSTCODE,
            country=settings.SSLCOMMERZ_DEFAULT_COUNTRY,
            phone=phone or settings.SSLCOMMERZ_DEFAULT_PHONE,
        )

    def _prepare_pending_payment(self, user: User, event: Event) -> Payment | str:
        with transaction.atomic():
            locked = Event.objects.select_for_update().get(pk=event.pk)
            if not locked.is_upcoming or locked.is_free:
                return "Tickets cannot be purchased for this event."
            has_ticket = (
                locked.participants.filter(pk=user.pk).exists()
                or Payment.objects.filter(
                    user=user, event=locked, status=Payment.Status.VALID
                ).exists()
            )
            if has_ticket:
                return "You already own a ticket for this event."
            Payment.objects.filter(user=user, event=locked, status=Payment.Status.PENDING).update(
                status=Payment.Status.FAILED, modified=timezone.now()
            )
            return Payment.objects.create(
                user=user,
                event=locked,
                amount=locked.ticket_price,
                currency=settings.CURRENCY_CODE,
                transaction_id=f"txn_{uuid.uuid4().hex}",
                status=Payment.Status.PENDING,
            )

    def _build_payment_request(
        self, request: HttpRequest, user: User, event: Event, tran_id: str
    ) -> PaymentRequest:
        max_len = int(settings.SSLCOMMERZ_PRODUCT_NAME_MAX_LEN)
        category_name = (
            event.category.name if event.category else settings.SSLCOMMERZ_DEFAULT_CATEGORY
        )
        return PaymentRequest(
            store_id=settings.SSLCOMMERZ_STORE_ID,
            store_pass=settings.SSLCOMMERZ_STORE_PASS,
            total_amount=event.ticket_price,
            currency=settings.CURRENCY_CODE,
            tran_id=tran_id,
            success_url=request.build_absolute_uri(reverse("payment-success")),
            fail_url=request.build_absolute_uri(reverse("payment-fail")),
            cancel_url=request.build_absolute_uri(reverse("payment-fail")),
            ipn_url=request.build_absolute_uri(reverse("payment-ipn")),
            product_name=event.name[:max_len],
            product_category=category_name,
            product_profile=settings.SSLCOMMERZ_PRODUCT_PROFILE,
            customer=self._build_customer(user),
        )

    def initiate_checkout(
        self, request: HttpRequest, user: User, event: Event
    ) -> CheckoutSessionResult:
        prepared = self._prepare_pending_payment(user, event)
        if isinstance(prepared, str):
            return CheckoutSessionResult(False, error=prepared)

        try:
            gateway = self._get_gateway()
            resp = gateway.initiate_payment(
                self._build_payment_request(request, user, event, prepared.transaction_id)
            )
        except SSLCommerzError, ValueError, OSError:
            logger.exception("Payment session failed for %s", prepared.transaction_id)
            self._mark_payment_failed(prepared.pk)
            return CheckoutSessionResult(
                False, payment=prepared, error="Unable to start payment session. Please try again."
            )

        if not resp.is_success or not resp.gateway_url:
            self._mark_payment_failed(prepared.pk)
            return CheckoutSessionResult(
                False, payment=prepared, error="Payment gateway did not return a checkout URL."
            )
        return CheckoutSessionResult(True, gateway_url=resp.gateway_url, payment=prepared)

    @staticmethod
    def _matches_payment(payment: Payment, data: Mapping[str, Any]) -> bool:
        if (
            str(data.get("tran_id", "")) != payment.transaction_id
            or str(data.get("currency", "")) != payment.currency
        ):
            return False
        try:
            return Decimal(str(data.get("amount", ""))) == payment.amount
        except InvalidOperation:
            return False

    def _verify_gateway_payload(
        self,
        gateway: SSLCommerzService,
        payment: Payment,
        payload: Mapping[str, str],
        val_id: str,
        *,
        require_ipn_signature: bool,
    ) -> bool:
        try:
            has_sig = "verify_sign" in payload and "verify_key" in payload
            if require_ipn_signature and not has_sig:
                return False
            if require_ipn_signature or has_sig:
                gateway.verify_ipn(dict(payload))
            validation = gateway.validate_transaction(val_id)
        except (SSLCommerzError, ValueError, OSError) as exc:
            logger.warning("Gateway validation error for val_id=%s: %s", val_id, exc)
            return False
        return bool(
            validation.is_validated and self._matches_payment(payment, dict(validation.data))
        )

    @staticmethod
    def _mark_payment_failed(payment_id: int) -> Payment:
        with transaction.atomic():
            Payment.objects.filter(pk=payment_id, status=Payment.Status.PENDING).update(
                status=Payment.Status.FAILED, modified=timezone.now()
            )
            return Payment.objects.select_related("event", "user").get(pk=payment_id)

    def _finalize_valid_payment(self, payment_id: int, val_id: str) -> PaymentValidationResult:
        with transaction.atomic():
            payment = (
                Payment.objects.select_for_update()
                .select_related("event", "user")
                .get(pk=payment_id)
            )
            if payment.status == Payment.Status.VALID:
                return PaymentValidationResult(True, payment=payment, event=payment.event)

            event = (
                Event.objects.select_for_update()
                .select_related("organizer")
                .get(pk=payment.event_id)
            )
            if not event.participants.filter(pk=payment.user_id).exists():
                Event.objects.filter(pk=event.pk).update(tickets_sold=F("tickets_sold") + 1)
                event.participants.add(payment.user)

            payment.status = Payment.Status.VALID
            payment.gateway_val_id = val_id
            payment.save(update_fields=["status", "gateway_val_id", "modified"])
            transaction.on_commit(lambda: self._on_payment_confirmed(payment, event))
        event.refresh_from_db()
        return PaymentValidationResult(True, payment=payment, event=event)

    def _on_payment_confirmed(self, payment: Payment, event: Event) -> None:
        AnalyticsService.invalidate_stats(organizer_id=event.organizer_id)
        self._notifier.enqueue_attendance_confirmation(
            payment.user,
            event,
            is_paid=True,
            transaction_id=payment.transaction_id,
        )

    def validate_callback(
        self, payload: Mapping[str, str], *, require_ipn_signature: bool = False
    ) -> PaymentValidationResult:
        tran_id = str(payload.get("tran_id", "")).strip()
        val_id = str(payload.get("val_id", "")).strip()
        if not tran_id or not val_id:
            return PaymentValidationResult(False, error="Missing transaction details.")

        payment = (
            Payment.objects.select_related("event", "user").filter(transaction_id=tran_id).first()
        )
        if payment is None:
            return PaymentValidationResult(False, error="Payment record not found.")
        if payment.status == Payment.Status.VALID:
            return PaymentValidationResult(True, payment=payment, event=payment.event)

        try:
            gateway = self._get_gateway()
        except ValueError:
            return PaymentValidationResult(False, error="Payment gateway unavailable.")

        if not self._verify_gateway_payload(
            gateway, payment, payload, val_id, require_ipn_signature=require_ipn_signature
        ):
            failed_payment = self._mark_payment_failed(payment.pk)
            return PaymentValidationResult(
                False, payment=failed_payment, error="Payment verification failed."
            )
        return self._finalize_valid_payment(payment.pk, val_id)

    def _has_valid_ipn_signature(self, payload: Mapping[str, str]) -> bool:
        if "verify_sign" not in payload or "verify_key" not in payload:
            return False
        try:
            return bool(self._get_gateway().verify_ipn(dict(payload)))
        except SSLCommerzError, ValueError:
            return False

    def mark_failed(self, payload: Mapping[str, str], *, actor: User | None = None) -> bool:
        tran_id = str(payload.get("tran_id", "")).strip()
        if not tran_id:
            return False

        verified_ipn = self._has_valid_ipn_signature(payload)
        if not verified_ipn and actor is None:
            return False

        filters: dict[str, Any] = {"transaction_id": tran_id, "status": Payment.Status.PENDING}
        if not verified_ipn and actor is not None:
            filters["user"] = actor

        with transaction.atomic():
            updated = Payment.objects.filter(**filters).update(
                status=Payment.Status.FAILED, modified=timezone.now()
            )
            return updated > 0
