"""Shared pytest configuration and typed fixtures for EventMan."""

from __future__ import annotations

import os
import secrets
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

import pytest
from django.core.cache import cache
from model_bakery import baker

if TYPE_CHECKING:
    from django.contrib.auth.models import User

    from events.permissions import UserRole


def _ensure_test_env() -> None:
    os.environ.setdefault("SECRET_KEY", secrets.token_urlsafe(32))
    os.environ.setdefault("DEBUG", "True")


_ensure_test_env()


@pytest.hookimpl(tryfirst=True)
def pytest_load_initial_conftests() -> None:
    """Populate ephemeral test env vars before pytest-django initializes Django."""
    _ensure_test_env()


@pytest.fixture(autouse=True)
def _isolated_runtime(settings: Any, tmp_path: Any) -> Iterator[None]:
    """Isolate storage, cache, tasks, rate limits, and email per test case."""
    settings.STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    }
    settings.TASKS = {
        "default": {"BACKEND": "django.tasks.backends.immediate.ImmediateBackend"},
    }
    settings.RATELIMIT_ENABLE = False
    settings.ACCOUNT_RATE_LIMITS = False
    settings.SECURE_SSL_REDIRECT = False
    settings.SITE_BASE_URL = "http://testserver"
    cache.clear()
    yield
    cache.clear()


def _make_user(
    username: str,
    email: str,
    *,
    is_admin: bool = False,
    role: UserRole | None = None,
) -> User:
    from django.contrib.auth import get_user_model

    from events.permissions import RoleService

    user_model = get_user_model()
    user: User = baker.make(
        user_model,
        username=username,
        email=email,
        is_staff=is_admin,
        is_superuser=is_admin,
    )
    if role is not None:
        RoleService.assign_role(user, role)
    return user


@pytest.fixture
def admin_user(db: Any) -> User:
    return _make_user("admin_test", "admin@test.local", is_admin=True)


@pytest.fixture
def organizer_user(db: Any) -> User:
    from events.permissions import UserRole

    return _make_user("organizer_test", "organizer@test.local", role=UserRole.ORGANIZER)


@pytest.fixture
def other_organizer_user(db: Any) -> User:
    from events.permissions import UserRole

    return _make_user("other_organizer_test", "other@test.local", role=UserRole.ORGANIZER)


@pytest.fixture
def participant_user(db: Any) -> User:
    from events.permissions import UserRole

    return _make_user("participant_test", "participant@test.local", role=UserRole.PARTICIPANT)
