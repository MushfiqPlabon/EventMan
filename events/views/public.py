"""Public landing, contact inquiry, and health-check views."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from django.conf import settings
from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.tasks.base import TaskResultStatus
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.generic import FormView, TemplateView, View
from django_ratelimit.decorators import ratelimit

from events.forms import ContactForm
from events.models import Event
from events.services import AnalyticsService, NotificationDeliveryError, NotificationService
from events.views.mixins import HtmxPartialMixin, rate_setting


class HomeView(HtmxPartialMixin, TemplateView):
    """Public landing page with featured upcoming events and cached platform metrics."""

    template_name = "home.html"
    partial_map: ClassVar[Mapping[str, str]] = {"live_stats": "live_stats"}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["stats"] = AnalyticsService.homepage_stats()
        if not self.is_htmx():
            limit = int(settings.FEATURED_EVENTS_LIMIT)
            context["featured_events"] = (
                Event.objects.upcoming().select_related("category")[:limit]
            )
        return context


@method_decorator(
    ratelimit(key="ip", rate=rate_setting("RATELIMIT_CONTACT"), method="POST", block=True),
    name="post",
)
class ContactView(SuccessMessageMixin[ContactForm], FormView[ContactForm]):
    """Rate-limited contact inquiry form offloading outbound email to django.tasks."""

    template_name = "contact.html"
    form_class = ContactForm
    success_url = reverse_lazy("contact")
    success_message = "Inquiry submitted. Our support team will respond via email."

    def form_valid(self, form: ContactForm) -> HttpResponse:
        try:
            task_result = NotificationService().enqueue_contact_inquiry(
                name=str(form.cleaned_data["name"]),
                email=str(form.cleaned_data["email"]),
                subject=str(form.cleaned_data["subject"]),
                message=str(form.cleaned_data["message"]),
            )
        except NotificationDeliveryError as exc:
            messages.error(self.request, str(exc))
            return self.form_invalid(form)

        if task_result.status == TaskResultStatus.FAILED:
            messages.error(self.request, "Unable to deliver message at this time.")
            return self.form_invalid(form)
        return super().form_valid(form)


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
