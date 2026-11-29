"""Analytics and cache-backed statistics service."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache

from events.models import Category, Event

if TYPE_CHECKING:
    from django.contrib.auth.models import User as AuthUser

logger = logging.getLogger(__name__)
User = get_user_model()


@dataclass(frozen=True)
class HomepageStats:
    """Public platform summary statistics."""

    total_events: int
    total_categories: int
    total_tickets_sold: int


@dataclass(frozen=True)
class AdminStats:
    """Platform-wide statistics restricted to administrators."""

    total_revenue: Decimal
    total_tickets_sold: int
    total_events: int
    total_users: int


@dataclass(frozen=True)
class OrganizerStats:
    """Statistics scoped strictly to a single organizer's events."""

    total_revenue: Decimal
    total_tickets_sold: int
    upcoming_events_count: int


class AnalyticsService:
    """Aggregated SQL metrics and resilient view-counter tracking."""

    HOMEPAGE_CACHE_KEY = "stats:homepage"

    @classmethod
    def homepage_stats(cls) -> HomepageStats:
        """Return cached public homepage stats with graceful cache fallback."""
        try:
            cached = cache.get(cls.HOMEPAGE_CACHE_KEY)
            if isinstance(cached, HomepageStats):
                return cached
        except Exception as exc:
            logger.warning("Cache read failed for %s: %s", cls.HOMEPAGE_CACHE_KEY, exc)

        agg = Event.objects.published().aggregate_stats()
        stats = HomepageStats(
            total_events=int(agg["total_events"]),
            total_categories=Category.objects.count(),
            total_tickets_sold=int(agg["total_tickets_sold"]),
        )
        try:
            cache.set(cls.HOMEPAGE_CACHE_KEY, stats, timeout=settings.CACHE_TTL_STATS)
        except Exception as exc:
            logger.warning("Cache write failed for %s: %s", cls.HOMEPAGE_CACHE_KEY, exc)
        return stats

    @staticmethod
    def admin_stats() -> AdminStats:
        """Compute platform-wide admin metrics via single SQL aggregation."""
        agg = Event.objects.aggregate_stats()
        return AdminStats(
            total_revenue=Decimal(agg["total_revenue"]),
            total_tickets_sold=int(agg["total_tickets_sold"]),
            total_events=int(agg["total_events"]),
            total_users=User.objects.count(),
        )

    @staticmethod
    def organizer_stats(organizer: AuthUser) -> OrganizerStats:
        """Compute event metrics scoped to one organizer."""
        qs = Event.objects.filter(organizer=organizer)
        agg = qs.aggregate_stats()
        return OrganizerStats(
            total_revenue=Decimal(agg["total_revenue"]),
            total_tickets_sold=int(agg["total_tickets_sold"]),
            upcoming_events_count=qs.upcoming().count(),
        )

    @staticmethod
    def record_and_get_event_views(event_id: int) -> int:
        """Atomically increment and return an event's cached view count."""
        key = f"event_views:{event_id}"
        try:
            cache.add(key, 0, timeout=settings.CACHE_TTL_EVENT_VIEWS)
            return int(cache.incr(key))
        except Exception as exc:
            logger.warning("View counter unavailable for event %s: %s", event_id, exc)
            return 0
