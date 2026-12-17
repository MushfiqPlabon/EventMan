"""Tests for atomic, idempotent SSLCommerz checkout, callbacks, IPN, and failure controls."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any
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
from events.services import PaymentService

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
def test_initiate_payment_success_supersedes_pending_and_handles_failure(
    client: Client,
    participant_user: User,
    paid_event: Event,
    settings: Any,
) -> None:
    settings.SSLCOMMERZ_STORE_ID = "store_1"
    settings.SSLCOMMERZ_STORE_PASS = "pass_1"
    client.force_login(participant_user)

    assert client.get(reverse("event-checkout", kwargs={"pk": paid_event.pk})).status_code == 200

    mock_gateway = MagicMock()
    mock_gateway.initiate_payment.return_value = PaymentResponse(
        status="SUCCESS",
        session_key="sess_123",
        gateway_url="https://sandbox.sslcommerz.com/gwprocess/v4/pay",
    )

    with patch("events.services.payments.SSLCommerzService.create", return_value=mock_gateway):
        response = client.post(reverse("initiate-payment", kwargs={"pk": paid_event.pk}))

    assert response.status_code == 302
    assert response.headers["Location"] == "https://sandbox.sslcommerz.com/gwprocess/v4/pay"
    p1 = Payment.objects.get(user=participant_user, event=paid_event)
    assert p1.status == Payment.Status.PENDING
    assert p1.transaction_id.startswith("txn_")

    # Initiating a second session supersedes p1 as FAILED before creating p2.
    mock_gateway.initiate_payment.side_effect = SSLCommerzAPIError("Timeout")
    with patch("events.services.payments.SSLCommerzService.create", return_value=mock_gateway):
        fail_resp = client.post(reverse("initiate-payment", kwargs={"pk": paid_event.pk}))
    assert fail_resp.status_code == 302
    p1.refresh_from_db()
    assert p1.status == Payment.Status.FAILED
    assert Payment.objects.filter(status=Payment.Status.FAILED).count() == 2


@pytest.mark.django_db
def test_payment_success_and_ipn_enforce_signature_and_idempotency(
    client: Client,
    participant_user: User,
    paid_event: Event,
    settings: Any,
    django_capture_on_commit_callbacks: Callable[..., AbstractContextManager[Any]],
) -> None:
    settings.SSLCOMMERZ_STORE_ID = "store_1"
    settings.SSLCOMMERZ_STORE_PASS = "pass_1"
    payment = Payment.objects.create(
        user=participant_user,
        event=paid_event,
        amount=Decimal("500.00"),
        currency="BDT",
        transaction_id="txn_idempotent_1",
        status=Payment.Status.PENDING,
    )

    mock_gateway = MagicMock()
    mock_gateway.verify_ipn.return_value = True
    mock_gateway.validate_transaction.return_value = ValidationResponse(
        status="VALIDATED",
        data={
            "tran_id": payment.transaction_id,
            "amount": "500.00",
            "currency": "BDT",
        },
    )

    with (
        patch("events.services.payments.SSLCommerzService.create", return_value=mock_gateway),
        django_capture_on_commit_callbacks(execute=True),
    ):
        # Unsigned IPN without verify_sign/verify_key must be rejected cleanly.
        unsigned_ipn = client.post(
            reverse("payment-ipn"),
            {"tran_id": payment.transaction_id, "val_id": "val_abc"},
        )
        assert unsigned_ipn.status_code == 400

        success_resp = client.post(
            reverse("payment-success"),
            {"tran_id": payment.transaction_id, "val_id": "val_abc"},
        )
        landing_resp = client.get(success_resp.headers["Location"])
        signed_ipn = client.post(
            reverse("payment-ipn"),
            {
                "tran_id": payment.transaction_id,
                "val_id": "val_abc",
                "verify_key": "tran_id",
                "verify_sign": "valid_sig",
            },
        )

    assert success_resp.status_code == 302
    assert success_resp.headers["Location"] == f"{reverse('payment-success')}?event={paid_event.pk}"
    assert landing_resp.status_code == 200
    assert reverse("dashboard-redirect") in landing_resp.content.decode()
    assert client.get(reverse("payment-success")).status_code == 302
    assert signed_ipn.status_code == 200
    assert signed_ipn.content.decode() == "IPN Processed"

    payment.refresh_from_db()
    paid_event.refresh_from_db()
    assert payment.status == Payment.Status.VALID
    assert payment.gateway_val_id == "val_abc"
    assert paid_event.tickets_sold == 1
    assert paid_event.participants.filter(pk=participant_user.pk).exists()
    assert len(mail.outbox) == 1
    assert payment.transaction_id in mail.outbox[0].body


@pytest.mark.django_db
def test_payment_validation_edge_branches_and_tampering(
    client: Client,
    participant_user: User,
    paid_event: Event,
    settings: Any,
) -> None:
    service = PaymentService()
    assert service.validate_callback({}).success is False
    assert service.validate_callback({"tran_id": "missing", "val_id": "v1"}).success is False

    payment = Payment.objects.create(
        user=participant_user,
        event=paid_event,
        amount=Decimal("500.00"),
        currency="BDT",
        transaction_id="txn_unconfigured",
        status=Payment.Status.PENDING,
    )
    settings.SSLCOMMERZ_STORE_ID = ""
    settings.SSLCOMMERZ_STORE_PASS = ""
    assert (
        service.validate_callback({"tran_id": payment.transaction_id, "val_id": "v1"}).error
        == "Payment gateway unavailable."
    )

    settings.SSLCOMMERZ_STORE_ID = "store_1"
    settings.SSLCOMMERZ_STORE_PASS = "pass_1"
    mock_gateway = MagicMock()
    mock_gateway.verify_ipn.return_value = True
    mock_gateway.validate_transaction.return_value = ValidationResponse(
        status="VALIDATED",
        data={
            "tran_id": payment.transaction_id,
            "amount": "not_a_decimal",
            "currency": "BDT",
        },
    )

    with patch("events.services.payments.SSLCommerzService.create", return_value=mock_gateway):
        bad_decimal = client.post(
            reverse("payment-success"),
            {"tran_id": payment.transaction_id, "val_id": "val_bad_dec"},
        )
    assert bad_decimal.status_code == 302
    payment.refresh_from_db()
    assert payment.status == Payment.Status.FAILED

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
            reverse("payment-ipn"),
            {
                "tran_id": p2.transaction_id,
                "val_id": "val_sig",
                "verify_key": "tran_id",
                "verify_sign": "bogus",
            },
        )
    assert sig_resp.status_code == 400


@pytest.mark.django_db
def test_payment_fail_requires_owner_or_signature_and_never_overwrites_valid(
    client: Client,
    participant_user: User,
    organizer_user: User,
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

    # Unauthenticated anonymous request cannot fail another user's pending payment.
    assert (
        client.get(
            f"{reverse('payment-fail')}?tran_id={pending_payment.transaction_id}"
        ).status_code
        == 200
    )
    pending_payment.refresh_from_db()
    assert pending_payment.status == Payment.Status.PENDING

    # Another logged-in user cannot fail participant_user's payment either.
    client.force_login(organizer_user)
    other_fail = client.post(reverse("payment-fail"), {"tran_id": pending_payment.transaction_id})
    assert other_fail.status_code == 302
    assert client.get(other_fail.headers["Location"]).status_code == 200
    pending_payment.refresh_from_db()
    assert pending_payment.status == Payment.Status.PENDING

    # Cross-site POST without session cookie redirects with tran_id; top-level GET with owner
    # session marks their own pending payment FAILED (never overwriting valid).
    anon_client = Client()
    prg_fail = anon_client.post(
        reverse("payment-fail"), {"tran_id": pending_payment.transaction_id}
    )
    assert prg_fail.status_code == 302
    assert f"tran_id={pending_payment.transaction_id}" in prg_fail.headers["Location"]

    client.force_login(participant_user)
    valid_fail = client.post(reverse("payment-fail"), {"tran_id": valid_payment.transaction_id})
    assert valid_fail.status_code == 302
    assert client.get(prg_fail.headers["Location"]).status_code == 200
    valid_payment.refresh_from_db()
    pending_payment.refresh_from_db()
    assert valid_payment.status == Payment.Status.VALID
    assert pending_payment.status == Payment.Status.FAILED


@pytest.mark.django_db
def test_checkout_and_payment_block_free_past_and_existing_owners(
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
    past_paid = baker.make(
        Event,
        organizer=organizer_user,
        date=timezone.localdate() - timedelta(days=2),
        ticket_price=Decimal("100.00"),
        status=Event.Status.PUBLISHED,
    )
    client.force_login(participant_user)
    assert client.get(reverse("event-checkout", kwargs={"pk": free_event.pk})).status_code == 404
    assert client.get(reverse("event-checkout", kwargs={"pk": past_paid.pk})).status_code == 404

    pay_past = client.post(reverse("initiate-payment", kwargs={"pk": past_paid.pk}))
    assert pay_past.status_code == 302
    assert Payment.objects.filter(event=past_paid).count() == 0

    paid_event.participants.add(participant_user)
    resp = client.get(reverse("event-checkout", kwargs={"pk": paid_event.pk}))
    assert resp.status_code == 302
    assert resp.headers["Location"] == reverse("events-detail", kwargs={"pk": paid_event.pk})
