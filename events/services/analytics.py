"""Analytics and cache-backed statistics service."""

from __future__ import annotations

import logging
from collections.abc import Callable
from decimal import Decimal
from typing import TYPE_CHECKING, Any, TypedDict, TypeVar, cast

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import InvalidCacheBackendError, cache
from redis.exceptions import RedisError

from events.models import Category, Event

if TYPE_CHECKING:
    from django.contrib.auth.models import User as AuthUser

logger = logging.getLogger(__name__)
User = get_user_model()
_StatsT = TypeVar("_StatsT", bound="HomepageStats | AdminStats | OrganizerStats")
_CACHE_ERRORS = (RedisError, InvalidCacheBackendError, OSError, ValueError, TypeError)


class HomepageStats(TypedDict):
    total_events: int
    total_categories: int
    total_tickets_sold: int


class AdminStats(TypedDict):
    total_revenue: Decimal
    total_tickets_sold: int
    total_events: int
    total_users: int


class OrganizerStats(TypedDict):
    total_revenue: Decimal
    total_tickets_sold: int
    upcoming_events_count: int


class AnalyticsService:
    """Aggregated SQL metrics with cached read-through and resilient view counters."""

    HOMEPAGE_CACHE_KEY = "stats:homepage"
    ADMIN_CACHE_KEY = "stats:admin"

    @classmethod
    def _read_through(
        cls, key: str, keys: tuple[str, ...], builder: Callable[[], _StatsT]
    ) -> _StatsT:
        try:
            cached: object = cache.get(key)
            if isinstance(cached, dict) and all(k in cached for k in keys):
                decoded: dict[str, Any] = {
                    k: (Decimal(str(cached[k])) if k == "total_revenue" else int(str(cached[k])))
                    for k in keys
                }
                return cast(_StatsT, decoded)
        except _CACHE_ERRORS as exc:
            logger.warning("Cache read failed for %s: %s", key, exc)

        fresh = builder()
        try:
            cache.set(key, fresh, timeout=settings.CACHE_TTL_STATS)
        except _CACHE_ERRORS as exc:
            logger.warning("Cache write failed for %s: %s", key, exc)
        return fresh

    @classmethod
    def homepage_stats(cls) -> HomepageStats:
        return cls._read_through(
            cls.HOMEPAGE_CACHE_KEY,
            ("total_events", "total_categories", "total_tickets_sold"),
            lambda: HomepageStats(
                **cls._homepage_agg(),
            ),
        )

    @staticmethod
    def _homepage_agg() -> HomepageStats:
        agg = Event.objects.published().aggregate_stats()
        return HomepageStats(
            total_events=int(agg["total_events"]),
            total_categories=Category.objects.count(),
            total_tickets_sold=int(agg["total_tickets_sold"]),
        )

    @classmethod
    def admin_stats(cls) -> AdminStats:
        def _build() -> AdminStats:
            agg = Event.objects.aggregate_stats()
            return AdminStats(
                total_revenue=Decimal(agg["total_revenue"]),
                total_tickets_sold=int(agg["total_tickets_sold"]),
                total_events=int(agg["total_events"]),
                total_users=User.objects.count(),
            )

        return cls._read_through(
            cls.ADMIN_CACHE_KEY,
            ("total_revenue", "total_tickets_sold", "total_events", "total_users"),
            _build,
        )

    @classmethod
    def organizer_stats(cls, organizer: AuthUser) -> OrganizerStats:
        def _build() -> OrganizerStats:
            qs = Event.objects.filter(organizer=organizer)
            agg = qs.aggregate_stats()
            return OrganizerStats(
                total_revenue=Decimal(agg["total_revenue"]),
                total_tickets_sold=int(agg["total_tickets_sold"]),
                upcoming_events_count=qs.upcoming().count(),
            )

        return cls._read_through(
            f"stats:organizer:{organizer.pk}",
            ("total_revenue", "total_tickets_sold", "upcoming_events_count"),
            _build,
        )

    @classmethod
    def invalidate_stats(cls, *, organizer_id: int | None = None) -> None:
        keys = [cls.HOMEPAGE_CACHE_KEY, cls.ADMIN_CACHE_KEY]
        if organizer_id is not None:
            keys.append(f"stats:organizer:{organizer_id}")
        try:
            cache.delete_many(keys)
        except _CACHE_ERRORS as exc:
            logger.warning("Cache invalidation failed for %s: %s", keys, exc)

    @staticmethod
    def record_and_get_event_views(event_id: int) -> int:
        key = f"event_views:{event_id}"
        try:
            cache.add(key, 0, timeout=settings.CACHE_TTL_EVENT_VIEWS)
            return int(cache.incr(key))
        except _CACHE_ERRORS as exc:
            logger.warning("View counter unavailable for event %s: %s", event_id, exc)
            return 0
