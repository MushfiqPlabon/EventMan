"""Tests for public routes, dashboards, sorting, rate limiting, CSP, and profile updates."""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path
from smtplib import SMTPException
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from allauth.account.models import EmailAddress
from django.core import mail
from django.test import Client, override_settings
from django.urls import reverse
from health_check.exceptions import ServiceUnavailable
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
        "health-check",
        "account_login",
        "account_signup",
    ],
)
def test_public_pages_render_cleanly(client: Client, url_name: str) -> None:
    response = client.get(reverse(url_name))
    assert response.status_code == 200


@pytest.mark.django_db
def test_health_check_reports_healthy_and_500_on_service_failure(client: Client) -> None:
    ok_resp = client.get(f"{reverse('health-check')}?format=json")
    assert ok_resp.status_code == 200

    with patch(
        "health_check.checks.Database.run",
        side_effect=ServiceUnavailable("Database unavailable"),
    ):
        err_resp = client.get(f"{reverse('health-check')}?format=json")
    assert err_resp.status_code == 500


@pytest.mark.django_db
def test_home_htmx_live_stats_retains_polling_without_global_indicator(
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
    assert "#global-progress-bar" not in body
    assert "every " in body


@pytest.mark.django_db
def test_dashboards_render_full_and_lazy_htmx_partials_preserving_sort(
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
    admin_resp = client.get(reverse("admin-dashboard"))
    assert admin_resp.status_code == 200
    assert "txn_dash_1" in admin_resp.content.decode()

    sorted_payments = client.get(
        f"{reverse('admin-dashboard')}?partial=admin_payments&sort=-amount",
        HTTP_HX_REQUEST="true",
    )
    assert sorted_payments.status_code == 200
    assert "stats" not in (sorted_payments.context or {})
    assert "sort=-amount" in sorted_payments.content.decode()

    stats_only = client.get(
        f"{reverse('admin-dashboard')}?partial=admin_stats",
        HTTP_HX_REQUEST="true",
    )
    assert stats_only.status_code == 200
    assert "payments_table" not in (stats_only.context or {})

    client.force_login(organizer_user)
    org_resp = client.get(reverse("organizer-dashboard"))
    assert org_resp.status_code == 200
    assert "Edit" in org_resp.content.decode()
    org_partial = client.get(
        f"{reverse('organizer-dashboard')}?partial=organizer_events&sort=name",
        HTTP_HX_REQUEST="true",
    )
    assert org_partial.status_code == 200
    assert "sort=name" in org_partial.content.decode()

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
    part_resp = client.get(reverse("participant-dashboard"))
    assert part_resp.status_code == 200
    assert "txn_dash_1" in part_resp.content.decode()
    assert (
        client.get(
            f"{reverse('participant-dashboard')}?partial=participant_payments",
            HTTP_HX_REQUEST="true",
        ).status_code
        == 200
    )


@pytest.mark.django_db
def test_profile_update_validates_duplicate_email_and_syncs_allauth(
    client: Client,
    participant_user: User,
    organizer_user: User,
) -> None:
    client.force_login(participant_user)
    assert client.get(reverse("profile")).status_code == 200

    dup_resp = client.post(
        reverse("profile-update"),
        {
            "first_name": "Charlie",
            "last_name": "Dup",
            "email": organizer_user.email,
            "phone_number": "01711111111",
            "bio": "Dup test",
        },
    )
    assert dup_resp.status_code == 200
    assert "already registered" in dup_resp.content.decode()

    response = client.post(
        reverse("profile-update"),
        {
            "first_name": "Charlie",
            "last_name": "Updated",
            "email": "new-charlie@example.com",
            "phone_number": "+8801711111111",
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
def test_contact_form_sanitizes_headers_handles_task_failure_and_category_owner(
    client: Client,
    organizer_user: User,
) -> None:
    injected = client.post(
        reverse("contact"),
        {
            "name": "Mallory\r\nBcc: victim@example.com",
            "email": "mallory@example.com",
            "subject": "Line\nBreak",
            "message": "Header injection attempt",
        },
    )
    assert injected.status_code == 200
    assert len(mail.outbox) == 0

    with patch("django.core.mail.EmailMessage.send", side_effect=SMTPException("SMTP down")):
        smtp_fail = client.post(
            reverse("contact"),
            {
                "name": "Ada Lovelace",
                "email": "ada@example.com",
                "subject": "Support",
                "message": "Need help",
            },
        )
    assert smtp_fail.status_code == 200
    assert "Unable to deliver message at this time." in smtp_fail.content.decode()

    contact_resp = client.post(
        reverse("contact"),
        {
            "name": "Ada Lovelace",
            "email": "ada@example.com",
            "subject": "Partnership",
            "message": "Interested in coordinating an engineering conference.",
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
    cat = Category.objects.get(name="Science")
    assert cat.owner == organizer_user


@pytest.mark.django_db
def test_ratelimit_enforces_http_429_for_browser_and_htmx(
    client: Client,
    organizer_user: User,
    participant_user: User,
) -> None:
    free_event = baker.make(
        Event,
        name="Rate Limited Night",
        organizer=organizer_user,
        ticket_price=Decimal("0.00"),
        status=Event.Status.PUBLISHED,
    )

    with override_settings(RATELIMIT_ENABLE=True, RATELIMIT_CONTACT="1/m", RATELIMIT_RSVP="1/m"):
        r1 = client.post(
            reverse("contact"),
            {
                "name": "User One",
                "email": "one@example.com",
                "subject": "First",
                "message": "Allowed message",
            },
        )
        r2 = client.post(
            reverse("contact"),
            {
                "name": "User Two",
                "email": "two@example.com",
                "subject": "Second",
                "message": "Blocked message",
            },
        )
        assert r1.status_code == 302
        assert r2.status_code == 429
        assert "Rate Limit Exceeded" in r2.content.decode()

        client.force_login(participant_user)
        h1 = client.post(
            reverse("rsvp-toggle", kwargs={"pk": free_event.pk}),
            HTTP_HX_REQUEST="true",
        )
        h2 = client.post(
            reverse("rsvp-toggle", kwargs={"pk": free_event.pk}),
            HTTP_HX_REQUEST="true",
        )
        assert h1.status_code == 200
        assert h2.status_code == 429
        assert "rate limit exceeded" in h2.content.decode().lower()


@pytest.mark.django_db
def test_production_csp_header_omits_unsafe_inline_style(client: Client, settings: Any) -> None:
    from django.utils.csp import CSP

    settings.SECURE_CSP = {
        **settings.SECURE_CSP,
        "style-src": [CSP.SELF],
    }
    response = client.get(reverse("home"))
    csp_header = response.headers.get("Content-Security-Policy", "")
    assert "style-src 'self'" in csp_header
    assert "'unsafe-inline'" not in csp_header


@pytest.mark.django_db
def test_templates_have_no_emojis_and_signup_renders_valid_help_markup(client: Client) -> None:
    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    for tmpl in (Path(__file__).resolve().parents[2] / "templates").rglob("*.html"):
        assert not emoji_re.search(tmpl.read_text(encoding="utf-8")), str(tmpl)

    signup_html = client.get(reverse("account_signup")).content.decode()
    assert '<p class="text-xs text-muted-foreground"><ul' not in signup_html
    assert 'href="#main-content"' in signup_html


@pytest.mark.django_db
def test_ui_accessibility_csp_and_built_font_assets(
    client: Client,
    admin_user: User,
    organizer_user: User,
    participant_user: User,
) -> None:
    events_html = client.get(reverse("events-list")).content.decode()
    assert 'aria-current="page"' in events_html
    assert "date_filter=upcoming" in events_html
    assert "partial=" not in events_html

    invalid_contact = client.post(
        reverse("contact"),
        {"name": "", "email": "bad-email", "subject": "", "message": ""},
    ).content.decode()
    assert 'aria-invalid="true"' in invalid_contact
    assert 'aria-describedby="id_name_error"' in invalid_contact
    assert 'id="id_name_error"' in invalid_contact

    baker.make(Event, organizer=organizer_user, status=Event.Status.PUBLISHED)
    home_html = client.get(reverse("home")).content.decode()
    assert "data-live-poll-toggle" in home_html
    assert 'id="themeMenuTrigger"' in home_html
    assert 'id="theme-menu"' in home_html
    assert 'data-theme-choice="neon"' in home_html

    client.force_login(admin_user)
    sorted_admin = client.get(
        f"{reverse('admin-dashboard')}?partial=admin_payments&sort=-amount",
        HTTP_HX_REQUEST="true",
    ).content.decode()
    assert 'aria-sort="descending"' in sorted_admin
    assert 'tabindex="0" role="region"' in sorted_admin
    assert "data-live-poll-toggle" in client.get(reverse("admin-dashboard")).content.decode()

    client.force_login(organizer_user)
    assert "data-live-poll-toggle" in client.get(reverse("organizer-dashboard")).content.decode()

    client.force_login(participant_user)
    assert (
        "data-live-poll-toggle"
        in client.get(reverse("participant-dashboard")).content.decode()
    )

    client.logout()
    for url_name in (
        "home",
        "events-list",
        "categories-list",
        "contact",
        "account_login",
        "account_signup",
    ):
        body = client.get(reverse(url_name)).content.decode()
        assert "style=" not in body, url_name

    templates_dir = Path(__file__).resolve().parents[2] / "templates"
    forbidden_palette = re.compile(r"\b(?:bg|text)-(?:emerald|red|amber|slate)-")
    for tmpl in templates_dir.rglob("*.html"):
        if "emails" in tmpl.parts:
            continue
        assert not forbidden_palette.search(tmpl.read_text(encoding="utf-8")), str(tmpl)

    dist_dir = Path(__file__).resolve().parents[2] / "static" / "dist"
    assert (dist_dir / "fonts" / "bricolage-grotesque-latin.woff2").is_file()
    assert (dist_dir / "fonts" / "public-sans-latin.woff2").is_file()
    assert (dist_dir / "fonts" / "electrolize-latin.woff2").is_file()
    css_text = (dist_dir / "output.css").read_text(encoding="utf-8")
    assert "./fonts/bricolage-grotesque-latin.woff2" in css_text
    assert "./fonts/public-sans-latin.woff2" in css_text
    assert "./fonts/electrolize-latin.woff2" in css_text
    assert "prefers-reduced-transparency" in css_text
