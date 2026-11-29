"""Domain models and query sets for EventMan."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import Coalesce
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

User = get_user_model()


class TimestampedModel(models.Model):
    """Abstract base model providing creation and modification timestamps."""

    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Category(TimestampedModel):
    """Event category taxonomy."""

    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True, default="")

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class EventQuerySet(models.QuerySet["Event"]):
    """Composable query operations for Event records."""

    def published(self) -> EventQuerySet:
        """Return only published events."""
        return self.filter(status=Event.Status.PUBLISHED)

    def upcoming(self) -> EventQuerySet:
        """Return published events happening today or in the future."""
        return self.published().filter(date__gte=timezone.localdate())

    def past(self) -> EventQuerySet:
        """Return events whose date has passed."""
        return self.filter(date__lt=timezone.localdate())

    def today(self) -> EventQuerySet:
        """Return published events scheduled for today."""
        return self.published().filter(date=timezone.localdate())

    def with_revenue(self) -> EventQuerySet:
        """Annotate each event with its computed gross revenue."""
        return self.annotate(
            revenue=ExpressionWrapper(
                F("ticket_price") * F("tickets_sold"),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            )
        )

    def filtered(
        self,
        *,
        search: str = "",
        category_id: str = "",
        date_filter: str = "",
    ) -> EventQuerySet:
        """Apply customer search, category, and date window filters safely."""
        qs = self
        clean_search = search.strip()
        if clean_search:
            qs = qs.filter(
                Q(name__icontains=clean_search)
                | Q(description__icontains=clean_search)
                | Q(location__icontains=clean_search)
                | Q(category__name__icontains=clean_search)
            )

        if category_id.isdigit():
            qs = qs.filter(category_id=int(category_id))

        if date_filter == "upcoming":
            return qs.upcoming()
        if date_filter == "past":
            return qs.past()
        if date_filter == "today":
            return qs.today()
        return qs

    def aggregate_stats(self) -> dict[str, int | Decimal]:
        """Compute aggregate event count, tickets sold, and revenue in one SQL query."""
        result = self.aggregate(
            total_events=Count("id"),
            total_tickets_sold=Coalesce(Sum("tickets_sold"), 0),
            total_revenue=Coalesce(
                Sum(
                    F("ticket_price") * F("tickets_sold"),
                    output_field=DecimalField(max_digits=14, decimal_places=2),
                ),
                Decimal("0.00"),
            ),
        )
        return {
            "total_events": int(result["total_events"] or 0),
            "total_tickets_sold": int(result["total_tickets_sold"] or 0),
            "total_revenue": Decimal(result["total_revenue"] or Decimal("0.00")),
        }


class Event(TimestampedModel):
    """Core event entity supporting free RSVPs and ticketed admission."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        CANCELLED = "cancelled", "Cancelled"

    name = models.CharField(max_length=200)
    description = models.TextField()
    date = models.DateField()
    time = models.TimeField()
    location = models.CharField(max_length=255)
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    image = models.ImageField(upload_to="event_images/", blank=True, null=True)
    participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="events_joined",
        blank=True,
    )
    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="organized_events",
    )
    ticket_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    tickets_sold = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PUBLISHED,
    )

    objects = EventQuerySet.as_manager()

    class Meta:
        ordering = ["date", "time"]
        indexes = [
            models.Index(fields=["date", "status"]),
            models.Index(fields=["category", "status"]),
            models.Index(fields=["organizer", "status"]),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_free(self) -> bool:
        """Return True when the event requires no ticket purchase."""
        return self.ticket_price <= Decimal("0.00")

    @property
    def is_upcoming(self) -> bool:
        """Return True when the event is published and scheduled today or later."""
        return self.status == self.Status.PUBLISHED and self.date >= timezone.localdate()

    @property
    def is_past(self) -> bool:
        """Return True when the event date is strictly before today."""
        return self.date < timezone.localdate()

    @property
    def is_today(self) -> bool:
        """Return True when the event is published and scheduled for today."""
        return self.status == self.Status.PUBLISHED and self.date == timezone.localdate()


class Payment(TimestampedModel):
    """Monetary transaction state machine for ticket purchases."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        VALID = "valid", "Valid"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="payments",
    )
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="payments",
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    currency = models.CharField(max_length=10, default="BDT")
    transaction_id = models.CharField(max_length=100, unique=True)
    gateway_val_id = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    class Meta:
        ordering = ["-created"]
        indexes = [
            models.Index(fields=["user", "-created"]),
            models.Index(fields=["event", "status"]),
        ]

    def __str__(self) -> str:
        return f"Payment {self.transaction_id} ({self.event.name})"


class Profile(TimestampedModel):
    """Extended user profile details."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    profile_picture = models.ImageField(
        upload_to="profile_pictures/",
        blank=True,
        null=True,
    )
    phone_number = models.CharField(max_length=20, blank=True, default="")
    bio = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["user__first_name", "user__last_name"]

    def __str__(self) -> str:
        return f"{self.user.get_username()} Profile"


@receiver(post_save, sender=User)
def create_user_profile(
    sender: type[Any],  # noqa: ARG001
    instance: Any,
    created: bool,
    **kwargs: Any,
) -> None:
    """Create a Profile row automatically when a new User is persisted."""
    if created and not kwargs.get("raw", False):
        Profile.objects.get_or_create(user=instance)
