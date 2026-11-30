"""Role-scoped dashboards and attendee directory views."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.views.generic import TemplateView, View

from events.models import Event, Payment
from events.permissions import AdminRequiredMixin, OrganizerRequiredMixin, RoleService
from events.services import AnalyticsService
from events.tables import (
    AdminPaymentTable,
    OrganizerEventTable,
    ParticipantPaymentTable,
    ParticipantTable,
)
from events.views.mixins import HtmxPartialMixin, TableConfigMixin

User = get_user_model()


class DashboardRedirectView(LoginRequiredMixin, View):
    """Route authenticated users to their role-specific dashboard."""

    def get(self, request: HttpRequest) -> HttpResponse:
        return redirect(RoleService.dashboard_url_name(request.user))


class AdminDashboardView(AdminRequiredMixin, HtmxPartialMixin, TableConfigMixin, TemplateView):
    """Administrator dashboard with platform analytics and paginated payment ledger."""

    template_name = "dashboards/admin_dashboard.html"
    partial_map: ClassVar[Mapping[str, str]] = {
        "admin_stats": "admin_stats",
        "admin_payments": "admin_payments",
    }

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        if self.should_load_partial("admin_stats"):
            context["stats"] = AnalyticsService.admin_stats()
        if self.should_load_partial("admin_payments"):
            qs = Payment.objects.select_related("user", "event").order_by("-created")
            context["payments_table"] = self.configure_table(
                AdminPaymentTable(qs), settings.PAYMENTS_PER_PAGE
            )
        return context


class OrganizerDashboardView(
    OrganizerRequiredMixin, HtmxPartialMixin, TableConfigMixin, TemplateView
):
    """Organizer dashboard scoped to the authenticated organizer's events."""

    template_name = "dashboards/organizer_dashboard.html"
    partial_map: ClassVar[Mapping[str, str]] = {
        "organizer_stats": "organizer_stats",
        "organizer_events": "organizer_events",
    }

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = RoleService.require_user(self.request.user)
        if self.should_load_partial("organizer_stats"):
            context["stats"] = AnalyticsService.organizer_stats(user)
        if self.should_load_partial("organizer_events"):
            qs = (
                Event.objects.filter(organizer=user)
                .select_related("category")
                .with_revenue()
                .order_by("-created")
            )
            context["events_table"] = self.configure_table(
                OrganizerEventTable(qs), settings.EVENTS_PER_PAGE
            )
        return context


class ParticipantDashboardView(
    LoginRequiredMixin, HtmxPartialMixin, TableConfigMixin, TemplateView
):
    """Participant dashboard displaying joined events and payment receipts."""

    template_name = "dashboards/participant_dashboard.html"
    partial_map: ClassVar[Mapping[str, str]] = {"participant_payments": "participant_payments"}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = RoleService.require_user(self.request.user)
        if self.should_load_partial("participant_payments"):
            qs = Payment.objects.filter(user=user).select_related("event").order_by("-created")
            context["payments_table"] = self.configure_table(
                ParticipantPaymentTable(qs), settings.PAYMENTS_PER_PAGE
            )
        if not self.is_htmx():
            joined = Event.objects.filter(participants=user).select_related("category")
            context["upcoming_events"] = joined.upcoming().order_by("date", "time")
            context["past_events"] = joined.published().past().order_by("-date", "-time")
        return context


class ParticipantListView(OrganizerRequiredMixin, TableConfigMixin, TemplateView):
    """Paginated attendee roster scoped by caller role."""

    template_name = "events/participant_list.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = RoleService.require_user(self.request.user)
        qs = User.objects.filter(events_joined__isnull=False).prefetch_related("groups")
        if not RoleService.is_admin(user):
            qs = qs.filter(events_joined__organizer=user)
        qs = qs.distinct().annotate(event_count=Count("events_joined")).order_by("-event_count")
        context["participants_table"] = self.configure_table(
            ParticipantTable(qs), settings.PARTICIPANTS_PER_PAGE
        )
        return context
