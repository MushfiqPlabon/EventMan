"""Tests for RBAC boundaries, self-service role signup, and privilege isolation."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from model_bakery import baker

from events.models import Category, Event
from events.permissions import UserRole

if TYPE_CHECKING:
    from django.contrib.auth.models import User


@pytest.mark.django_db
@pytest.mark.parametrize("selected_role", [UserRole.PARTICIPANT.value, UserRole.ORGANIZER.value])
def test_self_service_role_signup(client: Client, selected_role: str) -> None:
    response = client.post(
        reverse("account_signup"),
        {
            "username": f"user_{selected_role.lower()}",
            "email": f"{selected_role.lower()}@example.com",
            "password1": "Str0ng!Pass#2026",
            "password2": "Str0ng!Pass#2026",
            "role": selected_role,
        },
    )
    assert response.status_code == 302
    user = get_user_model().objects.get(username=f"user_{selected_role.lower()}")
    assert user.groups.filter(name=selected_role).exists()
    assert user.is_superuser is False


@pytest.mark.django_db
def test_signup_rejects_admin_role_escalation(client: Client) -> None:
    response = client.post(
        reverse("account_signup"),
        {
            "username": "escalator",
            "email": "escalator@example.com",
            "password1": "Str0ng!Pass#2026",
            "password2": "Str0ng!Pass#2026",
            "role": "Admin",
        },
    )
    assert response.status_code == 200
    assert not get_user_model().objects.filter(username="escalator").exists()


@pytest.mark.django_db
def test_participant_forbidden_from_admin_and_organizer_routes(
    client: Client,
    participant_user: User,
) -> None:
    client.force_login(participant_user)
    protected_urls = [
        reverse("admin_dashboard"),
        f"{reverse('admin_dashboard')}?partial=admin_stats",
        f"{reverse('admin_dashboard')}?partial=admin_payments",
        reverse("organizer_dashboard"),
        reverse("events-create"),
        reverse("categories-create"),
        reverse("participant_list"),
    ]
    for url in protected_urls:
        headers = {"HTTP_HX_REQUEST": "true"} if "partial=" in url else {}
        response = client.get(url, **headers)  # type: ignore[arg-type]
        assert response.status_code == 403, f"Expected 403 for {url}, got {response.status_code}"


@pytest.mark.django_db
def test_organizer_cannot_access_admin_or_edit_other_organizer_event(
    client: Client,
    organizer_user: User,
    other_organizer_user: User,
) -> None:
    other_event = baker.make(Event, organizer=other_organizer_user, status=Event.Status.PUBLISHED)
    client.force_login(organizer_user)

    assert client.get(reverse("admin_dashboard")).status_code == 403
    assert client.get(reverse("events-update", kwargs={"pk": other_event.pk})).status_code == 403
    assert client.post(reverse("events-delete", kwargs={"pk": other_event.pk})).status_code == 403


@pytest.mark.django_db
def test_admin_edit_preserves_original_organizer(
    client: Client,
    admin_user: User,
    organizer_user: User,
) -> None:
    category = baker.make(Category, name="Tech")
    event = baker.make(
        Event,
        name="Original Title",
        organizer=organizer_user,
        category=category,
        status=Event.Status.PUBLISHED,
    )
    client.force_login(admin_user)
    response = client.post(
        reverse("events-update", kwargs={"pk": event.pk}),
        {
            "name": "Updated Title",
            "description": event.description,
            "date": event.date.isoformat(),
            "time": event.time.strftime("%H:%M"),
            "location": event.location,
            "category": str(category.pk),
            "ticket_price": "0.00",
            "status": Event.Status.PUBLISHED,
        },
    )
    assert response.status_code == 302
    event.refresh_from_db()
    assert event.name == "Updated Title"
    assert event.organizer == organizer_user


@pytest.mark.django_db
def test_organizer_participant_list_is_scoped_to_own_events(
    client: Client,
    organizer_user: User,
    other_organizer_user: User,
) -> None:
    user_model = get_user_model()
    own_attendee = baker.make(user_model, username="own_attendee")
    other_attendee = baker.make(user_model, username="other_attendee")

    own_event = baker.make(Event, organizer=organizer_user, status=Event.Status.PUBLISHED)
    other_event = baker.make(Event, organizer=other_organizer_user, status=Event.Status.PUBLISHED)
    own_event.participants.add(own_attendee)
    other_event.participants.add(other_attendee)

    client.force_login(organizer_user)
    response = client.get(reverse("participant_list"))
    assert response.status_code == 200
    body = response.content.decode()
    assert "own_attendee" in body
    assert "other_attendee" not in body
