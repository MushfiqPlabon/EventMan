"""Shared mixins, rate-limit settings helpers, and RBAC CRUD base views."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, ClassVar, cast

import django_tables2 as tables
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.forms import BaseModelForm
from django.http import HttpRequest, HttpResponse
from django.utils.decorators import method_decorator
from django_ratelimit.decorators import ratelimit
from django_tables2 import RequestConfig
from neapolitan.views import CRUDView, Role

from events.permissions import RoleService
from events.services import AnalyticsService


def rate_setting(setting_name: str) -> Callable[[object, HttpRequest], str]:
    """Resolve a rate-limit setting dynamically at request time."""
    return lambda _group, _request: str(getattr(settings, setting_name))


class HtmxRequestMixin:
    """Provide class-based HTMX detection and dynamic partial selection."""

    request: HttpRequest

    def is_htmx(self) -> bool:
        return bool(getattr(self.request, "htmx", False))

    def requested_partial(self) -> str:
        return self.request.GET.get("partial", "")

    def should_load_partial(self, name: str) -> bool:
        return not self.is_htmx() or self.requested_partial() == name


class HtmxPartialMixin(HtmxRequestMixin):
    """Route HTMX partial requests to Django 6.0 inline template partials."""

    partial_map: ClassVar[Mapping[str, str]] = {}
    template_name: str = ""

    def get_template_names(self) -> list[str]:
        partial = self.requested_partial()
        if self.is_htmx() and partial in self.partial_map:
            return [f"{self.template_name}#{self.partial_map[partial]}"]
        return [self.template_name]


class TableConfigMixin:
    """Configure django-tables2 pagination and sorting cleanly."""

    request: HttpRequest

    def configure_table(self, table: tables.Table, per_page: int) -> tables.Table:
        RequestConfig(self.request, paginate={"per_page": per_page}).configure(table)
        return table


@method_decorator(
    ratelimit(
        key="user_or_ip",
        rate=rate_setting("RATELIMIT_MUTATION"),
        method="POST",
        block=True,
    ),
    name="dispatch",
)
class ManagedCRUDView(HtmxRequestMixin, CRUDView):  # type: ignore[misc]
    """Neapolitan CRUDView enforcing organizer RBAC, owner isolation, and cache invalidation."""

    owner_field: ClassVar[str] = ""
    create_message: ClassVar[str] = ""
    update_message: ClassVar[str] = ""
    delete_message: ClassVar[str] = ""
    mutation_roles: ClassVar[frozenset[Role]] = frozenset(
        {Role.CREATE, Role.UPDATE, Role.DELETE}
    )

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if self.role in self.mutation_roles:
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not RoleService.is_organizer(request.user):
                raise PermissionDenied
        return cast(HttpResponse, super().dispatch(request, *args, **kwargs))

    def get_object(self) -> Any:
        obj = super().get_object()
        if self.role in {Role.UPDATE, Role.DELETE} and self.owner_field:
            owner_id = cast(int | None, getattr(obj, f"{self.owner_field}_id", None))
            if not RoleService.can_manage_object(self.request.user, owner_id):
                raise PermissionDenied
        return obj

    def get_form(self, data: Any = None, files: Any = None, **kwargs: Any) -> Any:
        form_cls = self.get_form_class()
        return form_cls(
            data=data,
            files=files,
            user=RoleService.require_user(self.request.user),
            **kwargs,
        )

    def get_template_names(self) -> list[str]:
        if self.role == Role.DELETE:
            return ["partials/_confirm_delete.html"]
        return cast(list[str], super().get_template_names())

    @staticmethod
    def _invalidate_stats(obj: Any) -> None:
        organizer_id = cast(int | None, getattr(obj, "organizer_id", None))
        AnalyticsService.invalidate_stats(organizer_id=organizer_id)

    def form_valid(self, form: BaseModelForm[Any]) -> HttpResponse:
        response = cast(HttpResponse, super().form_valid(form))
        self._invalidate_stats(self.object)
        msg = self.create_message if self.role == Role.CREATE else self.update_message
        if msg:
            messages.success(self.request, msg)
        return response

    def process_deletion(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        target = self.object
        response = cast(HttpResponse, super().process_deletion(request, *args, **kwargs))
        self._invalidate_stats(target)
        if self.delete_message:
            messages.success(request, self.delete_message)
        return response
