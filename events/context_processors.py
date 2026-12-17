"""Template context processors exposing env-driven site configuration."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import HttpRequest

from .permissions import RoleService


def site_settings(request: HttpRequest) -> dict[str, Any]:
    """Expose environment-configured site defaults and role flags to templates."""
    user = getattr(request, "user", None)
    return {
        "SITE_NAME": settings.SITE_NAME,
        "CURRENCY_CODE": settings.CURRENCY_CODE,
        "CURRENCY_SYMBOL": settings.CURRENCY_SYMBOL,
        "HTMX_POLL_INTERVAL_SECONDS": settings.HTMX_POLL_INTERVAL_SECONDS,
        "TOAST_DURATION_MS": settings.TOAST_DURATION_MS,
        "MAX_UPLOAD_IMAGE_BYTES": settings.MAX_UPLOAD_IMAGE_BYTES,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "LEGAL_EFFECTIVE_DATE": settings.LEGAL_EFFECTIVE_DATE,
        "is_admin": RoleService.is_admin(user) if user is not None else False,
        "is_organizer": RoleService.is_organizer(user) if user is not None else False,
    }
