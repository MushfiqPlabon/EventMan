"""Tests for event visibility, filtering, pagination, view counts, and RSVP rules."""

from __future__ import annotations

import json
from datetime import time, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from django.core import mail
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from model_bakery import baker

from events.models import Category, Event

if TYPE_CHECKING:
    from django.contrib.auth.models import User


@pytest.mark.django_db
def test_draft_events_hidden_from_public_but_visible_to_owner(
    client: Client,
    organizer_user: User,
    participant_user: User,
) -> None:
    draft = baker.make(
        Event,
        name="Secret Draft Event",
        organizer=organizer_user,
        status=Event.Status.DRAFT,
    )
    list_response = client.get(reverse("events-list"))
    assert "Secret Draft Event" not in list_response.content.decode()

    client.force_login(participant_user)
    assert client.get(reverse("events-detail", kwargs={"pk": draft.pk})).status_code == 404

    client.force_login(organizer_user)
    assert client.get(reverse("events-detail", kwargs={"pk": draft.pk})).status_code == 200


@pytest.mark.django_db
def test_event_list_htmx_filtering_and_pagination(
    client: Client,
    organizer_user: User,
    settings: object,
) -> None:
    settings.EVENTS_PER_PAGE = 2  # type: ignore[attr-defined]
    today = timezone.localdate()
    cat = baker.make(Category, name="Meetups")
    for idx in range(3):
        baker.make(
            Event,
            name=f"Django Meetup {idx}",
            category=cat,
            organizer=organizer_user,
            date=today + timedelta(days=idx + 1),
            status=Event.Status.PUBLISHED,
        )

    resp_page1 = client.get(
        reverse("events-list"),
        {"search": "Django", "category": str(cat.pk), "date_filter": "upcoming"},
        HTTP_HX_REQUEST="true",
    )
    assert resp_page1.status_code == 200
    html1 = resp_page1.content.decode()
    assert "Django Meetup 0" in html1
    assert "Django Meetup 1" in html1
    assert "Django Meetup 2" not in html1
    assert "Page 1 of 2" in html1

    resp_page2 = client.get(
        reverse("events-list"),
        {"search": "Django", "category": str(cat.pk), "date_filter": "upcoming", "page": "2"},
        HTTP_HX_REQUEST="true",
    )
    assert "Django Meetup 2" in resp_page2.content.decode()


@pytest.mark.django_db
def test_free_rsvp_toggle_sends_email_with_valid_link_and_hx_trigger(
    client: Client,
    organizer_user: User,
    participant_user: User,
) -> None:
    today = timezone.localdate()
    free_event = baker.make(
        Event,
        name="Open Community Night",
        organizer=organizer_user,
        date=today + timedelta(days=3),
        time=time(18, 0),
        ticket_price=Decimal("0.00"),
        status=Event.Status.PUBLISHED,
    )
    client.force_login(participant_user)

    add_resp = client.post(
        reverse("rsvp_toggle", kwargs={"pk": free_event.pk}),
        HTTP_HX_REQUEST="true",
    )
    assert add_resp.status_code == 200
    assert free_event.participants.filter(pk=participant_user.pk).exists()
    add_html = add_resp.content.decode()
    assert 'id="participant-count" hx-swap-oob="true">1</span>' in add_html
    assert 'hx-swap-oob="beforeend:#toast-container"' in add_html
    triggers = json.loads(add_resp["HX-Trigger"])
    assert triggers["updateCount"] == 1
    assert len(mail.outbox) == 1
    assert f"http://testserver/events/{free_event.pk}/" in mail.outbox[0].body

    remove_resp = client.post(
        reverse("rsvp_toggle", kwargs={"pk": free_event.pk}),
        HTTP_HX_REQUEST="true",
    )
    assert remove_resp.status_code == 200
    assert not free_event.participants.filter(pk=participant_user.pk).exists()
    assert json.loads(remove_resp["HX-Trigger"])["updateCount"] == 0


@pytest.mark.django_db
def test_paid_event_blocks_free_rsvp_bypass(
    client: Client,
    organizer_user: User,
    participant_user: User,
) -> None:
    paid_event = baker.make(
        Event,
        name="Paid Gala",
        organizer=organizer_user,
        date=timezone.localdate() + timedelta(days=4),
        ticket_price=Decimal("150.00"),
        status=Event.Status.PUBLISHED,
    )
    client.force_login(participant_user)
    response = client.post(
        reverse("rsvp_toggle", kwargs={"pk": paid_event.pk}),
        HTTP_HX_REQUEST="true",
    )
    assert response.status_code == 400
    assert not paid_event.participants.filter(pk=participant_user.pk).exists()


@pytest.mark.django_db
def test_event_detail_view_counter_and_cache_degradation(
    client: Client,
    organizer_user: User,
) -> None:
    event = baker.make(
        Event,
        name="Tracked Event",
        organizer=organizer_user,
        date=timezone.localdate() + timedelta(days=1),
        status=Event.Status.PUBLISHED,
    )
    url = reverse("events-detail", kwargs={"pk": event.pk})
    r1 = client.get(url)
    r2 = client.get(url)
    assert r1.context["view_count"] == 1
    assert r2.context["view_count"] == 2
    assert "2 views" in r2.content.decode()

    with patch("events.services.analytics.cache.add", side_effect=RuntimeError("Redis down")):
        r3 = client.get(url)
    assert r3.status_code == 200
    assert r3.context["view_count"] == 0


@pytest.mark.django_db
def test_delete_views_emit_success_messages(
    client: Client,
    organizer_user: User,
) -> None:
    category = baker.make(Category, name="TempCat")
    event = baker.make(Event, name="TempEvent", organizer=organizer_user, category=category)
    client.force_login(organizer_user)

    ev_resp = client.post(reverse("events-delete", kwargs={"pk": event.pk}), follow=True)
    assert "Event deleted successfully." in ev_resp.content.decode()

    cat_resp = client.post(reverse("categories-delete", kwargs={"pk": category.pk}), follow=True)
    assert "Category deleted successfully." in cat_resp.content.decode()
