"""Consistent OOP HTTP error views (400, 403, 404, 429, 500)."""

from __future__ import annotations

from collections.abc import Callable
from http import HTTPStatus
from typing import Any, cast

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views import View


class ErrorPageView(View):
    """Render styled HTTP error responses across any HTTP method."""

    template_name: str = ""
    status_code: HTTPStatus = HTTPStatus.INTERNAL_SERVER_ERROR

    def dispatch(
        self,
        request: HttpRequest,
        *args: Any,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> HttpResponse:
        return render(request, self.template_name, status=int(self.status_code))

    @classmethod
    def as_error_handler(
        cls, *, template_name: str, status_code: HTTPStatus
    ) -> Callable[..., HttpResponse]:
        view_fn = cls.as_view(template_name=template_name, status_code=status_code)

        def _handler(
            request: HttpRequest,
            exception: Exception | None = None,  # noqa: ARG001
        ) -> HttpResponse:
            return cast(HttpResponse, view_fn(request))

        return _handler

    @classmethod
    def ratelimited_handler(
        cls,
        request: HttpRequest,
        exception: Exception | None = None,  # noqa: ARG003
    ) -> HttpResponse:
        if getattr(request, "htmx", False):
            return HttpResponse(
                "Request rate limit exceeded. Please wait briefly before retrying.",
                status=int(HTTPStatus.TOO_MANY_REQUESTS),
            )
        return render(request, "429.html", status=int(HTTPStatus.TOO_MANY_REQUESTS))


bad_request_view = ErrorPageView.as_error_handler(
    template_name="400.html", status_code=HTTPStatus.BAD_REQUEST
)
permission_denied_view = ErrorPageView.as_error_handler(
    template_name="403.html", status_code=HTTPStatus.FORBIDDEN
)
page_not_found_view = ErrorPageView.as_error_handler(
    template_name="404.html", status_code=HTTPStatus.NOT_FOUND
)
ratelimited_handler = ErrorPageView.ratelimited_handler


def server_error_view(request: HttpRequest) -> HttpResponse:
    """Render styled HTTP 500 Internal Server Error response."""
    return render(request, "500.html", status=int(HTTPStatus.INTERNAL_SERVER_ERROR))
