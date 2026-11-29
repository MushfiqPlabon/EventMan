"""Class-based views with strict RBAC, Django 6.0 template partials, and HTMX."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, cast

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.core.paginator import Page, Paginator
from django.db import DatabaseError, connection
from django.db.models import Count, Q, QuerySet
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    FormView,
    ListView,
    TemplateView,
    UpdateView,
    View,
)

from events.forms import CategoryForm, ContactForm, EventForm, ProfileForm
from events.models import Category, Event, Payment, Profile
from events.permissions import (
    AdminRequiredMixin,
    EventOwnerOrAdminMixin,
    OrganizerRequiredMixin,
    RoleService,
)
from events.services import (
    AnalyticsService,
    AttendanceService,
    NotificationDeliveryError,
    NotificationService,
    PaidEventRSVPNotAllowedError,
    PaymentService,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import User as AuthUser

    _ContactBase = SuccessMessageMixin[ContactForm]
    _ContactFormView = FormView[ContactForm]
    _EventListBase = ListView[Event]
    _EventDetailBase = DetailView[Event]
    _EventCreateMsg = SuccessMessageMixin[EventForm]
    _EventCreateView = CreateView[Event, EventForm]
    _EventUpdateMsg = SuccessMessageMixin[EventForm]
    _EventUpdateView = UpdateView[Event, EventForm]
    _EventDeleteMsg = SuccessMessageMixin[Any]
    _EventDeleteView = DeleteView[Event, Any]
    _CategoryListBase = ListView[Category]
    _CategoryCreateMsg = SuccessMessageMixin[CategoryForm]
    _CategoryCreateView = CreateView[Category, CategoryForm]
    _CategoryUpdateMsg = SuccessMessageMixin[CategoryForm]
    _CategoryUpdateView = UpdateView[Category, CategoryForm]
    _CategoryDeleteMsg = SuccessMessageMixin[Any]
    _CategoryDeleteView = DeleteView[Category, Any]
    _ProfileDetailBase = DetailView[Profile]
    _ProfileUpdateMsg = SuccessMessageMixin[ProfileForm]
    _ProfileUpdateView = UpdateView[Profile, ProfileForm]
    _ParticipantListBase = ListView[AuthUser]
else:
    _ContactBase = SuccessMessageMixin
    _ContactFormView = FormView
    _EventListBase = ListView
    _EventDetailBase = DetailView
    _EventCreateMsg = SuccessMessageMixin
    _EventCreateView = CreateView
    _EventUpdateMsg = SuccessMessageMixin
    _EventUpdateView = UpdateView
    _EventDeleteMsg = SuccessMessageMixin
    _EventDeleteView = DeleteView
    _CategoryListBase = ListView
    _CategoryCreateMsg = SuccessMessageMixin
    _CategoryCreateView = CreateView
    _CategoryUpdateMsg = SuccessMessageMixin
    _CategoryUpdateView = UpdateView
    _CategoryDeleteMsg = SuccessMessageMixin
    _CategoryDeleteView = DeleteView
    _ProfileDetailBase = DetailView
    _ProfileUpdateMsg = SuccessMessageMixin
    _ProfileUpdateView = UpdateView
    _ParticipantListBase = ListView

User = get_user_model()

STATIC_PAGES: dict[str, tuple[str, str]] = {
    "about": ("About Us", "pages/about.html"),
    "features": ("Features", "pages/features.html"),
    "security": ("Security", "pages/security.html"),
    "privacy": ("Privacy Policy", "pages/privacy.html"),
    "terms": ("Terms of Service", "pages/terms.html"),
}


def _is_htmx(request: HttpRequest) -> bool:
    return bool(getattr(request, "htmx", False))


def _paginate_queryset(
    request: HttpRequest,
    queryset: QuerySet[Any],
    per_page: int,
) -> Page[Any]:
    paginator = Paginator(queryset, per_page)
    return paginator.get_page(request.GET.get("page"))


class HomeView(TemplateView):
    """Public landing page with featured events and live summary statistics."""

    template_name = "home.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["featured_events"] = (
            Event.objects.upcoming().select_related("category")[:6]
        )
        context["stats"] = AnalyticsService.homepage_stats()
        return context

    def get(
        self,
        request: HttpRequest,
        *args: Any,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> HttpResponse:
        if _is_htmx(request) and request.GET.get("partial") == "live_stats":
            return render(
                request,
                "home.html#live_stats",
                {"stats": AnalyticsService.homepage_stats()},
            )
        return super().get(request, *args, **kwargs)


class StaticPageView(TemplateView):
    """Serve verified informational pages from an explicit allow-list."""

    def get_template_names(self) -> list[str]:
        slug = str(self.kwargs.get("slug", ""))
        entry = STATIC_PAGES.get(slug)
        if entry is None:
            raise Http404("Page not found.")
        return [entry[1]]

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        slug = str(self.kwargs.get("slug", ""))
        entry = STATIC_PAGES.get(slug)
        if entry is None:
            raise Http404("Page not found.")
        context["page_title"] = entry[0]
        return context


class ContactView(_ContactBase, _ContactFormView):
    """Contact form delivering inquiries to the configured site mailbox."""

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


class AdminDashboardView(AdminRequiredMixin, TemplateView):
    """Administrator dashboard with platform analytics and paginated payments."""

    template_name = "dashboards/admin_dashboard.html"

    def _payments_page(self, request: HttpRequest) -> Page[Payment]:
        qs = Payment.objects.select_related("user", "event").order_by("-created")
        return _paginate_queryset(request, qs, settings.PAYMENTS_PER_PAGE)

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["stats"] = AnalyticsService.admin_stats()
        context["payments_page"] = self._payments_page(self.request)
        return context

    def get(
        self,
        request: HttpRequest,
        *args: Any,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> HttpResponse:
        partial = request.GET.get("partial")
        if _is_htmx(request) and partial == "admin_stats":
            return render(
                request,
                "dashboards/admin_dashboard.html#admin_stats",
                {"stats": AnalyticsService.admin_stats()},
            )
        if _is_htmx(request) and partial == "admin_payments":
            return render(
                request,
                "dashboards/admin_dashboard.html#admin_payments",
                {"payments_page": self._payments_page(request)},
            )
        return super().get(request, *args, **kwargs)


class OrganizerDashboardView(OrganizerRequiredMixin, TemplateView):
    """Organizer dashboard scoped to the authenticated organizer's events."""

    template_name = "dashboards/organizer_dashboard.html"

    def _events_queryset(self) -> QuerySet[Event]:
        user = cast("AuthUser", self.request.user)
        return (
            Event.objects.filter(organizer=user)
            .select_related("category")
            .with_revenue()
            .order_by("-created")
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = cast("AuthUser", self.request.user)
        context["stats"] = AnalyticsService.organizer_stats(user)
        context["organizer_events"] = self._events_queryset()
        return context

    def get(
        self,
        request: HttpRequest,
        *args: Any,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> HttpResponse:
        partial = request.GET.get("partial")
        user = cast("AuthUser", request.user)
        if _is_htmx(request) and partial == "organizer_stats":
            return render(
                request,
                "dashboards/organizer_dashboard.html#organizer_stats",
                {"stats": AnalyticsService.organizer_stats(user)},
            )
        if _is_htmx(request) and partial == "organizer_events":
            return render(
                request,
                "dashboards/organizer_dashboard.html#organizer_events",
                {"organizer_events": self._events_queryset()},
            )
        return super().get(request, *args, **kwargs)


class ParticipantDashboardView(LoginRequiredMixin, TemplateView):
    """Participant dashboard displaying joined events and payment history."""

    template_name = "dashboards/participant_dashboard.html"

    def _payments_page(self, request: HttpRequest) -> Page[Payment]:
        user = cast("AuthUser", request.user)
        qs = Payment.objects.filter(user=user).select_related("event").order_by("-created")
        return _paginate_queryset(request, qs, settings.PAYMENTS_PER_PAGE)

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = cast("AuthUser", self.request.user)
        joined = Event.objects.filter(participants=user).select_related("category")
        context["upcoming_events"] = joined.upcoming().order_by("date", "time")
        context["past_events"] = joined.published().past().order_by("-date", "-time")
        context["payments_page"] = self._payments_page(self.request)
        return context

    def get(
        self,
        request: HttpRequest,
        *args: Any,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> HttpResponse:
        if _is_htmx(request) and request.GET.get("partial") == "participant_payments":
            return render(
                request,
                "dashboards/participant_dashboard.html#participant_payments",
                {"payments_page": self._payments_page(request)},
            )
        return super().get(request, *args, **kwargs)


class EventListView(_EventListBase):
    """Published event directory with search, category, date filtering, and pagination."""

    model = Event
    template_name = "events/event_list.html"
    context_object_name = "events"

    def get_paginate_by(self, queryset: QuerySet[Event]) -> int:  # noqa: ARG002
        return int(settings.EVENTS_PER_PAGE)

    def get_queryset(self) -> QuerySet[Event]:
        return (
            Event.objects.published()
            .select_related("category", "organizer")
            .filtered(
                search=self.request.GET.get("search", ""),
                category_id=self.request.GET.get("category", ""),
                date_filter=self.request.GET.get("date_filter", ""),
            )
            .order_by("date", "time")
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop("page", None)
        encoded = params.urlencode()
        context["categories"] = Category.objects.all()
        context["search"] = self.request.GET.get("search", "")
        context["selected_category"] = self.request.GET.get("category", "")
        context["date_filter"] = self.request.GET.get("date_filter", "")
        context["query_suffix"] = f"&{encoded}" if encoded else ""
        return context

    def get_template_names(self) -> list[str]:
        if _is_htmx(self.request):
            return ["events/event_list.html#event_grid"]
        return [self.template_name]


class EventDetailView(_EventDetailBase):
    """Event detail view with view tracking, attendance count, and role controls."""

    model = Event
    template_name = "events/event_detail.html"
    context_object_name = "event"

    def get_queryset(self) -> QuerySet[Event]:
        base = Event.objects.select_related("category", "organizer").prefetch_related(
            "participants"
        )
        user = self.request.user
        if RoleService.is_admin(user):
            return base
        if user.is_authenticated:
            return base.filter(Q(status=Event.Status.PUBLISHED) | Q(organizer=user))
        return base.published()

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        event = self.object
        user = self.request.user
        participants = list(event.participants.all())
        is_attending = user.is_authenticated and any(p.pk == user.pk for p in participants)
        can_manage = RoleService.is_admin(user) or (
            user.is_authenticated and event.organizer_id == user.pk
        )
        context.update(
            {
                "view_count": AnalyticsService.record_and_get_event_views(event.pk),
                "participant_count": len(participants),
                "recent_participants": participants[:5],
                "extra_participants_count": max(len(participants) - 5, 0),
                "is_attending": is_attending,
                "can_manage": can_manage,
            }
        )
        return context


class CheckoutView(LoginRequiredMixin, _EventDetailBase):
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
            return redirect("event_detail", pk=self.object.pk)
        context = self.get_context_data(object=self.object)
        return self.render_to_response(context)


class EventCreateView(
    OrganizerRequiredMixin,
    _EventCreateMsg,
    _EventCreateView,
):
    """Create a new event owned by the current organizer."""

    model = Event
    form_class = EventForm
    template_name = "events/event_form.html"
    success_message = "Event created successfully."

    def get_form_kwargs(self) -> dict[str, Any]:
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_success_url(self) -> str:
        if self.object is None:
            return reverse("event_list")
        return reverse("event_detail", kwargs={"pk": self.object.pk})


class EventUpdateView(
    EventOwnerOrAdminMixin,
    _EventUpdateMsg,
    _EventUpdateView,
):
    """Update an existing event owned by the organizer or edited by an admin."""

    model = Event
    form_class = EventForm
    template_name = "events/event_form.html"
    success_message = "Event updated successfully."

    def get_form_kwargs(self) -> dict[str, Any]:
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def get_success_url(self) -> str:
        return reverse("event_detail", kwargs={"pk": self.object.pk})


class EventDeleteView(
    EventOwnerOrAdminMixin,
    _EventDeleteMsg,
    _EventDeleteView,
):
    """Delete an existing event owned by the organizer or deleted by an admin."""

    model = Event
    template_name = "partials/_confirm_delete.html"
    success_url = reverse_lazy("event_list")
    success_message = "Event deleted successfully."

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["delete_title"] = "Delete Event"
        context["delete_message"] = (
            f'Are you sure you want to permanently delete "{self.object.name}"?'
        )
        context["cancel_url"] = reverse("event_detail", kwargs={"pk": self.object.pk})
        return context


class RSVPToggleView(LoginRequiredMixin, View):
    """Toggle attendance for free published upcoming events."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        event = get_object_or_404(Event, pk=pk, status=Event.Status.PUBLISHED)
        user = cast("AuthUser", request.user)
        try:
            result = AttendanceService().toggle_free_rsvp(user, event)
        except PaidEventRSVPNotAllowedError as exc:
            if _is_htmx(request):
                return HttpResponse(str(exc), status=400)
            messages.error(request, str(exc))
            return redirect("event_detail", pk=event.pk)

        if _is_htmx(request):
            response = render(
                request,
                "partials/_rsvp_button.html",
                {"event": event, "is_attending": result.attending},
            )
            response["HX-Trigger"] = json.dumps(
                {
                    "showMessage": result.message,
                    "updateCount": result.participant_count,
                }
            )
            return response

        messages.success(request, result.message)
        return redirect("event_detail", pk=event.pk)


class CategoryListView(_CategoryListBase):
    """Public list of event categories with published event counts."""

    model = Category
    template_name = "events/category_list.html"
    context_object_name = "categories"

    def get_queryset(self) -> QuerySet[Category]:
        return Category.objects.annotate(
            event_count=Count("event", filter=Q(event__status=Event.Status.PUBLISHED))
        ).order_by("name")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["can_manage_categories"] = RoleService.is_organizer(self.request.user)
        return context


class CategoryCreateView(
    OrganizerRequiredMixin,
    _CategoryCreateMsg,
    _CategoryCreateView,
):
    """Create a new event category."""

    model = Category
    form_class = CategoryForm
    template_name = "events/category_form.html"
    success_url = reverse_lazy("category_list")
    success_message = "Category created successfully."


class CategoryUpdateView(
    OrganizerRequiredMixin,
    _CategoryUpdateMsg,
    _CategoryUpdateView,
):
    """Update an existing event category."""

    model = Category
    form_class = CategoryForm
    template_name = "events/category_form.html"
    success_url = reverse_lazy("category_list")
    success_message = "Category updated successfully."


class CategoryDeleteView(
    OrganizerRequiredMixin,
    _CategoryDeleteMsg,
    _CategoryDeleteView,
):
    """Delete an existing event category."""

    model = Category
    template_name = "partials/_confirm_delete.html"
    success_url = reverse_lazy("category_list")
    success_message = "Category deleted successfully."

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["delete_title"] = "Delete Category"
        context["delete_message"] = (
            f'Delete category "{self.object.name}"? Associated events will become uncategorized.'
        )
        context["cancel_url"] = reverse("category_list")
        return context


class ProfileDetailView(LoginRequiredMixin, _ProfileDetailBase):
    """Authenticated user profile page."""

    model = Profile
    template_name = "account/profile.html"
    context_object_name = "profile"

    def get_object(self, queryset: QuerySet[Profile] | None = None) -> Profile:  # noqa: ARG002
        user = cast("AuthUser", self.request.user)
        profile, _ = Profile.objects.select_related("user").get_or_create(user=user)
        return profile

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = cast("AuthUser", self.request.user)
        context["joined_events"] = (
            Event.objects.published().filter(participants=user).select_related("category")
        )
        return context


class ProfileUpdateView(
    LoginRequiredMixin,
    _ProfileUpdateMsg,
    _ProfileUpdateView,
):
    """Update profile details for the authenticated user."""

    model = Profile
    form_class = ProfileForm
    template_name = "account/profile_update.html"
    success_url = reverse_lazy("profile")
    success_message = "Profile updated successfully."

    def get_object(self, queryset: QuerySet[Profile] | None = None) -> Profile:  # noqa: ARG002
        user = cast("AuthUser", self.request.user)
        profile, _ = Profile.objects.select_related("user").get_or_create(user=user)
        return profile


class ParticipantListView(OrganizerRequiredMixin, _ParticipantListBase):
    """Paginated participant directory scoped by caller role."""

    model = User
    template_name = "events/participant_list.html"
    context_object_name = "participants"

    def get_paginate_by(self, queryset: QuerySet[AuthUser]) -> int:  # noqa: ARG002
        return int(settings.PARTICIPANTS_PER_PAGE)

    def get_queryset(self) -> QuerySet[AuthUser]:
        user = cast("AuthUser", self.request.user)
        qs = User.objects.filter(events_joined__isnull=False).prefetch_related("groups")
        if not RoleService.is_admin(user):
            qs = qs.filter(events_joined__organizer=user)
        return qs.distinct().annotate(event_count=Count("events_joined")).order_by("-event_count")


class InitiatePaymentView(LoginRequiredMixin, View):
    """Initiate an SSLCommerz payment session for a paid published event."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        event = get_object_or_404(Event, pk=pk, status=Event.Status.PUBLISHED)
        user = cast("AuthUser", request.user)
        result = PaymentService().initiate_checkout(request, user, event)
        if result.success and result.gateway_url:
            return redirect(result.gateway_url)
        messages.error(request, result.error or "Payment initiation failed.")
        return redirect("event_detail", pk=event.pk)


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
        return redirect("event_list")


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
