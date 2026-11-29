"""Validated, minimal Django forms for EventMan."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from allauth.account.forms import SignupForm
from allauth.account.models import EmailAddress
from django import forms
from django.http import HttpRequest

from events.models import Category, Event, Profile
from events.permissions import RoleService, UserRole

if TYPE_CHECKING:
    from django.contrib.auth.models import User

    _EventFormBase = forms.ModelForm[Event]
    _CategoryFormBase = forms.ModelForm[Category]
    _ProfileFormBase = forms.ModelForm[Profile]
else:
    _EventFormBase = forms.ModelForm
    _CategoryFormBase = forms.ModelForm
    _ProfileFormBase = forms.ModelForm


class EventForm(_EventFormBase):
    """Form for creating and updating events."""

    class Meta:
        model = Event
        fields = [
            "name",
            "description",
            "date",
            "time",
            "location",
            "category",
            "ticket_price",
            "status",
            "image",
        ]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "time": forms.TimeInput(attrs={"type": "time"}),
            "description": forms.Textarea(attrs={"rows": 4}),
            "ticket_price": forms.NumberInput(attrs={"min": "0", "step": "0.01"}),
        }

    def __init__(self, *args: Any, user: User | None = None, **kwargs: Any) -> None:
        self.user = user
        super().__init__(*args, **kwargs)

    def save(self, commit: bool = True) -> Event:
        event = super().save(commit=False)
        if not event.pk and self.user is not None:
            event.organizer = self.user
        if commit:
            event.save()
        return event


class CategoryForm(_CategoryFormBase):
    """Form for creating and updating event categories."""

    class Meta:
        model = Category
        fields = ["name", "description"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class ProfileForm(_ProfileFormBase):
    """Form for editing user identity and profile details."""

    first_name = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "given-name"}),
    )
    last_name = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "family-name"}),
    )
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )

    class Meta:
        model = Profile
        fields = ["profile_picture", "phone_number", "bio"]
        widgets = {
            "phone_number": forms.TextInput(attrs={"autocomplete": "tel"}),
            "bio": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.user_id:
            self.fields["first_name"].initial = self.instance.user.first_name
            self.fields["last_name"].initial = self.instance.user.last_name
            self.fields["email"].initial = self.instance.user.email

    def save(self, commit: bool = True) -> Profile:
        profile = super().save(commit=False)
        user = profile.user
        old_email = user.email.strip().lower()
        new_email = str(self.cleaned_data["email"]).strip()

        user.first_name = str(self.cleaned_data["first_name"]).strip()
        user.last_name = str(self.cleaned_data["last_name"]).strip()
        user.email = new_email

        if commit:
            user.save(update_fields=["first_name", "last_name", "email"])
            if new_email.lower() != old_email:
                EmailAddress.objects.filter(user=user).update(primary=False)
                EmailAddress.objects.update_or_create(
                    user=user,
                    email=new_email.lower(),
                    defaults={"primary": True, "verified": False},
                )
            profile.save()
        return profile


class ContactForm(forms.Form):
    """Public contact inquiry form."""

    name = forms.CharField(max_length=100)
    email = forms.EmailField()
    subject = forms.CharField(max_length=200)
    message = forms.CharField(widget=forms.Textarea(attrs={"rows": 5}))


class RoleSignupForm(SignupForm):  # type: ignore[misc]
    """Signup form allowing customer self-selection between Participant and Organizer."""

    role = forms.ChoiceField(
        label="Account Type",
        choices=[
            (UserRole.PARTICIPANT.value, "Participant — Discover and attend events"),
            (UserRole.ORGANIZER.value, "Organizer — Create and manage events"),
        ],
        initial=UserRole.PARTICIPANT.value,
        widget=forms.RadioSelect,
    )

    def save(self, request: HttpRequest) -> User:
        user = cast("User", super().save(request))
        selected_role = UserRole(self.cleaned_data["role"])
        RoleService.assign_role(user, selected_role)
        return user
