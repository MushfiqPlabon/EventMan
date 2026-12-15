"""Tests for RBAC boundaries, Category ownership, role memoization, error views, and allauth."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.test import Client
from django.urls import reverse
from model_bakery import baker

from events.models import Category, Event
from events.permissions import RoleService, UserRole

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
def test_role_service_memoization_and_require_user(
    admin_user: User,
    organizer_user: User,
    participant_user: User,
) -> None:
    assert RoleService.dashboard_url_name(admin_user) == "admin-dashboard"
    assert RoleService.dashboard_url_name(organizer_user) == "organizer-dashboard"
    assert RoleService.dashboard_url_name(participant_user) == "participant-dashboard"

    assert RoleService.is_organizer(organizer_user) is True
    assert RoleService.is_organizer(organizer_user) is True
    RoleService.assign_role(organizer_user, UserRole.PARTICIPANT)
    assert RoleService.is_organizer(organizer_user) is False

    with pytest.raises(PermissionDenied):
        RoleService.require_user(AnonymousUser())


@pytest.mark.django_db
def test_participant_forbidden_from_admin_and_organizer_routes(
    client: Client,
    participant_user: User,
) -> None:
    client.force_login(participant_user)
    protected_urls = [
        reverse("admin-dashboard"),
        f"{reverse('admin-dashboard')}?partial=admin_stats",
        f"{reverse('admin-dashboard')}?partial=admin_payments",
        reverse("organizer-dashboard"),
        reverse("events-create"),
        reverse("categories-create"),
        reverse("participant-list"),
    ]
    for url in protected_urls:
        headers = {"HTTP_HX_REQUEST": "true"} if "partial=" in url else {}
        response = client.get(url, **headers)  # type: ignore[arg-type]
        assert response.status_code == 403, f"Expected 403 for {url}, got {response.status_code}"


@pytest.mark.django_db
def test_organizer_cannot_access_admin_or_edit_other_organizer_event_or_category(
    client: Client,
    organizer_user: User,
    other_organizer_user: User,
    admin_user: User,
) -> None:
    other_event = baker.make(Event, organizer=other_organizer_user, status=Event.Status.PUBLISHED)
    other_cat = baker.make(Category, name="OtherOwned", owner=other_organizer_user)
    unowned_cat = baker.make(Category, name="SystemGlobal", owner=None)
    own_cat = baker.make(Category, name="OwnCat", owner=organizer_user)

    client.force_login(organizer_user)
    assert client.get(reverse("admin-dashboard")).status_code == 403
    assert client.get(reverse("events-update", kwargs={"pk": other_event.pk})).status_code == 403
    assert client.post(reverse("events-delete", kwargs={"pk": other_event.pk})).status_code == 403

    assert client.get(reverse("categories-update", kwargs={"pk": other_cat.pk})).status_code == 403
    assert (
        client.post(reverse("categories-delete", kwargs={"pk": other_cat.pk})).status_code == 403
    )
    assert (
        client.get(reverse("categories-update", kwargs={"pk": unowned_cat.pk})).status_code == 403
    )
    assert (
        client.post(reverse("categories-delete", kwargs={"pk": unowned_cat.pk})).status_code == 403
    )

    cat_list_html = client.get(reverse("categories-list")).content.decode()
    assert reverse("categories-update", kwargs={"pk": own_cat.pk}) in cat_list_html
    assert reverse("categories-update", kwargs={"pk": other_cat.pk}) not in cat_list_html
    assert reverse("categories-update", kwargs={"pk": unowned_cat.pk}) not in cat_list_html

    client.force_login(admin_user)
    assert (
        client.get(reverse("categories-update", kwargs={"pk": unowned_cat.pk})).status_code == 200
    )


@pytest.mark.django_db
def test_admin_edit_preserves_original_organizer(
    client: Client,
    admin_user: User,
    organizer_user: User,
) -> None:
    category = baker.make(Category, name="Tech", owner=organizer_user)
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
def test_organizer_participant_list_and_dashboard_redirect(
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
    redirect_resp = client.get(reverse("dashboard-redirect"))
    assert redirect_resp.status_code == 302
    assert redirect_resp.headers["Location"] == reverse("organizer-dashboard")

    response = client.get(reverse("participant-list"))
    assert response.status_code == 200
    body = response.content.decode()
    assert "own_attendee" in body
    assert "other_attendee" not in body


@pytest.mark.django_db
def test_styled_error_views_and_allauth_layouts(client: Client, participant_user: User) -> None:
    from django.test import RequestFactory

    from events.views.errors import (
        bad_request_view,
        page_not_found_view,
        permission_denied_view,
        server_error_view,
    )

    rf = RequestFactory()
    for handler, code in (
        (bad_request_view, 400),
        (permission_denied_view, 403),
        (page_not_found_view, 404),
        (server_error_view, 500),
    ):
        req = rf.get("/")
        req.user = participant_user
        resp = handler(req)
        assert resp.status_code == code
        body = resp.content.decode()
        assert "EventMan" in body
        assert str(code) in body

    signup_resp = client.get(reverse("account_signup"))
    assert signup_resp.status_code == 200
    signup_html = signup_resp.content.decode()
    assert 'id="themeMenuTrigger"' in signup_html
    assert 'name="role"' in signup_html

    reset_resp = client.get(reverse("account_reset_password"))
    assert reset_resp.status_code == 200
    assert 'id="themeMenuTrigger"' in reset_resp.content.decode()

    client.force_login(participant_user)
    change_resp = client.get(reverse("account_change_password"))
    assert change_resp.status_code == 200
    assert 'id="themeMenuTrigger"' in change_resp.content.decode()
    assert 'id="themeMenuTrigger"' in client.get(reverse("account_logout")).content.decode()
