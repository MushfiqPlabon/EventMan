"""Concise class-based views using neapolitan CRUDView, django-tables2, and HTMX."""

from __future__ import annotations

import json
from typing import Any, cast

import django_tables2 as tables
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User as AuthUser
from django.contrib.auth.views import redirect_to_login
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connection
from django.db.models import Count, Q, QuerySet
from django.forms import BaseModelForm
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import DetailView, FormView, TemplateView, UpdateView, View
from django_tables2 import RequestConfig
from neapolitan.views import CRUDView, Role

from events.forms import CategoryForm, ContactForm, EventForm, ProfileForm
from events.models import Category, Event, Payment, Profile
from events.permissions import AdminRequiredMixin, OrganizerRequiredMixin, RoleService
from events.services import (
    AnalyticsService,
    AttendanceService,
    NotificationDeliveryError,
    NotificationService,
    PaidEventRSVPNotAllowedError,
    PaymentService,
)
from events.tables import (
    AdminPaymentTable,
    OrganizerEventTable,
    ParticipantPaymentTable,
    ParticipantTable,
)

User = get_user_model()


def _is_htmx(request: HttpRequest) -> bool:
    return bool(getattr(request, "htmx", False))


class HtmxPartialMixin:
    """Route HTMX partial requests to Django 6.0 inline template partials."""

    partial_map: dict[str, str] = {}
    template_name: str = ""
    request: HttpRequest

    def get_template_names(self) -> list[str]:
        partial = self.request.GET.get("partial", "")
        if _is_htmx(self.request) and partial in self.partial_map:
            return [f"{self.template_name}#{self.partial_map[partial]}"]
        return [self.template_name]


class ManagedCRUDView(CRUDView):  # type: ignore[misc]
    """Neapolitan CRUDView enforcing organizer RBAC on mutations and flash messages."""

    create_message = ""
    update_message = ""
    delete_message = ""
    mutation_roles = frozenset({Role.CREATE, Role.UPDATE, Role.DELETE})

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if self.role in self.mutation_roles:
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not RoleService.is_organizer(request.user):
                raise PermissionDenied
        return cast(HttpResponse, super().dispatch(request, *args, **kwargs))

    def get_template_names(self) -> list[str]:
        if self.role == Role.DELETE:
            return ["partials/_confirm_delete.html"]
        return cast(list[str], super().get_template_names())

    def form_valid(self, form: BaseModelForm[Any]) -> HttpResponse:
        response = cast(HttpResponse, super().form_valid(form))
        msg = self.create_message if self.role == Role.CREATE else self.update_message
        if msg:
            messages.success(self.request, msg)
        return response

    def process_deletion(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        response = cast(HttpResponse, super().process_deletion(request, *args, **kwargs))
        if self.delete_message:
            messages.success(request, self.delete_message)
        return response


class EventCRUDView(ManagedCRUDView):
    """Full Event lifecycle: public listing/detail + owner/admin mutations."""

    model = Event
    form_class = EventForm
    url_base = "events"
    create_message = "Event created successfully."
    update_message = "Event updated successfully."
    delete_message = "Event deleted successfully."

    def get_paginate_by(self) -> int | None:
        return int(settings.EVENTS_PER_PAGE)

    def get_queryset(self) -> QuerySet[Event]:
        base = Event.objects.select_related("category", "organizer")
        if self.role == Role.LIST:
            return base.published().filtered(
                search=self.request.GET.get("search", ""),
                category_id=self.request.GET.get("category", ""),
                date_filter=self.request.GET.get("date_filter", ""),
            ).order_by("date", "time")
        if self.role == Role.DETAIL:
            base = base.prefetch_related("participants")
            user = self.request.user
            if RoleService.is_admin(user):
                return base
            if user.is_authenticated:
                return base.filter(Q(status=Event.Status.PUBLISHED) | Q(organizer=user))
            return base.published()
        return base

    def get_object(self) -> Event:
        obj = cast(Event, super().get_object())
        if (
            self.role in {Role.UPDATE, Role.DELETE}
            and not RoleService.is_admin(self.request.user)
            and obj.organizer_id != self.request.user.pk
        ):
            raise PermissionDenied
        return obj

    def get_form(self, data: Any = None, files: Any = None, **kwargs: Any) -> EventForm:
        return EventForm(data=data, files=files, user=cast(AuthUser, self.request.user), **kwargs)

    def get_template_names(self) -> list[str]:
        if self.role == Role.LIST and _is_htmx(self.request):
            return ["events/event_list.html#event_grid"]
        return super().get_template_names()

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = cast(dict[str, Any], super().get_context_data(**kwargs))
        if self.role == Role.LIST:
            params = self.request.GET.copy()
            params.pop("page", None)
            encoded = params.urlencode()
            context.update(
                {
                    "categories": Category.objects.all(),
                    "search": self.request.GET.get("search", ""),
                    "selected_category": self.request.GET.get("category", ""),
                    "date_filter": self.request.GET.get("date_filter", ""),
                    "query_suffix": f"&{encoded}" if encoded else "",
                }
            )
        elif self.role == Role.DETAIL:
            event = cast(Event, self.object)
            user = self.request.user
            participants = list(event.participants.all())
            context.update(
                {
                    "view_count": AnalyticsService.record_and_get_event_views(event.pk),
                    "participant_count": len(participants),
                    "recent_participants": participants[:5],
                    "extra_participants_count": max(len(participants) - 5, 0),
                    "is_attending": user.is_authenticated
                    and any(p.pk == user.pk for p in participants),
                    "can_manage": RoleService.is_admin(user)
                    or (user.is_authenticated and event.organizer_id == user.pk),
                }
            )
        elif self.role == Role.DELETE:
            event = cast(Event, self.object)
            context.update(
                {
                    "delete_title": "Delete Event",
                    "delete_message": f'Are you sure you want to delete "{event.name}"?',
                    "cancel_url": reverse("events-detail", kwargs={"pk": event.pk}),
                }
            )
        return context


class CategoryCRUDView(ManagedCRUDView):
    """Category listing (public) and management (organizers/admins)."""

    model = Category
    form_class = CategoryForm
    url_base = "categories"
    create_message = "Category created successfully."
    update_message = "Category updated successfully."
    delete_message = "Category deleted successfully."

    def get_queryset(self) -> QuerySet[Category]:
        return Category.objects.annotate(
            event_count=Count("event", filter=Q(event__status=Event.Status.PUBLISHED))
        ).order_by("name")

    def get_success_url(self) -> str:
        return reverse("categories-list")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = cast(dict[str, Any], super().get_context_data(**kwargs))
        context["can_manage_categories"] = RoleService.is_organizer(self.request.user)
        if self.role == Role.DELETE:
            category = cast(Category, self.object)
            context.update(
                {
                    "delete_title": "Delete Category",
                    "delete_message": (
                        f'Delete category "{category.name}"? Events will become uncategorized.'
                    ),
                    "cancel_url": reverse("categories-list"),
                }
            )
        return context


class HomeView(HtmxPartialMixin, TemplateView):
    """Public landing page with featured events and live stats."""

    template_name = "home.html"
    partial_map = {"live_stats": "live_stats"}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["stats"] = AnalyticsService.homepage_stats()
        if not _is_htmx(self.request):
            context["featured_events"] = Event.objects.upcoming().select_related("category")[:6]
        return context


class ContactView(SuccessMessageMixin[ContactForm], FormView[ContactForm]):
    """Contact inquiry form."""

    template_name = "contact.html"
    form_class = ContactForm
    success_url = reverse_lazy("contact")
    success_message = "Your message has been sent. Our team will respond shortly."

    def form_valid(self, form: ContactForm) -> HttpResponse:
        try:
            NotificationService().send_contact_inquiry(
                name=str(form.cleaned_data["name"]),
                email=str(form.cleaned_data["email"]),
                subject=str(form.cleaned_data["subject"]),
                message=str(form.cleaned_data["message"]),
            )
        except NotificationDeliveryError as exc:
            messages.error(self.request, str(exc))
            return self.form_invalid(form)
        return super().form_valid(form)


class DashboardRedirectView(LoginRequiredMixin, View):
    """Route authenticated users to their role-specific dashboard."""

    def get(self, request: HttpRequest) -> HttpResponse:
        return redirect(RoleService.dashboard_url_name(request.user))


def _configured_table(
    request: HttpRequest, table: tables.Table, per_page: int, prefix: str = ""
) -> tables.Table:
    if prefix:
        table.prefix = prefix
    RequestConfig(request, paginate={"per_page": per_page}).configure(table)
    return table


class AdminDashboardView(AdminRequiredMixin, HtmxPartialMixin, TemplateView):
    """Administrator dashboard with platform analytics and paginated payment ledger."""

    template_name = "dashboards/admin_dashboard.html"
    partial_map = {"admin_stats": "admin_stats", "admin_payments": "admin_payments"}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["stats"] = AnalyticsService.admin_stats()
        qs = Payment.objects.select_related("user", "event").order_by("-created")
        context["payments_table"] = _configured_table(
            self.request, AdminPaymentTable(qs), settings.PAYMENTS_PER_PAGE
        )
        return context


class OrganizerDashboardView(OrganizerRequiredMixin, HtmxPartialMixin, TemplateView):
    """Organizer dashboard scoped to the authenticated organizer's events."""

    template_name = "dashboards/organizer_dashboard.html"
    partial_map = {"organizer_stats": "organizer_stats", "organizer_events": "organizer_events"}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = cast(AuthUser, self.request.user)
        context["stats"] = AnalyticsService.organizer_stats(user)
        qs = (
            Event.objects.filter(organizer=user)
            .select_related("category")
            .with_revenue()
            .order_by("-created")
        )
        context["events_table"] = _configured_table(
            self.request, OrganizerEventTable(qs), settings.EVENTS_PER_PAGE
        )
        return context


class ParticipantDashboardView(LoginRequiredMixin, HtmxPartialMixin, TemplateView):
    """Participant dashboard displaying joined events and payment receipts."""

    template_name = "dashboards/participant_dashboard.html"
    partial_map = {"participant_payments": "participant_payments"}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = cast(AuthUser, self.request.user)
        qs = Payment.objects.filter(user=user).select_related("event").order_by("-created")
        context["payments_table"] = _configured_table(
            self.request, ParticipantPaymentTable(qs), settings.PAYMENTS_PER_PAGE
        )
        if not _is_htmx(self.request):
            joined = Event.objects.filter(participants=user).select_related("category")
            context["upcoming_events"] = joined.upcoming().order_by("date", "time")
            context["past_events"] = joined.published().past().order_by("-date", "-time")
        return context


class ParticipantListView(OrganizerRequiredMixin, TemplateView):
    """Paginated attendee roster scoped by caller role."""

    template_name = "events/participant_list.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = cast(AuthUser, self.request.user)
        qs = User.objects.filter(events_joined__isnull=False).prefetch_related("groups")
        if not RoleService.is_admin(user):
            qs = qs.filter(events_joined__organizer=user)
        qs = qs.distinct().annotate(event_count=Count("events_joined")).order_by("-event_count")
        context["participants_table"] = _configured_table(
            self.request, ParticipantTable(qs), settings.PARTICIPANTS_PER_PAGE
        )
        return context


class CheckoutView(LoginRequiredMixin, DetailView[Event]):
    """Ticket checkout confirmation page for paid published upcoming events."""

    model = Event
    template_name = "events/checkout.html"
    context_object_name = "event"

    def get_queryset(self) -> QuerySet[Event]:
        return Event.objects.upcoming().filter(ticket_price__gt=0).select_related("category")

    def get(
        self,
        request: HttpRequest,
        *args: Any,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> HttpResponse:
        self.object = self.get_object()
        if request.user.pk is not None and self.object.participants.filter(
            pk=request.user.pk
        ).exists():
            messages.info(request, "You already own a ticket for this event.")
            return redirect("events-detail", pk=self.object.pk)
        return self.render_to_response(self.get_context_data(object=self.object))


class RSVPToggleView(LoginRequiredMixin, View):
    """Toggle attendance for free published upcoming events with HTMX OOB swaps."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        event = get_object_or_404(Event, pk=pk, status=Event.Status.PUBLISHED)
        try:
            result = AttendanceService().toggle_free_rsvp(cast(AuthUser, request.user), event)
        except PaidEventRSVPNotAllowedError as exc:
            if _is_htmx(request):
                return HttpResponse(str(exc), status=400)
            messages.error(request, str(exc))
            return redirect("events-detail", pk=event.pk)

        if _is_htmx(request):
            response = render(
                request,
                "partials/_rsvp_button.html",
                {
                    "event": event,
                    "is_attending": result.attending,
                    "participant_count": result.participant_count,
                    "toast_message": result.message,
                },
            )
            response["HX-Trigger"] = json.dumps(
                {"showMessage": result.message, "updateCount": result.participant_count}
            )
            return response

        messages.success(request, result.message)
        return redirect("events-detail", pk=event.pk)


class ProfileDetailView(LoginRequiredMixin, DetailView[Profile]):
    """Authenticated user profile page."""

    model = Profile
    template_name = "account/profile.html"
    context_object_name = "profile"

    def get_object(self, queryset: QuerySet[Profile] | None = None) -> Profile:  # noqa: ARG002
        return Profile.objects.select_related("user").get_or_create(
            user=cast(AuthUser, self.request.user)
        )[0]

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["joined_events"] = (
            Event.objects.published()
            .filter(participants=cast(AuthUser, self.request.user))
            .select_related("category")
        )
        return context


class ProfileUpdateView(
    LoginRequiredMixin, SuccessMessageMixin[ProfileForm], UpdateView[Profile, ProfileForm]
):
    """Update profile details for the authenticated user."""

    model = Profile
    form_class = ProfileForm
    template_name = "account/profile_update.html"
    success_url = reverse_lazy("profile")
    success_message = "Profile updated successfully."

    def get_object(self, queryset: QuerySet[Profile] | None = None) -> Profile:  # noqa: ARG002
        return Profile.objects.select_related("user").get_or_create(
            user=cast(AuthUser, self.request.user)
        )[0]


class InitiatePaymentView(LoginRequiredMixin, View):
    """Initiate an SSLCommerz payment session for a paid published event."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        event = get_object_or_404(Event, pk=pk, status=Event.Status.PUBLISHED)
        result = PaymentService().initiate_checkout(request, cast(AuthUser, request.user), event)
        if result.success and result.gateway_url:
            return redirect(result.gateway_url)
        messages.error(request, result.error or "Payment initiation failed.")
        return redirect("events-detail", pk=event.pk)


@method_decorator(csrf_exempt, name="dispatch")
class PaymentSuccessView(View):
    """Handle SSLCommerz success callback (GET redirect or POST callback)."""

    def get(self, request: HttpRequest) -> HttpResponse:
        return self._handle(request, request.GET)

    def post(self, request: HttpRequest) -> HttpResponse:
        return self._handle(request, request.POST)

    def _handle(self, request: HttpRequest, payload: Any) -> HttpResponse:
        result = PaymentService().validate_callback(payload)
        if result.success and result.event is not None:
            messages.success(request, f"Ticket confirmed for {result.event.name}.")
            return render(request, "payment_success.html", {"event": result.event})
        messages.error(request, result.error or "Payment verification failed.")
        return redirect("events-list")


@method_decorator(csrf_exempt, name="dispatch")
class PaymentFailView(View):
    """Handle SSLCommerz failure or cancellation callback."""

    def get(self, request: HttpRequest) -> HttpResponse:
        return self._handle(request, request.GET)

    def post(self, request: HttpRequest) -> HttpResponse:
        return self._handle(request, request.POST)

    def _handle(self, request: HttpRequest, payload: Any) -> HttpResponse:
        PaymentService().mark_failed(payload)
        messages.error(request, "Payment was not completed.")
        return render(request, "payment_fail.html")


@method_decorator(csrf_exempt, name="dispatch")
class PaymentIPNView(View):
    """Handle server-to-server SSLCommerz Instant Payment Notifications."""

    def post(self, request: HttpRequest) -> HttpResponse:
        result = PaymentService().validate_callback(request.POST)
        if result.success:
            return HttpResponse("IPN Processed", status=200)
        return HttpResponse("IPN Invalid", status=400)


class HealthCheckView(View):
    """Health check endpoint verifying live database connectivity."""

    def get(self, request: HttpRequest) -> JsonResponse:  # noqa: ARG002
        try:
            connection.ensure_connection()
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except DatabaseError:
            return JsonResponse({"status": "unhealthy"}, status=503)
        return JsonResponse(
            {
                "status": "healthy",
                "service": settings.SITE_NAME,
                "environment": "development" if settings.DEBUG else "production",
            },
            status=200,
        )
