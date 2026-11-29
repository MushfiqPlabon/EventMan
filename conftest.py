"""Shared pytest configuration and typed fixtures for EventMan."""

from __future__ import annotations

import os
import secrets
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

import pytest
from django.core.cache import cache
from model_bakery import baker

os.environ.setdefault("SECRET_KEY", secrets.token_urlsafe(32))
os.environ.setdefault("DEBUG", "True")


@pytest.hookimpl(tryfirst=True)
def pytest_load_initial_conftests() -> None:
    """Populate ephemeral test env vars before pytest-django initializes Django."""
    os.environ.setdefault("SECRET_KEY", secrets.token_urlsafe(32))
    os.environ.setdefault("DEBUG", "True")

if TYPE_CHECKING:
    from django.contrib.auth.models import User


@pytest.fixture(autouse=True)
def _isolated_runtime(settings: Any, tmp_path: Any) -> Iterator[None]:
    """Ensure every test uses isolated storage, memory cache, and locmem email."""
    settings.STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    }
    settings.SECURE_SSL_REDIRECT = False
    settings.SITE_BASE_URL = "http://testserver"
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def admin_user(db: Any) -> User:
    from django.contrib.auth import get_user_model

    user_model = get_user_model()
    return baker.make(
        user_model,
        username="admin_test",
        email="admin@test.local",
        is_staff=True,
        is_superuser=True,
    )


@pytest.fixture
def organizer_user(db: Any) -> User:
    from django.contrib.auth import get_user_model

    from events.permissions import RoleService, UserRole

    user_model = get_user_model()
    user: User = baker.make(
        user_model,
        username="organizer_test",
        email="organizer@test.local",
    )
    RoleService.assign_role(user, UserRole.ORGANIZER)
    return user


@pytest.fixture
def other_organizer_user(db: Any) -> User:
    from django.contrib.auth import get_user_model

    from events.permissions import RoleService, UserRole

    user_model = get_user_model()
    user: User = baker.make(
        user_model,
        username="other_organizer_test",
        email="other@test.local",
    )
    RoleService.assign_role(user, UserRole.ORGANIZER)
    return user


@pytest.fixture
def participant_user(db: Any) -> User:
    from django.contrib.auth import get_user_model

    from events.permissions import RoleService, UserRole

    user_model = get_user_model()
    user: User = baker.make(
        user_model,
        username="participant_test",
        email="participant@test.local",
    )
    RoleService.assign_role(user, UserRole.PARTICIPANT)
    return user
