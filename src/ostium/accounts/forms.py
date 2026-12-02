"""Authentication forms with conservative server-side validation."""

from __future__ import annotations

from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.utils.translation import gettext_lazy as _

from .models import ApiKey


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        label=_("Username"),
        max_length=150,
        widget=forms.TextInput(attrs={"autocomplete": "username", "autofocus": True}),
    )
    password = forms.CharField(
        label=_("Password"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": _("Username or password is incorrect."),
        "inactive": _("This account is disabled."),
    }


class OTPForm(forms.Form):
    token = forms.CharField(
        label=_("Verification code"),
        max_length=16,
        widget=forms.TextInput(
            attrs={
                "autocomplete": "one-time-code",
                "inputmode": "numeric",
                "autofocus": True,
                "placeholder": "000000",
            }
        ),
    )

    def clean_token(self) -> str:
        return self.cleaned_data["token"].strip().replace(" ", "")


class DisableOTPForm(forms.Form):
    password = forms.CharField(
        label=_("Current password"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    token = forms.CharField(label=_("Verification code"), max_length=16)


class StyledPasswordChangeForm(PasswordChangeForm):
    pass


class ApiKeyForm(forms.Form):
    name = forms.CharField(label="名称", max_length=100, help_text="用于识别调用方，例如 ci 或 monitoring。")
    scope = forms.ChoiceField(
        label="权限",
        choices=ApiKey.Scope.choices,
        initial=ApiKey.Scope.READ,
        help_text="read 只能 GET；write 可以创建、修改和删除。",
    )
    expires_days = forms.IntegerField(
        label="有效期（天）",
        min_value=0,
        max_value=3650,
        initial=0,
        required=False,
        help_text="0 表示永不过期。",
    )

    def clean_expires_days(self) -> int:
        return int(self.cleaned_data.get("expires_days") or 0)

    def clean_name(self) -> str:
        return self.cleaned_data["name"].strip()
