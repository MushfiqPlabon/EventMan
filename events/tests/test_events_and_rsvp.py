"""Tests for event visibility, filtering, pagination, bounded queries, and RSVP rules."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import time, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any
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
    settings: Any,
) -> None:
    settings.EVENTS_PER_PAGE = 2
    today = timezone.localdate()
    cat = baker.make(Category, name="Meetups", owner=organizer_user)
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
    assert "partial=" not in html1

    resp_page2 = client.get(
        reverse("events-list"),
        {"search": "Django", "category": str(cat.pk), "date_filter": "upcoming", "page": "2"},
        HTTP_HX_REQUEST="true",
    )
    assert "Django Meetup 2" in resp_page2.content.decode()


@pytest.mark.django_db
def test_event_detail_has_single_participant_count_id_and_bounded_queries(
    client: Client,
    organizer_user: User,
    participant_user: User,
    django_assert_num_queries: Callable[[int], AbstractContextManager[Any]],
) -> None:
    from django.contrib.auth import get_user_model

    user_model = get_user_model()
    free_event = baker.make(
        Event,
        name="Bounded Detail Event",
        organizer=organizer_user,
        date=timezone.localdate() + timedelta(days=2),
        time=time(16, 0),
        ticket_price=Decimal("0.00"),
        status=Event.Status.PUBLISHED,
    )
    attendees = [baker.make(user_model, username=f"att_{i}") for i in range(8)]
    free_event.participants.add(*attendees)

    client.force_login(participant_user)
    response = client.get(reverse("events-detail", kwargs={"pk": free_event.pk}))
    assert response.status_code == 200
    html = response.content.decode()
    assert html.count('id="participant-count"') == 1
    assert "hx-swap-oob" not in html
    assert "+3 more" in html

    # Adding 20 more attendees must keep query count identical (O(1) queries).
    more = [baker.make(user_model, username=f"extra_{i}") for i in range(20)]
    free_event.participants.add(*more)
    with django_assert_num_queries(7):
        bounded_resp = client.get(reverse("events-detail", kwargs={"pk": free_event.pk}))
    assert bounded_resp.status_code == 200
    assert bounded_resp.context["participant_count"] == 28


@pytest.mark.django_db
def test_free_rsvp_toggle_sends_email_and_blocks_past_and_paid_events(
    client: Client,
    organizer_user: User,
    participant_user: User,
    django_capture_on_commit_callbacks: Callable[..., AbstractContextManager[Any]],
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

    with django_capture_on_commit_callbacks(execute=True):
        add_resp = client.post(
            reverse("rsvp-toggle", kwargs={"pk": free_event.pk}),
            HTTP_HX_REQUEST="true",
        )
    assert add_resp.status_code == 200
    assert free_event.participants.filter(pk=participant_user.pk).exists()
    add_html = add_resp.content.decode()
    assert 'id="participant-count" hx-swap-oob="true">1</span>' in add_html
    assert 'hx-swap-oob="beforeend:#toast-container"' in add_html
    assert len(mail.outbox) == 1
    assert f"http://testserver/events/{free_event.pk}/" in mail.outbox[0].body

    # Non-HTMX cancel toggle redirects cleanly.
    remove_resp = client.post(reverse("rsvp-toggle", kwargs={"pk": free_event.pk}))
    assert remove_resp.status_code == 302
    assert not free_event.participants.filter(pk=participant_user.pk).exists()

    # Past event blocks RSVP.
    past_event = baker.make(
        Event,
        name="Past Free Meetup",
        organizer=organizer_user,
        date=today - timedelta(days=1),
        ticket_price=Decimal("0.00"),
        status=Event.Status.PUBLISHED,
    )
    past_resp = client.post(
        reverse("rsvp-toggle", kwargs={"pk": past_event.pk}),
        HTTP_HX_REQUEST="true",
    )
    assert past_resp.status_code == 400
    past_browser = client.post(reverse("rsvp-toggle", kwargs={"pk": past_event.pk}))
    assert past_browser.status_code == 302

    # Paid event blocks free RSVP.
    paid_event = baker.make(
        Event,
        name="Paid Gala",
        organizer=organizer_user,
        date=today + timedelta(days=4),
        ticket_price=Decimal("150.00"),
        status=Event.Status.PUBLISHED,
    )
    paid_resp = client.post(
        reverse("rsvp-toggle", kwargs={"pk": paid_event.pk}),
        HTTP_HX_REQUEST="true",
    )
    assert paid_resp.status_code == 400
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

    with patch("events.services.analytics.cache.add", side_effect=OSError("Redis down")):
        r3 = client.get(url)
    assert r3.status_code == 200
    assert r3.context["view_count"] == 0


@pytest.mark.django_db
def test_delete_views_emit_success_messages_for_owner(
    client: Client,
    organizer_user: User,
) -> None:
    category = baker.make(Category, name="TempCat", owner=organizer_user)
    event = baker.make(Event, name="TempEvent", organizer=organizer_user, category=category)
    client.force_login(organizer_user)

    ev_resp = client.post(reverse("events-delete", kwargs={"pk": event.pk}), follow=True)
    assert "Event deleted successfully." in ev_resp.content.decode()

    cat_resp = client.post(reverse("categories-delete", kwargs={"pk": category.pk}), follow=True)
    assert "Category deleted successfully." in cat_resp.content.decode()
