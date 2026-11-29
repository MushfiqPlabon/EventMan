"""URL routing for the events application using neapolitan CRUDView."""

from django.urls import URLPattern, path
from django.views.generic import TemplateView
from neapolitan.views import Role

from events.views import (
    AdminDashboardView,
    CategoryCRUDView,
    CheckoutView,
    ContactView,
    DashboardRedirectView,
    EventCRUDView,
    HealthCheckView,
    HomeView,
    InitiatePaymentView,
    OrganizerDashboardView,
    ParticipantDashboardView,
    ParticipantListView,
    PaymentFailView,
    PaymentIPNView,
    PaymentSuccessView,
    ProfileDetailView,
    ProfileUpdateView,
    RSVPToggleView,
)

urlpatterns: list[URLPattern] = [
    path("", HomeView.as_view(), name="home"),
    path("contact/", ContactView.as_view(), name="contact"),
    path("health/", HealthCheckView.as_view(), name="health_check"),
    # Informational pages
    *(
        path(f"{slug}/", TemplateView.as_view(template_name=f"pages/{slug}.html"), name=slug)
        for slug in ("about", "features", "security", "privacy", "terms")
    ),
    # Dashboards
    path("dashboard/", DashboardRedirectView.as_view(), name="dashboard_redirect"),
    path("dashboard/admin/", AdminDashboardView.as_view(), name="admin_dashboard"),
    path("dashboard/organizer/", OrganizerDashboardView.as_view(), name="organizer_dashboard"),
    path(
        "dashboard/participant/",
        ParticipantDashboardView.as_view(),
        name="participant_dashboard",
    ),
    path("participants/", ParticipantListView.as_view(), name="participant_list"),
    # Events & Categories (Neapolitan CRUD)
    *EventCRUDView.get_urls(),
    *CategoryCRUDView.get_urls(roles=(Role.LIST, Role.CREATE, Role.UPDATE, Role.DELETE)),
    # Attendance & Checkout
    path("events/<int:pk>/rsvp/", RSVPToggleView.as_view(), name="rsvp_toggle"),
    path("events/<int:pk>/checkout/", CheckoutView.as_view(), name="event_checkout"),
    path("events/<int:pk>/pay/", InitiatePaymentView.as_view(), name="initiate_payment"),
    # Profile
    path("profile/", ProfileDetailView.as_view(), name="profile"),
    path("profile/edit/", ProfileUpdateView.as_view(), name="profile_update"),
    # Payments
    path("payments/success/", PaymentSuccessView.as_view(), name="payment_success"),
    path("payments/fail/", PaymentFailView.as_view(), name="payment_fail"),
    path("payments/ipn/", PaymentIPNView.as_view(), name="payment_ipn"),
]
