"""URL routing for EventMan using Neapolitan CRUDView and django-health-check."""

from django.urls import URLPattern, path
from django.views.generic import TemplateView
from health_check.views import HealthCheckView
from neapolitan.views import Role

from events.views.account import ProfileDetailView, ProfileUpdateView
from events.views.catalog import CategoryCRUDView, EventCRUDView
from events.views.commerce import (
    CheckoutView,
    InitiatePaymentView,
    PaymentFailView,
    PaymentIPNView,
    PaymentSuccessView,
    RSVPToggleView,
)
from events.views.dashboards import (
    AdminDashboardView,
    DashboardRedirectView,
    OrganizerDashboardView,
    ParticipantDashboardView,
    ParticipantListView,
)
from events.views.public import ContactView, HomeView

urlpatterns: list[URLPattern] = [
    path("", HomeView.as_view(), name="home"),
    path("contact/", ContactView.as_view(), name="contact"),
    path(
        "health/",
        HealthCheckView.as_view(
            checks=("health_check.checks.Database", "health_check.checks.Cache")
        ),
        name="health-check",
    ),
    *(
        path(f"{slug}/", TemplateView.as_view(template_name=f"pages/{slug}.html"), name=slug)
        for slug in ("about", "features", "security", "privacy", "terms")
    ),
    path("dashboard/", DashboardRedirectView.as_view(), name="dashboard-redirect"),
    path("dashboard/admin/", AdminDashboardView.as_view(), name="admin-dashboard"),
    path("dashboard/organizer/", OrganizerDashboardView.as_view(), name="organizer-dashboard"),
    path(
        "dashboard/participant/",
        ParticipantDashboardView.as_view(),
        name="participant-dashboard",
    ),
    path("participants/", ParticipantListView.as_view(), name="participant-list"),
    *EventCRUDView.get_urls(),
    *CategoryCRUDView.get_urls(roles=(Role.LIST, Role.CREATE, Role.UPDATE, Role.DELETE)),
    path("events/<int:pk>/rsvp/", RSVPToggleView.as_view(), name="rsvp-toggle"),
    path("events/<int:pk>/checkout/", CheckoutView.as_view(), name="event-checkout"),
    path("events/<int:pk>/pay/", InitiatePaymentView.as_view(), name="initiate-payment"),
    path("profile/", ProfileDetailView.as_view(), name="profile"),
    path("profile/edit/", ProfileUpdateView.as_view(), name="profile-update"),
    path("payments/success/", PaymentSuccessView.as_view(), name="payment-success"),
    path("payments/fail/", PaymentFailView.as_view(), name="payment-fail"),
    path("payments/ipn/", PaymentIPNView.as_view(), name="payment-ipn"),
]
