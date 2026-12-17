"""Django admin registrations for EventMan."""

from django.conf import settings
from django.contrib import admin

from .models import Category, Event, Payment, Profile


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin[Category]):
    list_display = ("name", "owner", "created", "modified")
    list_filter = ("owner",)
    search_fields = ("name", "description", "owner__username")
    readonly_fields = ("created", "modified")


@admin.register(Event)
class EventAdmin(admin.ModelAdmin[Event]):
    list_display = (
        "name",
        "category",
        "organizer",
        "date",
        "ticket_price",
        "tickets_sold",
        "status",
    )
    list_filter = ("status", "category", "date")
    search_fields = ("name", "description", "location", "organizer__username")
    readonly_fields = ("created", "modified", "tickets_sold")
    filter_horizontal = ("participants",)
    date_hierarchy = "date"


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin[Payment]):
    list_display = ("transaction_id", "user", "event", "amount", "currency", "status", "created")
    list_filter = ("status", "currency", "created")
    search_fields = ("transaction_id", "gateway_val_id", "user__username", "event__name")
    readonly_fields = ("created", "modified")


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin[Profile]):
    list_display = ("user", "phone_number", "created")
    search_fields = ("user__username", "user__email", "phone_number")
    readonly_fields = ("created", "modified")


admin.site.site_header = f"{settings.SITE_NAME} Administration"
admin.site.site_title = f"{settings.SITE_NAME} Admin"
admin.site.index_title = f"{settings.SITE_NAME} Control Panel"
