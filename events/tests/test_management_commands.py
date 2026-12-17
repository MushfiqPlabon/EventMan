"""Tests for the hardened populate_demo_data management command."""

from __future__ import annotations

from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from events.models import Category, Event, Payment

User = get_user_model()


@pytest.mark.django_db
def test_populate_demo_data_blocks_production_and_missing_passwords(settings: Any) -> None:
    settings.DEBUG = False
    with pytest.raises(CommandError, match="DEBUG=False"):
        call_command("populate_demo_data", "--skip-images")

    settings.DEBUG = True
    settings.DEMO_ADMIN_PASSWORD = ""
    settings.DEMO_ORGANIZER_PASSWORD = ""
    settings.DEMO_PARTICIPANT_PASSWORD = ""
    with pytest.raises(CommandError, match="Missing required demo password"):
        call_command("populate_demo_data", "--skip-images")


@pytest.mark.django_db
def test_populate_demo_data_creates_idempotent_records_and_owners(settings: Any) -> None:
    settings.DEBUG = True
    settings.DEMO_ADMIN_PASSWORD = "Adm1n!DemoPassword"
    settings.DEMO_ORGANIZER_PASSWORD = "Org4nizer!DemoPassword"
    settings.DEMO_PARTICIPANT_PASSWORD = "Part1cipant!DemoPassword"

    call_command("populate_demo_data", "--skip-images")
    call_command("populate_demo_data", "--skip-images")

    assert User.objects.count() == 3
    assert Category.objects.filter(owner__username="organizer").count() == 4
    assert Event.objects.count() == 2
    assert Payment.objects.filter(status=Payment.Status.VALID).count() == 1
    summit = Event.objects.get(name="Future Tech Summit")
    assert summit.tickets_sold == 1
    assert summit.participants.filter(username="participant").exists()
