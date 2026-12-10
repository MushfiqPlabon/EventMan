"""Role-scoped dashboards and attendee directory backed by django-tables2."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.views.generic import TemplateView, View
from django_tables2.views import SingleTableView

from events.models import Event, Payment
from events.permissions import AdminRequiredMixin, OrganizerRequiredMixin, RoleService
from events.services import AnalyticsService
from events.tables import (
    AdminPaymentTable,
    OrganizerEventTable,
    ParticipantPaymentTable,
    ParticipantTable,
)
from events.views.mixins import HtmxPartialMixin, LazyTableMixin

User = get_user_model()


class DashboardRedirectView(LoginRequiredMixin, View):
    """Route authenticated users to their role-specific dashboard."""

    def get(self, request: HttpRequest) -> HttpResponse:
        return redirect(RoleService.dashboard_url_name(request.user))


class AdminDashboardView(AdminRequiredMixin, HtmxPartialMixin, LazyTableMixin, TemplateView):
    """Administrator dashboard with cached analytics and paginated payment ledger."""

    template_name = "dashboards/admin_dashboard.html"
    table_class = AdminPaymentTable
    context_table_name = "payments_table"
    table_partial: ClassVar[str] = "admin_payments"
    partial_map: ClassVar[Mapping[str, str]] = {
        "admin_stats": "admin_stats",
        "admin_payments": "admin_payments",
    }

    def get_table_data(self) -> QuerySet[Payment]:
        return Payment.objects.select_related("user", "event").order_by("-created")

    def get_table_pagination(self, table: Any) -> dict[str, int]:  # noqa: ARG002
        return {"per_page": int(settings.PAYMENTS_PER_PAGE)}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        if self.wants_partial("admin_stats"):
            context["stats"] = AnalyticsService.admin_stats()
        return context


class OrganizerDashboardView(
    OrganizerRequiredMixin, HtmxPartialMixin, LazyTableMixin, TemplateView
):
    """Organizer dashboard scoped to the authenticated organizer's events."""

    template_name = "dashboards/organizer_dashboard.html"
    table_class = OrganizerEventTable
    context_table_name = "events_table"
    table_partial: ClassVar[str] = "organizer_events"
    partial_map: ClassVar[Mapping[str, str]] = {
        "organizer_stats": "organizer_stats",
        "organizer_events": "organizer_events",
    }

    def get_table_data(self) -> QuerySet[Event]:
        user = RoleService.require_user(self.request.user)
        return (
            Event.objects.filter(organizer=user)
            .select_related("category")
            .with_revenue()
            .order_by("-created")
        )

    def get_table_pagination(self, table: Any) -> dict[str, int]:  # noqa: ARG002
        return {"per_page": int(settings.EVENTS_PER_PAGE)}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        if self.wants_partial("organizer_stats"):
            context["stats"] = AnalyticsService.organizer_stats(
                RoleService.require_user(self.request.user)
            )
        return context


class ParticipantDashboardView(LoginRequiredMixin, HtmxPartialMixin, LazyTableMixin, TemplateView):
    """Participant dashboard displaying joined events and payment receipts."""

    template_name = "dashboards/participant_dashboard.html"
    table_class = ParticipantPaymentTable
    context_table_name = "payments_table"
    table_partial: ClassVar[str] = "participant_payments"
    partial_map: ClassVar[Mapping[str, str]] = {"participant_payments": "participant_payments"}

    def get_table_data(self) -> QuerySet[Payment]:
        return (
            Payment.objects.filter(user=RoleService.require_user(self.request.user))
            .select_related("event")
            .order_by("-created")
        )

    def get_table_pagination(self, table: Any) -> dict[str, int]:  # noqa: ARG002
        return {"per_page": int(settings.PAYMENTS_PER_PAGE)}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        if not getattr(self.request, "htmx", False):
            joined = Event.objects.filter(
                participants=RoleService.require_user(self.request.user)
            ).select_related("category")
            context["upcoming_events"] = joined.upcoming().order_by("date", "time")
            context["past_events"] = joined.published().past().order_by("-date", "-time")
        return context


class ParticipantListView(OrganizerRequiredMixin, SingleTableView):  # type: ignore[misc]
    """Paginated attendee roster scoped by caller role via SingleTableView."""

    template_name = "events/participant_list.html"
    table_class = ParticipantTable
    context_table_name = "participants_table"

    def get_table_pagination(self, table: Any) -> dict[str, int]:  # noqa: ARG002
        return {"per_page": int(settings.PARTICIPANTS_PER_PAGE)}

    def get_queryset(self) -> QuerySet[Any]:
        user = RoleService.require_user(self.request.user)
        qs = User.objects.filter(events_joined__isnull=False).prefetch_related("groups")
        if not RoleService.is_admin(user):
            qs = qs.filter(events_joined__organizer=user)
        return (
            qs.distinct()
            .annotate(event_count=Count("events_joined", distinct=True))
            .order_by("-event_count")
        )
