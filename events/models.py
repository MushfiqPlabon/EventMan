"""Domain models, validators, query sets, and profile provisioning for EventMan."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.postgres.search import SearchQuery, SearchVector
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import connection, models
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import Coalesce
from django.db.models.signals import post_save
from django.utils import timezone
from django.utils.deconstruct import deconstructible

if TYPE_CHECKING:
    from django.db.models.fields.files import FieldFile

User = get_user_model()
_MIB_DIVISOR = 1024 * 1024


def _default_currency() -> str:
    """Return the environment-configured ISO currency code."""
    return str(settings.CURRENCY_CODE)


@deconstructible
class MaxFileSizeValidator:
    """Validate that an uploaded file does not exceed MAX_UPLOAD_IMAGE_BYTES."""

    def __call__(self, value: FieldFile | None) -> None:
        if not value:
            return
        max_bytes = int(settings.MAX_UPLOAD_IMAGE_BYTES)
        file_size = getattr(value, "size", 0) or 0
        if file_size > max_bytes:
            limit_mb = max_bytes / _MIB_DIVISOR
            raise ValidationError(
                f"File size exceeds the maximum permitted limit of {limit_mb:.1f} MiB."
            )

    def __eq__(self, other: object) -> bool:
        return isinstance(other, MaxFileSizeValidator)


class TimestampedModel(models.Model):
    """Abstract base model providing creation and modification timestamps."""

    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Category(TimestampedModel):
    """Event category taxonomy owned by an organizer or administrator."""

    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True, default="")
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="owned_categories",
    )

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ("name",)
        indexes = (models.Index(fields=("owner",)),)

    def __str__(self) -> str:
        return self.name


class EventQuerySet(models.QuerySet["Event"]):
    """Composable query operations for Event records."""

    def published(self) -> EventQuerySet:
        return self.filter(status=Event.Status.PUBLISHED)

    def upcoming(self) -> EventQuerySet:
        return self.published().filter(date__gte=timezone.localdate())

    def past(self) -> EventQuerySet:
        return self.filter(date__lt=timezone.localdate())

    def today(self) -> EventQuerySet:
        return self.published().filter(date=timezone.localdate())

    def with_revenue(self) -> EventQuerySet:
        return self.annotate(
            revenue=ExpressionWrapper(
                F("ticket_price") * F("tickets_sold"),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            )
        )

    def search(self, term: str) -> EventQuerySet:
        clean = term.strip()
        if not clean:
            return self
        if connection.vendor == "postgresql":
            vector = SearchVector("name", "description", "location", "category__name")
            return self.annotate(_search_vec=vector).filter(_search_vec=SearchQuery(clean))
        return self.filter(
            Q(name__icontains=clean)
            | Q(description__icontains=clean)
            | Q(location__icontains=clean)
            | Q(category__name__icontains=clean)
        )

    def filtered(
        self, *, search: str = "", category_id: str = "", date_filter: str = ""
    ) -> EventQuerySet:
        qs = self.search(search)
        if category_id.isdigit():
            qs = qs.filter(category_id=int(category_id))
        date_scopes = {"upcoming": qs.upcoming, "past": qs.past, "today": qs.today}
        return date_scopes[date_filter]() if date_filter in date_scopes else qs

    def aggregate_stats(self) -> dict[str, int | Decimal]:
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
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True)
    image = models.ImageField(
        upload_to="event_images/",
        blank=True,
        null=True,
        validators=(MaxFileSizeValidator(),),
    )
    participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name="events_joined", blank=True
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
        validators=(MinValueValidator(Decimal("0.00")),),
    )
    tickets_sold = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PUBLISHED)

    objects = EventQuerySet.as_manager()

    class Meta:
        ordering = ("date", "time")
        indexes = (
            models.Index(fields=("date", "status")),
            models.Index(fields=("category", "status")),
            models.Index(fields=("organizer", "status")),
            models.Index(fields=("status",)),
            models.Index(fields=("name",)),
            models.Index(fields=("location",)),
        )
        constraints = (
            models.CheckConstraint(
                condition=Q(ticket_price__gte=Decimal("0.00")),
                name="event_ticket_price_non_negative",
            ),
        )

    def __str__(self) -> str:
        return self.name

    @property
    def is_free(self) -> bool:
        return self.ticket_price <= Decimal("0.00")

    @property
    def is_upcoming(self) -> bool:
        return self.status == self.Status.PUBLISHED and self.date >= timezone.localdate()

    @property
    def is_past(self) -> bool:
        return self.date < timezone.localdate()


class Payment(TimestampedModel):
    """Monetary transaction state machine for ticket purchases."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        VALID = "valid", "Valid"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payments"
    )
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=(MinValueValidator(Decimal("0.01")),),
    )
    currency = models.CharField(max_length=10, default=_default_currency)
    transaction_id = models.CharField(max_length=100, unique=True)
    gateway_val_id = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)

    class Meta:
        ordering = ("-created",)
        indexes = (
            models.Index(fields=("user", "-created")),
            models.Index(fields=("event", "status")),
            models.Index(fields=("status",)),
        )
        constraints = (
            models.CheckConstraint(
                condition=Q(amount__gte=Decimal("0.01")),
                name="payment_amount_positive",
            ),
            models.UniqueConstraint(
                fields=("user", "event"),
                condition=Q(status="valid"),
                name="unique_valid_payment_per_user_event",
            ),
        )

    def __str__(self) -> str:
        return f"Payment {self.transaction_id} (event_id={self.event_id})"


class Profile(TimestampedModel):
    """Extended user profile details."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    profile_picture = models.ImageField(
        upload_to="profile_pictures/",
        blank=True,
        null=True,
        validators=(MaxFileSizeValidator(),),
    )
    phone_number = models.CharField(max_length=20, blank=True, default="")
    bio = models.TextField(blank=True, default="")

    class Meta:
        ordering = ("user__first_name", "user__last_name")

    def __str__(self) -> str:
        return f"{self.user.get_username()} Profile"


class ProfileProvisioner:
    """Signal coordinator that creates a Profile when a User is first saved."""

    @classmethod
    def handle_user_saved(
        cls,
        sender: type[Any],  # noqa: ARG003
        instance: Any,
        created: bool,
        **kwargs: Any,
    ) -> None:
        if created and not kwargs.get("raw", False):
            Profile.objects.get_or_create(user=instance)

    @classmethod
    def connect(cls) -> None:
        post_save.connect(
            cls.handle_user_saved,
            sender=User,
            weak=False,
            dispatch_uid="events_provision_user_profile",
        )
