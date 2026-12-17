"""RSVP attendance toggle, paid checkout, and SSLCommerz callback views."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import DetailView, View
from django_ratelimit.decorators import ratelimit

from events.models import Event
from events.permissions import RoleService
from events.services import AttendanceService, PaidEventRSVPNotAllowedError, PaymentService
from events.views.mixins import rate_setting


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
        if (
            request.user.pk is not None
            and self.object.participants.filter(pk=request.user.pk).exists()
        ):
            messages.info(request, "You already own a ticket for this event.")
            return redirect("events-detail", pk=self.object.pk)
        return self.render_to_response(self.get_context_data(object=self.object))


@method_decorator(
    ratelimit(key="user_or_ip", rate=rate_setting("RATELIMIT_RSVP"), method="POST", block=True),
    name="post",
)
class RSVPToggleView(LoginRequiredMixin, View):
    """Toggle attendance for free upcoming published events with HTMX OOB updates."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        event = get_object_or_404(Event, pk=pk, status=Event.Status.PUBLISHED)
        is_htmx = bool(getattr(request, "htmx", False))
        try:
            result = AttendanceService().toggle_free_rsvp(
                RoleService.require_user(request.user), event
            )
        except PaidEventRSVPNotAllowedError as exc:
            if is_htmx:
                return HttpResponse(str(exc), status=400)
            messages.error(request, str(exc))
            return redirect("events-detail", pk=event.pk)

        if is_htmx:
            return render(
                request,
                "partials/_rsvp_button.html",
                {
                    "event": event,
                    "is_attending": result.attending,
                    "participant_count": result.participant_count,
                    "toast_message": result.message,
                },
            )
        messages.success(request, result.message)
        return redirect("events-detail", pk=event.pk)


@method_decorator(
    ratelimit(key="user_or_ip", rate=rate_setting("RATELIMIT_PAYMENT"), method="POST", block=True),
    name="post",
)
class InitiatePaymentView(LoginRequiredMixin, View):
    """Initiate an SSLCommerz payment session for a paid upcoming published event."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        event = get_object_or_404(Event, pk=pk, status=Event.Status.PUBLISHED)
        result = PaymentService().initiate_checkout(
            request, RoleService.require_user(request.user), event
        )
        if result.success and result.gateway_url:
            return redirect(result.gateway_url)
        messages.error(request, result.error or "Payment initiation failed.")
        return redirect("events-detail", pk=event.pk)


@method_decorator(csrf_exempt, name="dispatch")
class PaymentSuccessView(View):
    """Handle SSLCommerz success callback (GET or PRG-safe POST)."""

    @staticmethod
    def _validate_event(request: HttpRequest, payload: Any) -> Event | None:
        result = PaymentService().validate_callback(payload)
        if result.success and result.event is not None:
            messages.success(request, f"Ticket confirmed for {result.event.name}.")
            return result.event
        messages.error(request, result.error or "Payment verification failed.")
        return None

    def get(self, request: HttpRequest) -> HttpResponse:
        if "tran_id" in request.GET or "val_id" in request.GET:
            event = self._validate_event(request, request.GET)
            if event is not None:
                return render(request, "payment_success.html", {"event": event})
            return redirect("events-list")
        event_id = str(request.GET.get("event", "")).strip()
        event = (
            Event.objects.published().filter(pk=int(event_id)).first()
            if event_id.isdigit()
            else None
        )
        if event is not None:
            return render(request, "payment_success.html", {"event": event})
        messages.error(request, "Payment confirmation unavailable.")
        return redirect("events-list")

    def post(self, request: HttpRequest) -> HttpResponse:
        event = self._validate_event(request, request.POST)
        if event is None:
            return redirect("events-list")
        query = urlencode({"event": event.pk})
        return redirect(f"{reverse('payment-success')}?{query}")


@method_decorator(csrf_exempt, name="dispatch")
class PaymentFailView(View):
    """Handle SSLCommerz failure or cancellation callbacks safely via PRG."""

    def get(self, request: HttpRequest) -> HttpResponse:
        self._mark_failed(request, request.GET)
        messages.error(request, "Payment was not completed.")
        return render(request, "payment_fail.html")

    def post(self, request: HttpRequest) -> HttpResponse:
        self._mark_failed(request, request.POST)
        target = reverse("payment-fail")
        if tran_id := str(request.POST.get("tran_id", "")).strip():
            target = f"{target}?{urlencode({'tran_id': tran_id})}"
        return redirect(target)

    @staticmethod
    def _mark_failed(request: HttpRequest, payload: Any) -> None:
        actor = RoleService.require_user(request.user) if request.user.is_authenticated else None
        PaymentService().mark_failed(payload, actor=actor)


@method_decorator(
    [
        csrf_exempt,
        ratelimit(key="ip", rate=rate_setting("RATELIMIT_PAYMENT"), method="POST", block=True),
    ],
    name="dispatch",
)
class PaymentIPNView(View):
    """Handle server-to-server SSLCommerz Instant Payment Notifications."""

    def post(self, request: HttpRequest) -> HttpResponse:
        result = PaymentService().validate_callback(request.POST, require_ipn_signature=True)
        return (
            HttpResponse("IPN Processed", status=200)
            if result.success
            else HttpResponse("IPN Invalid", status=400)
        )
