"""Declarative django-tables2 tables for dashboards and participant rosters."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, ClassVar

import django_tables2 as tables
from django.conf import settings
from django.contrib.auth import get_user_model

from events.models import Event, Payment

_NUMERIC_ATTRS: dict[str, dict[str, str]] = {
    "th": {"class": "text-right"},
    "td": {"class": "text-right tabular-nums whitespace-nowrap"},
}
_CURRENCY_ATTRS: dict[str, dict[str, str]] = {
    "th": {"class": "text-right"},
    "td": {"class": "text-right tabular-nums font-semibold whitespace-nowrap"},
}
_MONO_ATTRS: dict[str, dict[str, str]] = {
    "td": {"class": "font-mono text-xs text-muted-foreground whitespace-nowrap"},
}
_DATE_ATTRS: dict[str, dict[str, str]] = {
    "td": {"class": "tabular-nums text-muted-foreground whitespace-nowrap"},
}
_ACTIONS_ATTRS: dict[str, dict[str, str]] = {
    "th": {"class": "text-right"},
    "td": {"class": "text-right whitespace-nowrap"},
}


class CurrencyAmountColumn(tables.Column):  # type: ignore[misc]
    """Format monetary values using the configured currency symbol."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("attrs", _CURRENCY_ATTRS)
        super().__init__(*args, **kwargs)

    @staticmethod
    def format_amount(value: Decimal) -> str:
        return f"{settings.CURRENCY_SYMBOL}{value:.2f}"

    def render(self, value: Decimal) -> str:
        return self.format_amount(value)


class BasePaymentTable(tables.Table):  # type: ignore[misc]
    """Shared columns for payment ledgers."""

    transaction_id = tables.Column(attrs=_MONO_ATTRS)
    event = tables.LinkColumn(
        "events-detail",
        args=(tables.A("event__pk"),),
        attrs={"a": {"class": "font-medium text-foreground hover:text-primary hover:underline"}},
    )
    amount = CurrencyAmountColumn()
    status = tables.TemplateColumn(template_name="partials/_status_badge.html", orderable=False)
    created = tables.DateColumn(format="M d, Y", verbose_name="Date", attrs=_DATE_ATTRS)


class AdminPaymentTable(BasePaymentTable):
    """Platform-wide payment ledger for administrators."""

    customer = tables.Column(accessor="user", verbose_name="Customer")

    def render_customer(self, value: object) -> str:
        return str(getattr(value, "email", "") or getattr(value, "username", ""))

    class Meta:
        model = Payment
        fields: ClassVar[tuple[str, ...]] = (
            "transaction_id",
            "customer",
            "event",
            "amount",
            "status",
            "created",
        )
        empty_text = "No payments recorded yet."


class ParticipantPaymentTable(BasePaymentTable):
    """Personal payment history for participants."""

    class Meta:
        model = Payment
        fields: ClassVar[tuple[str, ...]] = (
            "event",
            "amount",
            "status",
            "transaction_id",
            "created",
        )
        empty_text = "You have not made any payments yet."


class OrganizerEventTable(tables.Table):  # type: ignore[misc]
    """Organizer event ledger with status badge and actions."""

    name = tables.LinkColumn(
        "events-detail",
        args=(tables.A("pk"),),
        attrs={"a": {"class": "font-medium text-foreground hover:text-primary hover:underline"}},
    )
    ticket_price = CurrencyAmountColumn(verbose_name="Price")
    tickets_sold = tables.Column(attrs=_NUMERIC_ATTRS)
    revenue = CurrencyAmountColumn(verbose_name="Revenue")
    status = tables.TemplateColumn(template_name="partials/_status_badge.html", orderable=False)
    actions = tables.TemplateColumn(
        template_name="partials/_organizer_event_actions.html",
        orderable=False,
        attrs=_ACTIONS_ATTRS,
    )

    def render_ticket_price(self, value: Decimal) -> str:
        return "Free" if value <= Decimal("0.00") else CurrencyAmountColumn.format_amount(value)

    class Meta:
        model = Event
        fields: ClassVar[tuple[str, ...]] = (
            "name",
            "ticket_price",
            "tickets_sold",
            "revenue",
            "status",
            "actions",
        )
        empty_text = "You have not created any events yet."


class ParticipantTable(tables.Table):  # type: ignore[misc]
    """Paginated attendee directory for organizers and admins."""

    full_name = tables.Column(accessor="get_full_name", verbose_name="Name", orderable=False)
    event_count = tables.Column(verbose_name="Events joined", attrs=_NUMERIC_ATTRS)
    roles = tables.ManyToManyColumn(
        accessor="groups",
        transform=lambda g: g.name,
        separator=", ",
        verbose_name="Roles",
        orderable=False,
    )

    class Meta:
        model = get_user_model()
        fields: ClassVar[tuple[str, ...]] = (
            "username",
            "email",
            "full_name",
            "event_count",
            "roles",
        )
        empty_text = "No participants found."
