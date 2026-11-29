"""Hardened management command to populate non-production demo records."""

from __future__ import annotations

import uuid
from datetime import time, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from events.models import Category, Event, Payment
from events.permissions import RoleService, UserRole

if TYPE_CHECKING:
    from django.contrib.auth.models import User as AuthUser

User = get_user_model()


class Command(BaseCommand):
    """Populate deterministic demo users, categories, events, and payments."""

    help = "Populate demo data in non-production environments using env-configured passwords."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--allow-production",
            action="store_true",
            help="Explicitly allow execution when DEBUG=False.",
        )
        parser.add_argument(
            "--skip-images",
            action="store_true",
            help="Skip downloading placeholder images from picsum.photos.",
        )

    def _require_passwords(self) -> dict[str, str]:
        passwords = {
            "admin": settings.DEMO_ADMIN_PASSWORD,
            "organizer": settings.DEMO_ORGANIZER_PASSWORD,
            "participant": settings.DEMO_PARTICIPANT_PASSWORD,
        }
        missing = [k for k, v in passwords.items() if not v]
        if missing:
            raise CommandError(
                "Missing required demo password environment variables: "
                + ", ".join(f"DEMO_{m.upper()}_PASSWORD" for m in missing)
            )
        return passwords

    def _download_image(self, seed: str, width: int, height: int) -> ContentFile[bytes] | None:
        url = f"https://picsum.photos/seed/{seed}/{width}/{height}"
        try:
            req = Request(url, method="GET")  # noqa: S310
            with urlopen(req, timeout=10) as response:  # noqa: S310
                if getattr(response, "status", 200) != 200:
                    return None
                payload: bytes = response.read()
        except (OSError, URLError) as exc:
            self.stderr.write(self.style.WARNING(f"Image fetch skipped ({seed}): {exc}"))
            return None
        return ContentFile(payload)

    def _ensure_users(self, passwords: dict[str, str], *, skip_images: bool) -> dict[str, Any]:
        specs: list[dict[str, Any]] = [
            {
                "username": "admin",
                "password": passwords["admin"],
                "first_name": "Admin",
                "last_name": "User",
                "email": "admin@example.com",
                "is_staff": True,
                "is_superuser": True,
                "role": None,
            },
            {
                "username": "organizer",
                "password": passwords["organizer"],
                "first_name": "Alice",
                "last_name": "Organizer",
                "email": "alice@example.com",
                "role": UserRole.ORGANIZER,
            },
            {
                "username": "participant",
                "password": passwords["participant"],
                "first_name": "Charlie",
                "last_name": "Attendee",
                "email": "charlie@example.com",
                "role": UserRole.PARTICIPANT,
            },
        ]
        created_users: dict[str, Any] = {}
        for spec in specs:
            user, created = User.objects.get_or_create(
                username=spec["username"],
                defaults={
                    "email": spec["email"],
                    "first_name": spec["first_name"],
                    "last_name": spec["last_name"],
                    "is_staff": spec.get("is_staff", False),
                    "is_superuser": spec.get("is_superuser", False),
                },
            )
            if created:
                user.set_password(spec["password"])
                user.save()
                if spec["role"] is not None:
                    RoleService.assign_role(user, spec["role"])
            if not skip_images and not user.profile.profile_picture:
                img = self._download_image(user.username, 200, 200)
                if img is not None:
                    user.profile.profile_picture.save(f"{user.username}.jpg", img, save=True)
            created_users[spec["username"]] = user
        return created_users

    def _ensure_events(
        self,
        users: dict[str, Any],
        categories: dict[str, Category],
        *,
        skip_images: bool,
    ) -> dict[str, Event]:
        today = timezone.localdate()
        specs: list[dict[str, Any]] = [
            {
                "name": "Future Tech Summit",
                "organizer": users["organizer"],
                "category": categories["Conference"],
                "date": today + timedelta(days=30),
                "price": Decimal("99.99"),
                "participants": [users["participant"]],
            },
            {
                "name": "Free Community Meetup",
                "organizer": users["organizer"],
                "category": categories["Meetup"],
                "date": today + timedelta(days=5),
                "price": Decimal("0.00"),
                "participants": [users["participant"]],
            },
        ]
        created_events: dict[str, Event] = {}
        for spec in specs:
            event, created = Event.objects.get_or_create(
                name=spec["name"],
                defaults={
                    "description": f"Curated demo event: {spec['name']}.",
                    "date": spec["date"],
                    "time": time(10, 0),
                    "location": "Dhaka Convention Hall",
                    "category": spec["category"],
                    "organizer": spec["organizer"],
                    "status": Event.Status.PUBLISHED,
                    "ticket_price": spec["price"],
                },
            )
            if created:
                event.participants.add(*spec["participants"])
            if not skip_images and not event.image:
                img = self._download_image(event.name.replace(" ", "_"), 600, 400)
                if img is not None:
                    event.image.save(
                        f"{event.name.lower().replace(' ', '_')}.jpg", img, save=True
                    )
            created_events[spec["name"]] = event
        return created_events

    def handle(self, *args: Any, **options: Any) -> None:  # noqa: ARG002
        if not settings.DEBUG and not options["allow_production"]:
            raise CommandError(
                "Refusing to run populate_demo_data when DEBUG=False without --allow-production."
            )

        passwords = self._require_passwords()
        skip_images = bool(options["skip_images"])

        users = self._ensure_users(passwords, skip_images=skip_images)
        categories = {
            name: Category.objects.get_or_create(name=name)[0]
            for name in ["Conference", "Workshop", "Concert", "Meetup"]
        }
        events = self._ensure_events(users, categories, skip_images=skip_images)

        summit = events["Future Tech Summit"]
        participant: AuthUser = users["participant"]
        _, pay_created = Payment.objects.get_or_create(
            user=participant,
            event=summit,
            status=Payment.Status.VALID,
            defaults={
                "amount": summit.ticket_price,
                "currency": settings.CURRENCY_CODE,
                "transaction_id": f"demo_{uuid.uuid4().hex[:16]}",
            },
        )
        if pay_created:
            summit.tickets_sold += 1
            summit.save(update_fields=["tickets_sold", "modified"])

        self.stdout.write(self.style.SUCCESS("Demo data populated successfully."))
