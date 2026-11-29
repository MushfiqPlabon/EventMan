"""Tests for public routes, dashboards, HTMX partials, profile updates, and static pages."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

import pytest
from allauth.account.models import EmailAddress
from django.core import mail
from django.test import Client
from django.urls import reverse
from model_bakery import baker

from events.models import Category, Event, Payment

if TYPE_CHECKING:
    from django.contrib.auth.models import User


@pytest.mark.django_db
@pytest.mark.parametrize(
    "url_name",
    [
        "home",
        "events-list",
        "categories-list",
        "contact",
        "about",
        "features",
        "security",
        "privacy",
        "terms",
        "health_check",
        "account_login",
        "account_signup",
    ],
)
def test_public_pages_render_cleanly(client: Client, url_name: str) -> None:
    response = client.get(reverse(url_name))
    assert response.status_code == 200


@pytest.mark.django_db
def test_home_htmx_live_stats_retains_polling_attributes(
    client: Client,
    organizer_user: User,
) -> None:
    baker.make(Event, organizer=organizer_user, tickets_sold=4, status=Event.Status.PUBLISHED)
    response = client.get(
        f"{reverse('home')}?partial=live_stats",
        HTTP_HX_REQUEST="true",
    )
    assert response.status_code == 200
    body = response.content.decode()
    assert 'id="live-stats-panel"' in body
    assert 'hx-swap="outerHTML"' in body
    assert "every " in body


@pytest.mark.django_db
def test_dashboards_render_full_and_htmx_partials(
    client: Client,
    admin_user: User,
    organizer_user: User,
    participant_user: User,
) -> None:
    event = baker.make(
        Event,
        organizer=organizer_user,
        ticket_price=Decimal("40.00"),
        tickets_sold=2,
        status=Event.Status.PUBLISHED,
    )
    event.participants.add(participant_user)
    Payment.objects.create(
        user=participant_user,
        event=event,
        amount=Decimal("40.00"),
        currency="BDT",
        transaction_id="txn_dash_1",
        status=Payment.Status.VALID,
    )

    client.force_login(admin_user)
    admin_resp = client.get(reverse("admin_dashboard"))
    assert admin_resp.status_code == 200
    assert "txn_dash_1" in admin_resp.content.decode()
    assert (
        client.get(
            f"{reverse('admin_dashboard')}?partial=admin_payments",
            HTTP_HX_REQUEST="true",
        ).status_code
        == 200
    )

    client.force_login(organizer_user)
    org_resp = client.get(reverse("organizer_dashboard"))
    assert org_resp.status_code == 200
    assert "Edit" in org_resp.content.decode()
    assert (
        client.get(
            f"{reverse('organizer_dashboard')}?partial=organizer_events",
            HTTP_HX_REQUEST="true",
        ).status_code
        == 200
    )
    create_ev = client.post(
        reverse("events-create"),
        {
            "name": "Neapolitan Conf",
            "description": "Created via CRUDView",
            "date": "2027-05-01",
            "time": "10:00",
            "location": "Main Hall",
            "ticket_price": "0.00",
            "status": Event.Status.PUBLISHED,
        },
        follow=True,
    )
    assert create_ev.status_code == 200
    assert "Neapolitan Conf" in create_ev.content.decode()

    client.force_login(participant_user)
    part_resp = client.get(reverse("participant_dashboard"))
    assert part_resp.status_code == 200
    assert "txn_dash_1" in part_resp.content.decode()
    assert (
        client.get(
            f"{reverse('participant_dashboard')}?partial=participant_payments",
            HTTP_HX_REQUEST="true",
        ).status_code
        == 200
    )


@pytest.mark.django_db
def test_profile_update_syncs_allauth_email_and_password_change_page_loads(
    client: Client,
    participant_user: User,
) -> None:
    client.force_login(participant_user)
    assert client.get(reverse("profile")).status_code == 200
    assert client.get(reverse("account_change_password")).status_code == 200

    response = client.post(
        reverse("profile_update"),
        {
            "first_name": "Charlie",
            "last_name": "Updated",
            "email": "new-charlie@example.com",
            "phone_number": "01711111111",
            "bio": "Event enthusiast",
        },
        follow=True,
    )
    assert response.status_code == 200
    participant_user.refresh_from_db()
    assert participant_user.email == "new-charlie@example.com"
    assert EmailAddress.objects.filter(
        user=participant_user,
        email="new-charlie@example.com",
        primary=True,
    ).exists()


@pytest.mark.django_db
def test_contact_form_sends_email_and_category_crud(
    client: Client,
    organizer_user: User,
) -> None:
    contact_resp = client.post(
        reverse("contact"),
        {
            "name": "Ada Lovelace",
            "email": "ada@example.com",
            "subject": "Partnership",
            "message": "Interested in hosting an engineering conference.",
        },
        follow=True,
    )
    assert contact_resp.status_code == 200
    assert len(mail.outbox) == 1

    client.force_login(organizer_user)
    create_resp = client.post(
        reverse("categories-create"),
        {"name": "Science", "description": "STEM gatherings"},
        follow=True,
    )
    assert create_resp.status_code == 200
    assert Category.objects.filter(name="Science").exists()
