"""Consistent HTTP error views (400, 403, 404, 429, 500)."""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render


def _render_error(request: HttpRequest, template_name: str, status: int) -> HttpResponse:
    return render(request, template_name, status=status)


def bad_request_view(
    request: HttpRequest, exception: Exception | None = None  # noqa: ARG001
) -> HttpResponse:
    """Render styled HTTP 400 Bad Request response."""
    return _render_error(request, "400.html", 400)


def permission_denied_view(
    request: HttpRequest, exception: Exception | None = None  # noqa: ARG001
) -> HttpResponse:
    """Render styled HTTP 403 Forbidden response."""
    return _render_error(request, "403.html", 403)


def page_not_found_view(
    request: HttpRequest, exception: Exception | None = None  # noqa: ARG001
) -> HttpResponse:
    """Render styled HTTP 404 Not Found response."""
    return _render_error(request, "404.html", 404)


def server_error_view(request: HttpRequest) -> HttpResponse:
    """Render styled HTTP 500 Internal Server Error response."""
    return _render_error(request, "500.html", 500)


def ratelimited_handler(
    request: HttpRequest, exception: Exception | None = None  # noqa: ARG001
) -> HttpResponse:
    """Handle django-ratelimit exceptions with HTTP 429 Too Many Requests."""
    if getattr(request, "htmx", False):
        return HttpResponse(
            "Request rate limit exceeded. Please wait briefly before retrying.",
            status=429,
        )
    return _render_error(request, "429.html", 429)
