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
from sslcommerz_python_api import SSLCommerzService
from sslcommerz_python_api.exceptions import SSLCommerzError
from sslcommerz_python_api.models import CustomerInfo, PaymentRequest

from events.models import Event, Payment
from events.services.notifications import NotificationService

if TYPE_CHECKING:
    from django.contrib.auth.models import User

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CheckoutSessionResult:
    """Outcome of initiating an external payment session."""

    success: bool
    gateway_url: str | None = None
    payment: Payment | None = None
    error: str | None = None


@dataclass(frozen=True)
class PaymentValidationResult:
    """Outcome of validating a payment callback or IPN webhook."""

    success: bool
    payment: Payment | None = None
    event: Event | None = None
    already_processed: bool = False
    error: str | None = None


class PaymentService:
    """Handles checkout creation, atomic validation, and failure recording."""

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
        store_id = settings.SSLCOMMERZ_STORE_ID
        store_pass = settings.SSLCOMMERZ_STORE_PASS
        if not store_id or not store_pass:
            raise ValueError("Payment gateway credentials are not configured.")
        self._gateway = SSLCommerzService.create(
            store_id=store_id,
            store_pass=store_pass,
            is_sandbox=settings.SSLCOMMERZ_IS_SANDBOX,
            timeout=settings.SSLCOMMERZ_TIMEOUT_SECONDS,
        )
        return self._gateway

    @staticmethod
    def _build_customer(user: User) -> CustomerInfo:
        profile = getattr(user, "profile", None)
        phone = str(getattr(profile, "phone_number", "") or "").strip()
        full_name = user.get_full_name().strip()
        return CustomerInfo(
            name=full_name or user.get_username(),
            email=user.email or settings.DEFAULT_FROM_EMAIL,
            address1=settings.SSLCOMMERZ_DEFAULT_ADDRESS,
            city=settings.SSLCOMMERZ_DEFAULT_CITY,
            postcode=settings.SSLCOMMERZ_DEFAULT_POSTCODE,
            country=settings.SSLCOMMERZ_DEFAULT_COUNTRY,
            phone=phone or settings.SSLCOMMERZ_DEFAULT_PHONE,
        )

    def initiate_checkout(
        self,
        request: HttpRequest,
        user: User,
        event: Event,
    ) -> CheckoutSessionResult:
        """Create a pending Payment row and initiate an SSLCommerz session."""
        if event.status != Event.Status.PUBLISHED or event.is_free:
            return CheckoutSessionResult(
                success=False,
                error="Tickets cannot be purchased for this event.",
            )
        if event.participants.filter(pk=user.pk).exists():
            return CheckoutSessionResult(
                success=False,
                error="You already own a ticket for this event.",
            )

        payment = Payment.objects.create(
            user=user,
            event=event,
            amount=event.ticket_price,
            currency=settings.CURRENCY_CODE,
            transaction_id=f"txn_{uuid.uuid4().hex}",
            status=Payment.Status.PENDING,
        )

        try:
            gateway = self._get_gateway()
            payload = PaymentRequest(
                store_id=settings.SSLCOMMERZ_STORE_ID,
                store_pass=settings.SSLCOMMERZ_STORE_PASS,
                total_amount=event.ticket_price,
                currency=settings.CURRENCY_CODE,
                tran_id=payment.transaction_id,
                success_url=request.build_absolute_uri(reverse("payment_success")),
                fail_url=request.build_absolute_uri(reverse("payment_fail")),
                cancel_url=request.build_absolute_uri(reverse("payment_fail")),
                ipn_url=request.build_absolute_uri(reverse("payment_ipn")),
                product_name=event.name[:250],
                product_category=event.category.name if event.category else "Event",
                product_profile="general",
                customer=self._build_customer(user),
            )
            response = gateway.initiate_payment(payload)
        except (SSLCommerzError, ValueError) as exc:
            logger.error("Payment session creation failed for %s: %s", payment.transaction_id, exc)
            payment.status = Payment.Status.FAILED
            payment.save(update_fields=["status", "modified"])
            return CheckoutSessionResult(
                success=False,
                payment=payment,
                error="Unable to start payment session. Please try again later.",
            )

        if not response.is_success or not response.gateway_url:
            payment.status = Payment.Status.FAILED
            payment.save(update_fields=["status", "modified"])
            return CheckoutSessionResult(
                success=False,
                payment=payment,
                error="Payment gateway did not return a checkout URL.",
            )

        return CheckoutSessionResult(
            success=True,
            gateway_url=response.gateway_url,
            payment=payment,
        )

    @staticmethod
    def _matches_payment(payment: Payment, data: Mapping[str, Any]) -> bool:
        """Verify gateway amount, currency, and transaction ID against DB record."""
        if str(data.get("tran_id", "")) != payment.transaction_id:
            return False
        if str(data.get("currency", "")) != payment.currency:
            return False
        try:
            paid_amount = Decimal(str(data.get("amount", "")))
        except InvalidOperation:
            return False
        return paid_amount == payment.amount

    def _verify_with_gateway(
        self,
        gateway: SSLCommerzService,
        payload: Mapping[str, str],
        val_id: str,
    ) -> dict[str, Any] | None:
        """Verify IPN signature if provided and validate transaction server-side."""
        try:
            if "verify_sign" in payload and "verify_key" in payload:
                gateway.verify_ipn(dict(payload))
            validation = gateway.validate_transaction(val_id)
        except SSLCommerzError as exc:
            logger.warning("Gateway validation error for val_id=%s: %s", val_id, exc)
            return None
        if not validation.is_validated:
            return None
        return dict(validation.data)

    def validate_callback(self, payload: Mapping[str, str]) -> PaymentValidationResult:
        """Atomically and idempotently validate a payment callback or IPN."""
        tran_id = str(payload.get("tran_id", "")).strip()
        val_id = str(payload.get("val_id", "")).strip()
        if not tran_id or not val_id:
            return PaymentValidationResult(success=False, error="Missing transaction details.")

        try:
            gateway = self._get_gateway()
        except ValueError:
            return PaymentValidationResult(success=False, error="Payment gateway unavailable.")

        with transaction.atomic():
            try:
                payment = (
                    Payment.objects.select_for_update()
                    .select_related("event", "user")
                    .get(transaction_id=tran_id)
                )
            except Payment.DoesNotExist:
                return PaymentValidationResult(success=False, error="Payment record not found.")

            if payment.status == Payment.Status.VALID:
                return PaymentValidationResult(
                    success=True,
                    payment=payment,
                    event=payment.event,
                    already_processed=True,
                )

            validated_data = self._verify_with_gateway(gateway, payload, val_id)
            if validated_data is None or not self._matches_payment(payment, validated_data):
                if payment.status == Payment.Status.PENDING:
                    payment.status = Payment.Status.FAILED
                    payment.save(update_fields=["status", "modified"])
                return PaymentValidationResult(
                    success=False,
                    payment=payment,
                    error="Payment verification failed.",
                )

            event = Event.objects.select_for_update().get(pk=payment.event_id)
            Event.objects.filter(pk=event.pk).update(tickets_sold=F("tickets_sold") + 1)
            event.participants.add(payment.user)
            payment.status = Payment.Status.VALID
            payment.gateway_val_id = val_id
            payment.save(update_fields=["status", "gateway_val_id", "modified"])

            transaction.on_commit(
                lambda: self._notifier.send_attendance_confirmation(
                    payment.user, event, is_paid=True
                )
            )

        event.refresh_from_db()
        return PaymentValidationResult(success=True, payment=payment, event=event)

    def mark_failed(self, payload: Mapping[str, str]) -> bool:
        """Mark a PENDING payment as FAILED; never overwrite VALID payments."""
        tran_id = str(payload.get("tran_id", "")).strip()
        if not tran_id:
            return False

        with transaction.atomic():
            updated = Payment.objects.filter(
                transaction_id=tran_id,
                status=Payment.Status.PENDING,
            ).update(status=Payment.Status.FAILED)
        return updated > 0
