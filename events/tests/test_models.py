"""Tests for domain models, SQL constraints, validators, search, and profile provisioning."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import date, time, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.utils import timezone
from model_bakery import baker

from events.models import Category, Event, MaxFileSizeValidator, Payment, Profile

if TYPE_CHECKING:
    from django.contrib.auth.models import User


@pytest.mark.django_db
def test_category_creation_ownership_and_uniqueness(organizer_user: User) -> None:
    cat = baker.make(Category, name="Workshops", owner=organizer_user)
    assert str(cat) == "Workshops"
    assert cat.owner == organizer_user
    with pytest.raises(IntegrityError):
        Category.objects.create(name="Workshops")


@pytest.mark.django_db
def test_event_properties_and_db_constraints(organizer_user: User) -> None:
    today = timezone.localdate()
    free_event = baker.make(
        Event,
        organizer=organizer_user,
        date=today + timedelta(days=2),
        time=time(14, 0),
        ticket_price=Decimal("0.00"),
        status=Event.Status.PUBLISHED,
    )
    assert free_event.is_free is True
    assert free_event.is_upcoming is True
    assert free_event.is_past is False

    bad_event = Event(
        name="Invalid Price",
        description="Negative price test",
        date=today,
        time=time(10, 0),
        location="Hall A",
        ticket_price=Decimal("-1.00"),
    )
    with pytest.raises(ValidationError):
        bad_event.full_clean()
    with pytest.raises(IntegrityError), transaction.atomic():
        bad_event.save()


@pytest.mark.django_db
def test_max_file_size_validator_enforces_env_limit(settings: Any) -> None:
    settings.MAX_UPLOAD_IMAGE_BYTES = 8
    validator = MaxFileSizeValidator()
    assert validator == MaxFileSizeValidator()
    validator(None)

    small = SimpleUploadedFile("small.jpg", b"1234", content_type="image/jpeg")
    validator(small)  # type: ignore[arg-type]

    oversized = SimpleUploadedFile("large.jpg", b"1234567890", content_type="image/jpeg")
    with pytest.raises(ValidationError, match="exceeds the maximum permitted limit"):
        validator(oversized)  # type: ignore[arg-type]


@pytest.mark.django_db
def test_event_queryset_filters_and_sql_aggregation(organizer_user: User) -> None:
    today = timezone.localdate()
    tech = baker.make(Category, name="Tech")
    music = baker.make(Category, name="Music")

    e1 = baker.make(
        Event,
        name="Python Summit",
        location="Dhaka",
        category=tech,
        organizer=organizer_user,
        date=today + timedelta(days=5),
        ticket_price=Decimal("100.00"),
        tickets_sold=3,
        status=Event.Status.PUBLISHED,
    )
    e2 = baker.make(
        Event,
        name="Acoustic Night",
        location="Sylhet",
        category=music,
        organizer=organizer_user,
        date=today - timedelta(days=2),
        ticket_price=Decimal("50.00"),
        tickets_sold=2,
        status=Event.Status.PUBLISHED,
    )
    baker.make(
        Event,
        name="Today Townhall",
        category=tech,
        organizer=organizer_user,
        date=today,
        status=Event.Status.PUBLISHED,
    )
    baker.make(
        Event,
        name="Hidden Draft",
        category=tech,
        organizer=organizer_user,
        date=today,
        status=Event.Status.DRAFT,
    )

    assert list(Event.objects.published().filtered(search="Python")) == [e1]
    assert list(Event.objects.published().filtered(category_id=str(music.pk))) == [e2]
    assert e1 in list(Event.objects.published().filtered(date_filter="upcoming"))
    assert list(Event.objects.published().filtered(date_filter="past")) == [e2]
    assert len(list(Event.objects.published().filtered(date_filter="today"))) == 1

    stats = Event.objects.published().aggregate_stats()
    assert stats["total_events"] == 3
    assert stats["total_tickets_sold"] == 5
    assert stats["total_revenue"] == Decimal("400.00")


@pytest.mark.django_db
def test_profile_created_once_and_not_resaved_on_login(
    django_assert_num_queries: Callable[[int], AbstractContextManager[Any]],
) -> None:
    from django.contrib.auth import get_user_model

    user_model = get_user_model()
    user = user_model.objects.create_user(username="fresh_user", email="fresh@test.local")
    assert Profile.objects.filter(user=user).count() == 1
    assert str(user.profile) == "fresh_user Profile"

    user.profile.bio = "Initial bio"
    user.profile.save()

    user.first_name = "Updated"
    with django_assert_num_queries(1):
        user.save(update_fields=["first_name"])


@pytest.mark.django_db
def test_payment_constraints_and_query_free_str(
    participant_user: User,
    organizer_user: User,
    django_assert_num_queries: Callable[[int], AbstractContextManager[Any]],
) -> None:
    event = baker.make(
        Event,
        name="Paid Conf",
        organizer=organizer_user,
        date=date(2027, 1, 10),
        time=time(9, 0),
        ticket_price=Decimal("250.00"),
    )
    payment = Payment.objects.create(
        user=participant_user,
        event=event,
        amount=Decimal("250.00"),
        transaction_id="txn_test_001",
        status=Payment.Status.VALID,
    )
    fetched = Payment.objects.get(pk=payment.pk)
    with django_assert_num_queries(0):
        assert "txn_test_001" in str(fetched)

    with pytest.raises(IntegrityError), transaction.atomic():
        Payment.objects.create(
            user=participant_user,
            event=event,
            amount=Decimal("0.00"),
            transaction_id="txn_zero_amount",
        )

    with pytest.raises(IntegrityError), transaction.atomic():
        Payment.objects.create(
            user=participant_user,
            event=event,
            amount=Decimal("250.00"),
            transaction_id="txn_duplicate_valid",
            status=Payment.Status.VALID,
        )
