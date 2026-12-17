"""Event and category catalog views built on Neapolitan CRUDView."""

from __future__ import annotations

from typing import Any, ClassVar, cast

from django.conf import settings
from django.db.models import Count, Q, QuerySet
from django.urls import reverse
from neapolitan.views import Role

from events.filters import EventFilterSet
from events.forms import CategoryForm, EventForm
from events.models import Category, Event
from events.permissions import RoleService
from events.services import AnalyticsService
from events.views.mixins import ManagedCRUDView


class EventCRUDView(ManagedCRUDView):
    """Full Event lifecycle: public listing/detail + owner/admin mutations."""

    model = Event
    form_class = EventForm
    filterset_class = EventFilterSet
    url_base = "events"
    owner_field: ClassVar[str] = "organizer"
    create_message: ClassVar[str] = "Event created successfully."
    update_message: ClassVar[str] = "Event updated successfully."
    delete_message: ClassVar[str] = "Event deleted successfully."

    def get_paginate_by(self) -> int:
        return int(settings.EVENTS_PER_PAGE)

    def get_queryset(self) -> QuerySet[Event]:
        base = Event.objects.select_related("category", "organizer")
        if self.role == Role.LIST:
            return base.published().order_by("date", "time")
        if self.role == Role.DETAIL:
            user = self.request.user
            if RoleService.is_admin(user):
                return base
            if user.is_authenticated:
                return base.filter(Q(status=Event.Status.PUBLISHED) | Q(organizer=user))
            return base.published()
        return base

    def get_template_names(self) -> list[str]:
        if self.role == Role.LIST and getattr(self.request, "htmx", False):
            return ["events/event_list.html#event_grid"]
        return super().get_template_names()

    @staticmethod
    def _list_filter_context() -> dict[str, Any]:
        return {
            "filter_categories": list(
                Category.objects.annotate(
                    event_count=Count("event", filter=Q(event__status=Event.Status.PUBLISHED))
                )
                .filter(event_count__gt=0)
                .order_by("name")
            ),
            "schedule_choices": (
                ("", "All dates"),
                ("upcoming", "Upcoming"),
                ("today", "Today"),
                ("past", "Past"),
            ),
        }

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = cast(dict[str, Any], super().get_context_data(**kwargs))
        if self.role == Role.LIST:
            context.update(self._list_filter_context())
        elif self.role == Role.DETAIL:
            event = cast(Event, self.object)
            user = self.request.user
            limit = int(settings.RECENT_PARTICIPANTS_LIMIT)
            count = event.participants.count()
            recent = list(
                event.participants.only("id", "username", "first_name", "last_name").order_by("id")[
                    :limit
                ]
            )
            context.update(
                {
                    "view_count": AnalyticsService.record_and_get_event_views(event.pk),
                    "participant_count": count,
                    "recent_participants": recent,
                    "extra_participants_count": max(count - len(recent), 0),
                    "is_attending": user.is_authenticated
                    and event.participants.filter(pk=user.pk).exists(),
                    "can_manage": RoleService.can_manage_object(user, event.organizer_id),
                }
            )
        elif self.role == Role.DELETE:
            event = cast(Event, self.object)
            context.update(
                {
                    "delete_title": "Delete event",
                    "delete_action": "Delete event",
                    "delete_message": (
                        f'Delete "{event.name}"? This permanently removes the listing '
                        "and its registered attendee roster."
                    ),
                    "cancel_url": reverse("events-detail", kwargs={"pk": event.pk}),
                }
            )
        return context


class CategoryCRUDView(ManagedCRUDView):
    """Public category listing with owner/admin-scoped mutations."""

    model = Category
    form_class = CategoryForm
    url_base = "categories"
    owner_field: ClassVar[str] = "owner"
    create_message: ClassVar[str] = "Category created successfully."
    update_message: ClassVar[str] = "Category updated successfully."
    delete_message: ClassVar[str] = "Category deleted successfully."

    def get_queryset(self) -> QuerySet[Category]:
        return (
            Category.objects.select_related("owner")
            .annotate(event_count=Count("event", filter=Q(event__status=Event.Status.PUBLISHED)))
            .order_by("name")
        )

    def get_success_url(self) -> str:
        return reverse("categories-list")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = cast(dict[str, Any], super().get_context_data(**kwargs))
        context["can_create_categories"] = RoleService.is_organizer(self.request.user)
        if self.role == Role.DELETE:
            category = cast(Category, self.object)
            context.update(
                {
                    "delete_title": "Delete category",
                    "delete_action": "Delete category",
                    "delete_message": (
                        f'Delete category "{category.name}"? Assigned events will become '
                        "uncategorized."
                    ),
                    "cancel_url": reverse("categories-list"),
                }
            )
        return context
