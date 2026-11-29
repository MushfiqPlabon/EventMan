"""Tests for atomic, idempotent SSLCommerz checkout, callbacks, and IPN webhooks."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest
from django.core import mail
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from model_bakery import baker
from sslcommerz_python_api.exceptions import SSLCommerzAPIError, SSLCommerzValidationError
from sslcommerz_python_api.models import PaymentResponse, ValidationResponse

from events.models import Event, Payment

if TYPE_CHECKING:
    from django.contrib.auth.models import User


@pytest.fixture
def paid_event(organizer_user: User) -> Event:
    return baker.make(
        Event,
        name="Paid Conference",
        organizer=organizer_user,
        date=timezone.localdate() + timedelta(days=7),
        ticket_price=Decimal("500.00"),
        tickets_sold=0,
        status=Event.Status.PUBLISHED,
    )


@pytest.mark.django_db
def test_initiate_payment_success_and_gateway_failure(
    client: Client,
    participant_user: User,
    paid_event: Event,
    settings: object,
) -> None:
    settings.SSLCOMMERZ_STORE_ID = "store_1"  # type: ignore[attr-defined]
    settings.SSLCOMMERZ_STORE_PASS = "pass_1"  # type: ignore[attr-defined]
    client.force_login(participant_user)

    mock_gateway = MagicMock()
    mock_gateway.initiate_payment.return_value = PaymentResponse(
        status="SUCCESS",
        session_key="sess_123",
        gateway_url="https://sandbox.sslcommerz.com/gwprocess/v4/pay",
    )

    with patch("events.services.payments.SSLCommerzService.create", return_value=mock_gateway):
        response = client.post(reverse("initiate_payment", kwargs={"pk": paid_event.pk}))

    assert response.status_code == 302
    assert response.headers["Location"] == "https://sandbox.sslcommerz.com/gwprocess/v4/pay"
    payment = Payment.objects.get(user=participant_user, event=paid_event)
    assert payment.status == Payment.Status.PENDING
    assert payment.transaction_id.startswith("txn_")

    mock_gateway.initiate_payment.side_effect = SSLCommerzAPIError("Timeout")
    with patch("events.services.payments.SSLCommerzService.create", return_value=mock_gateway):
        fail_resp = client.post(reverse("initiate_payment", kwargs={"pk": paid_event.pk}))
    assert fail_resp.status_code == 302
    assert Payment.objects.filter(status=Payment.Status.FAILED).count() == 1


@pytest.mark.django_db
def test_payment_success_and_ipn_are_idempotent_without_csrf(
    client: Client,
    participant_user: User,
    paid_event: Event,
    settings: object,
) -> None:
    settings.SSLCOMMERZ_STORE_ID = "store_1"  # type: ignore[attr-defined]
    settings.SSLCOMMERZ_STORE_PASS = "pass_1"  # type: ignore[attr-defined]
    payment = Payment.objects.create(
        user=participant_user,
        event=paid_event,
        amount=Decimal("500.00"),
        currency="BDT",
        transaction_id="txn_idempotent_1",
        status=Payment.Status.PENDING,
    )

    mock_gateway = MagicMock()
    mock_gateway.validate_transaction.return_value = ValidationResponse(
        status="VALIDATED",
        data={
            "tran_id": payment.transaction_id,
            "amount": "500.00",
            "currency": "BDT",
        },
    )

    with patch("events.services.payments.SSLCommerzService.create", return_value=mock_gateway):
        success_resp = client.post(
            reverse("payment_success"),
            {"tran_id": payment.transaction_id, "val_id": "val_abc"},
        )
        ipn_resp = client.post(
            reverse("payment_ipn"),
            {"tran_id": payment.transaction_id, "val_id": "val_abc"},
        )

    assert success_resp.status_code == 200
    assert ipn_resp.status_code == 200
    assert ipn_resp.content.decode() == "IPN Processed"

    payment.refresh_from_db()
    paid_event.refresh_from_db()
    assert payment.status == Payment.Status.VALID
    assert payment.gateway_val_id == "val_abc"
    assert paid_event.tickets_sold == 1
    assert paid_event.participants.filter(pk=participant_user.pk).exists()
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_payment_validation_rejects_amount_mismatch_and_gateway_errors(
    client: Client,
    participant_user: User,
    paid_event: Event,
    settings: object,
) -> None:
    settings.SSLCOMMERZ_STORE_ID = "store_1"  # type: ignore[attr-defined]
    settings.SSLCOMMERZ_STORE_PASS = "pass_1"  # type: ignore[attr-defined]
    payment = Payment.objects.create(
        user=participant_user,
        event=paid_event,
        amount=Decimal("500.00"),
        currency="BDT",
        transaction_id="txn_tampered",
        status=Payment.Status.PENDING,
    )

    mock_gateway = MagicMock()
    mock_gateway.validate_transaction.return_value = ValidationResponse(
        status="VALIDATED",
        data={
            "tran_id": payment.transaction_id,
            "amount": "10.00",
            "currency": "BDT",
        },
    )

    with patch("events.services.payments.SSLCommerzService.create", return_value=mock_gateway):
        resp = client.post(
            reverse("payment_ipn"),
            {"tran_id": payment.transaction_id, "val_id": "val_tampered"},
        )
    assert resp.status_code == 400
    payment.refresh_from_db()
    paid_event.refresh_from_db()
    assert payment.status == Payment.Status.FAILED
    assert paid_event.tickets_sold == 0

    mock_gateway.verify_ipn.side_effect = SSLCommerzValidationError("Bad signature")
    p2 = Payment.objects.create(
        user=participant_user,
        event=paid_event,
        amount=Decimal("500.00"),
        currency="BDT",
        transaction_id="txn_bad_sig",
        status=Payment.Status.PENDING,
    )
    with patch("events.services.payments.SSLCommerzService.create", return_value=mock_gateway):
        sig_resp = client.post(
            reverse("payment_ipn"),
            {
                "tran_id": p2.transaction_id,
                "val_id": "val_sig",
                "verify_key": "tran_id",
                "verify_sign": "bogus",
            },
        )
    assert sig_resp.status_code == 400


@pytest.mark.django_db
def test_payment_fail_never_overwrites_valid_payment(
    client: Client,
    participant_user: User,
    paid_event: Event,
) -> None:
    valid_payment = Payment.objects.create(
        user=participant_user,
        event=paid_event,
        amount=Decimal("500.00"),
        currency="BDT",
        transaction_id="txn_already_valid",
        status=Payment.Status.VALID,
    )
    pending_payment = Payment.objects.create(
        user=participant_user,
        event=paid_event,
        amount=Decimal("500.00"),
        currency="BDT",
        transaction_id="txn_still_pending",
        status=Payment.Status.PENDING,
    )

    client.post(reverse("payment_fail"), {"tran_id": valid_payment.transaction_id})
    client.post(reverse("payment_fail"), {"tran_id": pending_payment.transaction_id})

    valid_payment.refresh_from_db()
    pending_payment.refresh_from_db()
    assert valid_payment.status == Payment.Status.VALID
    assert pending_payment.status == Payment.Status.FAILED


@pytest.mark.django_db
def test_checkout_blocks_free_events_and_existing_owners(
    client: Client,
    organizer_user: User,
    participant_user: User,
    paid_event: Event,
) -> None:
    free_event = baker.make(
        Event,
        organizer=organizer_user,
        date=timezone.localdate() + timedelta(days=3),
        ticket_price=Decimal("0.00"),
        status=Event.Status.PUBLISHED,
    )
    client.force_login(participant_user)
    assert client.get(reverse("event_checkout", kwargs={"pk": free_event.pk})).status_code == 404

    paid_event.participants.add(participant_user)
    resp = client.get(reverse("event_checkout", kwargs={"pk": paid_event.pk}))
    assert resp.status_code == 302
    assert resp.headers["Location"] == reverse("events-detail", kwargs={"pk": paid_event.pk})
