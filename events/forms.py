"""Validated Django forms for EventMan."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, TypeVar, cast

from allauth.account.forms import SignupForm
from allauth.account.models import EmailAddress
from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.validators import RegexValidator
from django.db import models, transaction
from django.http import HttpRequest

from events.models import Category, Event, Profile
from events.permissions import RoleService, UserRole

if TYPE_CHECKING:
    from django.contrib.auth.models import User

_ModelT = TypeVar("_ModelT", bound=models.Model)
UserModel = get_user_model()
_PHONE_VALIDATOR = RegexValidator(
    regex=r"^[+\d\s\-()]{7,20}$",
    message="Enter a valid phone number containing 7 to 20 digits or formatting symbols.",
)


def _reject_newlines(value: str, field_label: str) -> str:
    if "\r" in value or "\n" in value:
        raise forms.ValidationError(f"{field_label} must not contain line breaks.")
    return value.strip()


class OwnedModelForm(forms.ModelForm[_ModelT]):
    """ModelForm base assigning the creator user on initial object creation."""

    owner_field: ClassVar[str] = ""

    def __init__(self, *args: Any, user: User | None = None, **kwargs: Any) -> None:
        self.user = user
        super().__init__(*args, **kwargs)

    def save(self, commit: bool = True) -> _ModelT:
        obj = super().save(commit=False)
        if not obj.pk and self.user is not None and self.owner_field:
            setattr(obj, self.owner_field, self.user)
        if commit:
            obj.save()
        return obj


class EventForm(OwnedModelForm[Event]):
    """Form for creating and updating events."""

    owner_field: ClassVar[str] = "organizer"

    class Meta:
        model = Event
        fields = (
            "name",
            "description",
            "date",
            "time",
            "location",
            "category",
            "ticket_price",
            "status",
            "image",
        )
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "time": forms.TimeInput(attrs={"type": "time"}),
            "description": forms.Textarea(attrs={"rows": 4}),
            "ticket_price": forms.NumberInput(attrs={"min": "0", "step": "0.01"}),
            "image": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }


class CategoryForm(OwnedModelForm[Category]):
    """Form for creating and updating organizer-owned event categories."""

    owner_field: ClassVar[str] = "owner"

    class Meta:
        model = Category
        fields = ("name", "description")
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class ProfileForm(forms.ModelForm[Profile]):
    """Form for editing user identity and profile details atomically."""

    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField(required=True)

    class Meta:
        model = Profile
        fields = ("profile_picture", "phone_number", "bio")
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "bio": forms.Textarea(attrs={"rows": 4}),
            "profile_picture": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "phone_number": forms.TextInput(
                attrs={
                    "type": "tel",
                    "pattern": r"[+\d\s\-()]{7,20}",
                }
            ),
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["phone_number"].validators.append(_PHONE_VALIDATOR)
        self.fields["phone_number"].widget.attrs["placeholder"] = settings.PHONE_PLACEHOLDER
        if self.instance.pk and self.instance.user_id:
            self.fields["first_name"].initial = self.instance.user.first_name
            self.fields["last_name"].initial = self.instance.user.last_name
            self.fields["email"].initial = self.instance.user.email

    def clean_email(self) -> str:
        email = str(self.cleaned_data["email"]).strip().lower()
        user_id = self.instance.user_id
        user_conflict = UserModel.objects.filter(email__iexact=email).exclude(pk=user_id).exists()
        addr_conflict = (
            EmailAddress.objects.filter(email__iexact=email).exclude(user_id=user_id).exists()
        )
        if user_conflict or addr_conflict:
            raise forms.ValidationError(
                "This email address is already registered to another account."
            )
        return email

    def save(self, commit: bool = True) -> Profile:
        profile = super().save(commit=False)
        user = profile.user
        old_email = user.email.strip().lower()
        new_email = str(self.cleaned_data["email"]).strip()
        user.first_name = str(self.cleaned_data["first_name"]).strip()
        user.last_name = str(self.cleaned_data["last_name"]).strip()
        user.email = new_email
        if commit:
            with transaction.atomic():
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
    """Public contact inquiry form with header-injection and length validation."""

    name = forms.CharField(max_length=100)
    email = forms.EmailField()
    subject = forms.CharField(max_length=200)
    message = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 5}))

    def clean_name(self) -> str:
        return _reject_newlines(str(self.cleaned_data["name"]), "Name")

    def clean_subject(self) -> str:
        return _reject_newlines(str(self.cleaned_data["subject"]), "Subject")


class RoleSignupForm(SignupForm):  # type: ignore[misc]
    """Signup form allowing self-selection between Participant and Organizer."""

    role = forms.ChoiceField(
        label="Account Type",
        choices=(
            (UserRole.PARTICIPANT.value, "Participant — Discover and register for events"),
            (UserRole.ORGANIZER.value, "Organizer — Create and manage events"),
        ),
        initial=UserRole.PARTICIPANT.value,
        widget=forms.RadioSelect,
    )

    def save(self, request: HttpRequest) -> User:
        user = cast("User", super().save(request))
        RoleService.assign_role(user, UserRole(self.cleaned_data["role"]))
        return user
