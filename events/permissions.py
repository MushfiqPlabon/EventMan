"""Role-based access control helpers and fail-closed CBV mixins."""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.models import AbstractBaseUser, AbstractUser, AnonymousUser, Group
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponseRedirect

if TYPE_CHECKING:
    from django.contrib.auth.models import User


class UserRole(StrEnum):
    """Customer-selectable application roles."""

    ORGANIZER = "Organizer"
    PARTICIPANT = "Participant"


class RoleService:
    """Centralized role assignment and authorization predicates."""

    @staticmethod
    def assign_role(user: User, role: UserRole) -> None:
        target_group, _ = Group.objects.get_or_create(name=role.value)
        other_names = [r.value for r in UserRole if r != role]
        if other_names:
            user.groups.remove(*Group.objects.filter(name__in=other_names))
        user.groups.add(target_group)

    @staticmethod
    def is_admin(user: AbstractBaseUser | AnonymousUser) -> bool:
        return isinstance(user, AbstractUser) and user.is_authenticated and user.is_superuser

    @staticmethod
    def is_organizer(user: AbstractBaseUser | AnonymousUser) -> bool:
        if not isinstance(user, AbstractUser) or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        return bool(user.groups.filter(name=UserRole.ORGANIZER.value).exists())

    @staticmethod
    def dashboard_url_name(user: AbstractBaseUser | AnonymousUser) -> str:
        if RoleService.is_admin(user):
            return "admin_dashboard"
        if RoleService.is_organizer(user):
            return "organizer_dashboard"
        return "participant_dashboard"


class StrictAccessMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Redirect anonymous users to login and return 403 to unauthorized users."""

    if TYPE_CHECKING:
        request: HttpRequest

    def handle_no_permission(self) -> HttpResponseRedirect:
        if self.request.user.is_authenticated:
            raise PermissionDenied
        return super().handle_no_permission()


class AdminRequiredMixin(StrictAccessMixin):
    """Restrict access to authenticated superusers."""

    def test_func(self) -> bool:
        return RoleService.is_admin(self.request.user)


class OrganizerRequiredMixin(StrictAccessMixin):
    """Restrict access to authenticated organizers and superusers."""

    def test_func(self) -> bool:
        return RoleService.is_organizer(self.request.user)
