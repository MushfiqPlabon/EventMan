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
    """Populate demo data in non-production environments using env-configured passwords."""

    help = "Populate demo data in non-production environments using env-configured passwords."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--allow-production", action="store_true")
        parser.add_argument("--skip-images", action="store_true")

    def _download_image(self, seed: str, width: int, height: int) -> ContentFile[bytes] | None:
        url = f"https://picsum.photos/seed/{seed}/{width}/{height}"
        try:
            with urlopen(Request(url, method="GET"), timeout=10) as resp:  # noqa: S310
                return ContentFile(resp.read()) if getattr(resp, "status", 200) == 200 else None
        except (OSError, URLError) as exc:
            self.stderr.write(self.style.WARNING(f"Image fetch skipped ({seed}): {exc}"))
            return None

    def _seed_users(self, passwords: dict[str, str], *, skip_images: bool) -> dict[str, AuthUser]:
        specs: list[tuple[str, str, str, str, bool, UserRole | None]] = [
            ("admin", "Admin", "User", "admin@example.com", True, None),
            ("organizer", "Alice", "Organizer", "alice@example.com", False, UserRole.ORGANIZER),
            (
                "participant",
                "Charlie",
                "Attendee",
                "charlie@example.com",
                False,
                UserRole.PARTICIPANT,
            ),
        ]
        users: dict[str, AuthUser] = {}
        for uname, fname, lname, email, is_admin, role in specs:
            user, created = User.objects.get_or_create(
                username=uname,
                defaults={
                    "email": email,
                    "first_name": fname,
                    "last_name": lname,
                    "is_staff": is_admin,
                    "is_superuser": is_admin,
                },
            )
            if created:
                user.set_password(passwords[uname])
                user.save()
                if role is not None:
                    RoleService.assign_role(user, role)
            if (
                not skip_images
                and not user.profile.profile_picture
                and (img := self._download_image(uname, 200, 200))
            ):
                user.profile.profile_picture.save(f"{uname}.jpg", img, save=True)
            users[uname] = user
        return users

    def _seed_events(
        self, users: dict[str, AuthUser], cats: dict[str, Category], *, skip_images: bool
    ) -> dict[str, Event]:
        today = timezone.localdate()
        events: dict[str, Event] = {}
        for name, cat, delta, price in (
            ("Future Tech Summit", cats["Conference"], 30, Decimal("99.99")),
            ("Free Community Meetup", cats["Meetup"], 5, Decimal("0.00")),
        ):
            ev, created = Event.objects.get_or_create(
                name=name,
                defaults={
                    "description": f"Curated demo event: {name}.",
                    "date": today + timedelta(days=delta),
                    "time": time(10, 0),
                    "location": "Dhaka Convention Hall",
                    "category": cat,
                    "organizer": users["organizer"],
                    "status": Event.Status.PUBLISHED,
                    "ticket_price": price,
                },
            )
            if created:
                ev.participants.add(users["participant"])
            if (
                not skip_images
                and not ev.image
                and (img := self._download_image(name.replace(" ", "_"), 600, 400))
            ):
                ev.image.save(f"{name.lower().replace(' ', '_')}.jpg", img, save=True)
            events[name] = ev
        return events

    def handle(self, *args: Any, **options: Any) -> None:  # noqa: ARG002
        if not settings.DEBUG and not options["allow_production"]:
            raise CommandError(
                "Refusing to run populate_demo_data when DEBUG=False without --allow-production."
            )
        passwords = {
            "admin": settings.DEMO_ADMIN_PASSWORD,
            "organizer": settings.DEMO_ORGANIZER_PASSWORD,
            "participant": settings.DEMO_PARTICIPANT_PASSWORD,
        }
        if missing := [k for k, v in passwords.items() if not v]:
            raise CommandError(
                "Missing required demo password environment variables: "
                + ", ".join(f"DEMO_{m.upper()}_PASSWORD" for m in missing)
            )
        skip_images = bool(options["skip_images"])
        users = self._seed_users(passwords, skip_images=skip_images)
        cats = {
            n: Category.objects.get_or_create(name=n)[0]
            for n in ("Conference", "Workshop", "Concert", "Meetup")
        }
        events = self._seed_events(users, cats, skip_images=skip_images)
        summit = events["Future Tech Summit"]
        _, pay_created = Payment.objects.get_or_create(
            user=users["participant"],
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
