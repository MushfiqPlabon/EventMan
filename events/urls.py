"""URL routing for the events application."""

from django.urls import URLPattern, path

from events.views import (
    AdminDashboardView,
    CategoryCreateView,
    CategoryDeleteView,
    CategoryListView,
    CategoryUpdateView,
    CheckoutView,
    ContactView,
    DashboardRedirectView,
    EventCreateView,
    EventDeleteView,
    EventDetailView,
    EventListView,
    EventUpdateView,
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
    StaticPageView,
)

urlpatterns: list[URLPattern] = [
    path("", HomeView.as_view(), name="home"),
    path("contact/", ContactView.as_view(), name="contact"),
    path("health/", HealthCheckView.as_view(), name="health_check"),
    # Informational pages
    path("about/", StaticPageView.as_view(), {"slug": "about"}, name="about"),
    path("features/", StaticPageView.as_view(), {"slug": "features"}, name="features"),
    path("security/", StaticPageView.as_view(), {"slug": "security"}, name="security"),
    path("privacy/", StaticPageView.as_view(), {"slug": "privacy"}, name="privacy"),
    path("terms/", StaticPageView.as_view(), {"slug": "terms"}, name="terms"),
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
    # Events & Attendance
    path("events/", EventListView.as_view(), name="event_list"),
    path("events/<int:pk>/", EventDetailView.as_view(), name="event_detail"),
    path("events/new/", EventCreateView.as_view(), name="event_create"),
    path("events/<int:pk>/edit/", EventUpdateView.as_view(), name="event_update"),
    path("events/<int:pk>/delete/", EventDeleteView.as_view(), name="event_delete"),
    path("events/<int:pk>/rsvp/", RSVPToggleView.as_view(), name="rsvp_toggle"),
    path("events/<int:pk>/checkout/", CheckoutView.as_view(), name="event_checkout"),
    path("events/<int:pk>/pay/", InitiatePaymentView.as_view(), name="initiate_payment"),
    # Categories
    path("categories/", CategoryListView.as_view(), name="category_list"),
    path("categories/new/", CategoryCreateView.as_view(), name="category_create"),
    path("categories/<int:pk>/edit/", CategoryUpdateView.as_view(), name="category_update"),
    path("categories/<int:pk>/delete/", CategoryDeleteView.as_view(), name="category_delete"),
    # Profile
    path("profile/", ProfileDetailView.as_view(), name="profile"),
    path("profile/edit/", ProfileUpdateView.as_view(), name="profile_update"),
    # Payments
    path("payments/success/", PaymentSuccessView.as_view(), name="payment_success"),
    path("payments/fail/", PaymentFailView.as_view(), name="payment_fail"),
    path("payments/ipn/", PaymentIPNView.as_view(), name="payment_ipn"),
]
