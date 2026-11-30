"""Declarative django-filter FilterSet for EventMan."""

from __future__ import annotations

from typing import ClassVar

import django_filters
from django import forms
from django.db.models import QuerySet

from events.models import Category, Event, EventQuerySet


class EventFilterSet(django_filters.FilterSet):  # type: ignore[misc]
    """Filter published events by search term, category, and schedule window."""

    search = django_filters.CharFilter(
        method="filter_search",
        label="Search",
        widget=forms.TextInput(
            attrs={
                "type": "search",
                "placeholder": "Search by name, location, or description...",
            }
        ),
    )
    category = django_filters.ModelChoiceFilter(
        queryset=Category.objects.all(), empty_label="All Categories", label="Category"
    )
    date_filter = django_filters.ChoiceFilter(
        method="filter_date_scope",
        label="Schedule",
        empty_label="All Dates",
        choices=(("upcoming", "Upcoming"), ("today", "Today"), ("past", "Past")),
    )

    class Meta:
        model = Event
        fields: ClassVar[tuple[str, ...]] = ("search", "category", "date_filter")

    @staticmethod
    def filter_search(queryset: QuerySet[Event], name: str, value: str) -> QuerySet[Event]:  # noqa: ARG004
        return queryset.search(value) if isinstance(queryset, EventQuerySet) else queryset

    @staticmethod
    def filter_date_scope(queryset: QuerySet[Event], name: str, value: str) -> QuerySet[Event]:  # noqa: ARG004
        if not isinstance(queryset, EventQuerySet):
            return queryset
        scopes = {"upcoming": queryset.upcoming, "past": queryset.past, "today": queryset.today}
        return scopes[value]() if value in scopes else queryset
