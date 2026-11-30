"""Domain-sliced class-based views for EventMan."""

from .account import ProfileDetailView, ProfileUpdateView
from .catalog import CategoryCRUDView, EventCRUDView
from .commerce import (
    CheckoutView,
    InitiatePaymentView,
    PaymentFailView,
    PaymentIPNView,
    PaymentSuccessView,
    RSVPToggleView,
)
from .dashboards import (
    AdminDashboardView,
    DashboardRedirectView,
    OrganizerDashboardView,
    ParticipantDashboardView,
    ParticipantListView,
)
from .errors import (
    bad_request_view,
    page_not_found_view,
    permission_denied_view,
    ratelimited_handler,
    server_error_view,
)
from .public import ContactView, HealthCheckView, HomeView

__all__ = [
    "AdminDashboardView",
    "CategoryCRUDView",
    "CheckoutView",
    "ContactView",
    "DashboardRedirectView",
    "EventCRUDView",
    "HealthCheckView",
    "HomeView",
    "InitiatePaymentView",
    "OrganizerDashboardView",
    "ParticipantDashboardView",
    "ParticipantListView",
    "PaymentFailView",
    "PaymentIPNView",
    "PaymentSuccessView",
    "ProfileDetailView",
    "ProfileUpdateView",
    "RSVPToggleView",
    "bad_request_view",
    "page_not_found_view",
    "permission_denied_view",
    "ratelimited_handler",
    "server_error_view",
]
