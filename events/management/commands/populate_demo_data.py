"""Hardened management command to populate non-production demo records."""

from __future__ import annotations

import uuid
from datetime import time, timedelta
from decimal import Decimal
from http import HTTPStatus
from typing import TYPE_CHECKING, Any
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from events.models import Category, Event, Payment
from events.permissions import RoleService, UserRole

if TYPE_CHECKING:
    from django.contrib.auth.models import User as AuthUser

User = get_user_model()
_AVATAR_SIZE = (200, 200)
_BANNER_SIZE = (600, 400)


class Command(BaseCommand):
    """Populate demo data in non-production environments using env-configured values."""

    help = "Populate demo data in non-production environments using env-configured values."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--allow-production", action="store_true")
        parser.add_argument("--skip-images", action="store_true")

    def _download_image(self, seed: str, width: int, height: int) -> ContentFile[bytes] | None:
        base_url = str(settings.DEMO_IMAGE_BASE_URL).rstrip("/")
        url = f"{base_url}/{seed}/{width}/{height}"
        if urlparse(url).scheme != "https":
            self.stderr.write(self.style.WARNING(f"Skipped non-HTTPS image URL: {url}"))
            return None
        max_bytes = int(settings.MAX_REMOTE_DOWNLOAD_BYTES)
        timeout = int(settings.DEMO_IMAGE_TIMEOUT_SECONDS)
        try:
            with urlopen(Request(url, method="GET"), timeout=timeout) as resp:  # noqa: S310
                if getattr(resp, "status", HTTPStatus.OK) != HTTPStatus.OK:
                    return None
                payload = resp.read(max_bytes + 1)
                return ContentFile(payload) if len(payload) <= max_bytes else None
        except (OSError, URLError) as exc:
            self.stderr.write(self.style.WARNING(f"Image fetch skipped ({seed}): {exc}"))
            return None

    def _attach_avatar(self, user: AuthUser, uname: str, *, skip_images: bool) -> None:
        if skip_images or user.profile.profile_picture:
            return
        if img := self._download_image(uname, *_AVATAR_SIZE):
            user.profile.profile_picture.save(f"{uname}.jpg", img, save=True)

    def _seed_users(self, passwords: dict[str, str], *, skip_images: bool) -> dict[str, AuthUser]:
        domain = str(settings.DEMO_EMAIL_DOMAIN)
        specs: tuple[tuple[str, str, str, str, bool, UserRole | None], ...] = (
            ("admin", "Admin", "User", f"admin@{domain}", True, None),
            ("organizer", "Alice", "Organizer", f"alice@{domain}", False, UserRole.ORGANIZER),
            (
                "participant",
                "Charlie",
                "Attendee",
                f"charlie@{domain}",
                False,
                UserRole.PARTICIPANT,
            ),
        )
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
            self._attach_avatar(user, uname, skip_images=skip_images)
            users[uname] = user
        return users

    def _attach_banner(self, event: Event, name: str, *, skip_images: bool) -> None:
        if skip_images or event.image:
            return
        if img := self._download_image(name.replace(" ", "_"), *_BANNER_SIZE):
            event.image.save(f"{name.lower().replace(' ', '_')}.jpg", img, save=True)

    def _seed_events(
        self, users: dict[str, AuthUser], cats: dict[str, Category], *, skip_images: bool
    ) -> dict[str, Event]:
        today = timezone.localdate()
        paid_price = Decimal(settings.DEMO_PAID_EVENT_PRICE)
        events: dict[str, Event] = {}
        specs = (
            ("Future Tech Summit", cats["Conference"], 30, paid_price),
            ("Free Community Meetup", cats["Meetup"], 5, Decimal("0.00")),
        )
        for name, cat, delta, price in specs:
            ev, created = Event.objects.get_or_create(
                name=name,
                defaults={
                    "description": f"Curated demo event: {name}.",
                    "date": today + timedelta(days=delta),
                    "time": time(10, 0),
                    "location": str(settings.DEMO_EVENT_LOCATION),
                    "category": cat,
                    "organizer": users["organizer"],
                    "status": Event.Status.PUBLISHED,
                    "ticket_price": price,
                },
            )
            if created and ev.is_free:
                ev.participants.add(users["participant"])
            self._attach_banner(ev, name, skip_images=skip_images)
            events[name] = ev
        return events

    def handle(self, *args: Any, **options: Any) -> None:  # noqa: ARG002
        if not settings.DEBUG and not options["allow_production"]:
            raise CommandError(
                "Refusing populate_demo_data when DEBUG=False without --allow-production."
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
            n: Category.objects.get_or_create(name=n, defaults={"owner": users["organizer"]})[0]
            for n in ("Conference", "Workshop", "Concert", "Meetup")
        }
        events = self._seed_events(users, cats, skip_images=skip_images)
        summit = events["Future Tech Summit"]
        with transaction.atomic():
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
                Event.objects.filter(pk=summit.pk).update(tickets_sold=F("tickets_sold") + 1)
                summit.participants.add(users["participant"])
        self.stdout.write(self.style.SUCCESS("Demo data populated successfully."))
