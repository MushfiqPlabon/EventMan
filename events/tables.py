"""Declarative django-tables2 tables for dashboards and participant rosters."""

from __future__ import annotations

from decimal import Decimal

import django_tables2 as tables
from django.conf import settings
from django.contrib.auth import get_user_model

from events.models import Event, Payment

User = get_user_model()


class CurrencyAmountColumn(tables.Column):  # type: ignore[misc]
    """Format numeric amounts with the env-configured currency symbol."""

    def render(self, value: Decimal) -> str:
        return f"{settings.CURRENCY_SYMBOL}{value:.2f}"


class BasePaymentTable(tables.Table):  # type: ignore[misc]
    """Shared columns for payment ledgers."""

    event = tables.LinkColumn("events-detail", args=[tables.A("event__pk")])
    amount = CurrencyAmountColumn()
    status = tables.TemplateColumn(
        template_name="partials/_payment_status_badge.html", orderable=False
    )
    created = tables.DateColumn(format="M d, Y", verbose_name="Date")


class AdminPaymentTable(BasePaymentTable):
    """Platform-wide payment ledger for administrators."""

    customer = tables.Column(accessor="user", verbose_name="Customer")

    def render_customer(self, value: object) -> str:
        email = str(getattr(value, "email", "") or "")
        return email or str(getattr(value, "username", ""))

    class Meta:
        model = Payment
        fields = ("transaction_id", "customer", "event", "amount", "status", "created")
        empty_text = "No payments recorded yet."


class ParticipantPaymentTable(BasePaymentTable):
    """Personal payment history for participants."""

    class Meta:
        model = Payment
        fields = ("event", "amount", "status", "transaction_id", "created")
        empty_text = "You have not made any payments yet."


class OrganizerEventTable(tables.Table):  # type: ignore[misc]
    """Organizer event performance table with status badge and actions."""

    name = tables.LinkColumn("events-detail", args=[tables.A("pk")])
    ticket_price = CurrencyAmountColumn(verbose_name="Price")
    revenue = CurrencyAmountColumn(verbose_name="Revenue")
    status = tables.TemplateColumn(
        template_name="partials/_event_status_badge.html", orderable=False
    )
    actions = tables.TemplateColumn(
        template_name="partials/_organizer_event_actions.html",
        orderable=False,
        attrs={
            "th": {"class": "px-5 py-3 text-right"},
            "td": {"class": "px-5 py-3 text-right whitespace-nowrap space-x-3"},
        },
    )

    def render_ticket_price(self, value: Decimal) -> str:
        return "Free" if value <= Decimal("0.00") else f"{settings.CURRENCY_SYMBOL}{value:.2f}"

    class Meta:
        model = Event
        fields = ("name", "ticket_price", "tickets_sold", "revenue", "status", "actions")
        empty_text = "You have not created any events yet."


class ParticipantTable(tables.Table):  # type: ignore[misc]
    """Paginated attendee directory for organizers and admins."""

    full_name = tables.Column(accessor="get_full_name", verbose_name="Name", orderable=False)
    event_count = tables.Column(verbose_name="Events Joined")
    roles = tables.ManyToManyColumn(
        accessor="groups",
        transform=lambda g: g.name,
        separator=", ",
        verbose_name="Roles",
        orderable=False,
    )

    class Meta:
        model = User
        fields = ("username", "email", "full_name", "event_count", "roles")
        empty_text = "No participants found."
