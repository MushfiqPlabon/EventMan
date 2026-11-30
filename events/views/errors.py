"""Unified OOP HTTP error handlers (400, 403, 404, 429, 500)."""

from __future__ import annotations

from collections.abc import Callable
from http import HTTPStatus
from typing import Any, ClassVar

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views import View


class ErrorPageView(View):
    """Render unified styled HTTP error responses across GET and POST methods."""

    MESSAGES: ClassVar[dict[HTTPStatus, tuple[str, str]]] = {
        HTTPStatus.BAD_REQUEST: (
            "Bad Request",
            "The submitted request contains invalid syntax or parameters.",
        ),
        HTTPStatus.FORBIDDEN: (
            "Access Denied",
            "Your account lacks the required permissions to access this resource.",
        ),
        HTTPStatus.NOT_FOUND: (
            "Resource Not Found",
            "The requested page or event record does not exist.",
        ),
        HTTPStatus.TOO_MANY_REQUESTS: (
            "Rate Limit Exceeded",
            "Too many requests were transmitted in a brief interval. Retry shortly.",
        ),
        HTTPStatus.INTERNAL_SERVER_ERROR: (
            "Internal Server Error",
            "An unexpected system condition prevented request completion.",
        ),
    }

    @classmethod
    def render_status(cls, request: HttpRequest, status: HTTPStatus) -> HttpResponse:
        heading, summary = cls.MESSAGES[status]
        return render(
            request,
            "error.html",
            {"error_code": int(status), "error_heading": heading, "error_summary": summary},
            status=int(status),
        )

    @classmethod
    def handler(cls, status: HTTPStatus) -> Callable[..., HttpResponse]:
        def _dispatch_error(
            request: HttpRequest,
            *args: Any,  # noqa: ARG001
            **kwargs: Any,  # noqa: ARG001
        ) -> HttpResponse:
            return cls.render_status(request, status)

        return _dispatch_error

    @classmethod
    def ratelimited(
        cls,
        request: HttpRequest,
        exception: Exception | None = None,  # noqa: ARG003
    ) -> HttpResponse:
        if getattr(request, "htmx", False):
            return HttpResponse(
                "Request rate limit exceeded. Wait briefly before retrying.",
                status=int(HTTPStatus.TOO_MANY_REQUESTS),
            )
        return cls.render_status(request, HTTPStatus.TOO_MANY_REQUESTS)


bad_request_view = ErrorPageView.handler(HTTPStatus.BAD_REQUEST)
permission_denied_view = ErrorPageView.handler(HTTPStatus.FORBIDDEN)
page_not_found_view = ErrorPageView.handler(HTTPStatus.NOT_FOUND)
server_error_view = ErrorPageView.handler(HTTPStatus.INTERNAL_SERVER_ERROR)
ratelimited_handler = ErrorPageView.ratelimited
