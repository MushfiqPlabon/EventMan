"""Tests for domain models, query sets, validators, and user profile signal."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import date, time, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.utils import timezone
from model_bakery import baker

from events.models import Category, Event, Payment, Profile

if TYPE_CHECKING:
    from django.contrib.auth.models import User


@pytest.mark.django_db
def test_category_creation_and_uniqueness() -> None:
    cat = baker.make(Category, name="Workshops")
    assert str(cat) == "Workshops"
    with pytest.raises(IntegrityError):
        Category.objects.create(name="Workshops")


@pytest.mark.django_db
def test_event_properties_and_price_validation(organizer_user: User) -> None:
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
        name="Hidden Draft",
        category=tech,
        organizer=organizer_user,
        date=today,
        status=Event.Status.DRAFT,
    )

    assert list(Event.objects.published().filtered(search="Python")) == [e1]
    assert list(Event.objects.published().filtered(category_id=str(music.pk))) == [e2]
    assert list(Event.objects.published().filtered(date_filter="upcoming")) == [e1]
    assert list(Event.objects.published().filtered(date_filter="past")) == [e2]

    stats = Event.objects.published().aggregate_stats()
    assert stats["total_events"] == 2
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

    user.profile.bio = "Initial bio"
    user.profile.save()

    # Saving User (e.g. updating last_login) must NOT trigger a secondary Profile UPDATE.
    user.first_name = "Updated"
    with django_assert_num_queries(1):
        user.save(update_fields=["first_name"])


@pytest.mark.django_db
def test_payment_defaults_and_str(participant_user: User, organizer_user: User) -> None:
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
    )
    assert payment.status == Payment.Status.PENDING
    assert "txn_test_001" in str(payment)
