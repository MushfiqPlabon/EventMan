"""Authenticated user profile detail and update views."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import QuerySet
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.generic import DetailView, UpdateView
from django_ratelimit.decorators import ratelimit

from events.forms import ProfileForm
from events.models import Event, Profile
from events.permissions import RoleService
from events.views.mixins import rate_setting


class _ProfileLookupMixin:
    request: Any

    def get_object(self, queryset: QuerySet[Profile] | None = None) -> Profile:  # noqa: ARG002
        return Profile.objects.select_related("user").get_or_create(
            user=RoleService.require_user(self.request.user)
        )[0]


class ProfileDetailView(LoginRequiredMixin, _ProfileLookupMixin, DetailView[Profile]):
    """Authenticated user profile page."""

    model = Profile
    template_name = "account/profile.html"
    context_object_name = "profile"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["joined_events"] = (
            Event.objects.published()
            .filter(participants=RoleService.require_user(self.request.user))
            .select_related("category")
        )
        return context


@method_decorator(
    ratelimit(key="user_or_ip", rate=rate_setting("RATELIMIT_PROFILE"), method="POST", block=True),
    name="post",
)
class ProfileUpdateView(
    LoginRequiredMixin,
    SuccessMessageMixin[ProfileForm],
    _ProfileLookupMixin,
    UpdateView[Profile, ProfileForm],
):
    """Update profile details for the authenticated user."""

    model = Profile
    form_class = ProfileForm
    template_name = "account/profile_update.html"
    success_url = reverse_lazy("profile")
    success_message = "Profile updated successfully."
