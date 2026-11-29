"""Django admin registrations for EventMan."""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.contrib import admin

from .models import Category, Event, Payment, Profile

if TYPE_CHECKING:
    _CategoryAdminBase = admin.ModelAdmin[Category]
    _EventAdminBase = admin.ModelAdmin[Event]
    _PaymentAdminBase = admin.ModelAdmin[Payment]
    _ProfileAdminBase = admin.ModelAdmin[Profile]
else:
    _CategoryAdminBase = admin.ModelAdmin
    _EventAdminBase = admin.ModelAdmin
    _PaymentAdminBase = admin.ModelAdmin
    _ProfileAdminBase = admin.ModelAdmin


@admin.register(Category)
class CategoryAdmin(_CategoryAdminBase):
    list_display = ("name", "created", "modified")
    search_fields = ("name", "description")
    list_filter = ("created", "modified")
    readonly_fields = ("created", "modified")


@admin.register(Event)
class EventAdmin(_EventAdminBase):
    list_display = (
        "name",
        "category",
        "organizer",
        "date",
        "ticket_price",
        "tickets_sold",
        "status",
    )
    list_filter = ("status", "category", "date", "created")
    search_fields = ("name", "description", "location", "organizer__username")
    readonly_fields = ("created", "modified", "tickets_sold")
    filter_horizontal = ("participants",)
    date_hierarchy = "date"


@admin.register(Payment)
class PaymentAdmin(_PaymentAdminBase):
    list_display = ("transaction_id", "user", "event", "amount", "currency", "status", "created")
    list_filter = ("status", "currency", "created")
    search_fields = ("transaction_id", "gateway_val_id", "user__username", "event__name")
    readonly_fields = ("created", "modified")
    date_hierarchy = "created"


@admin.register(Profile)
class ProfileAdmin(_ProfileAdminBase):
    list_display = ("user", "phone_number", "created")
    list_filter = ("created", "modified")
    search_fields = ("user__username", "user__email", "phone_number")
    readonly_fields = ("created", "modified")


admin.site.site_header = "EventMan Administration"
admin.site.site_title = "EventMan Admin"
admin.site.index_title = "EventMan Control Panel"
