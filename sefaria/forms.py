"""
Override of Django forms for new users and password reset.

Includes logic for subscribing to mailing list on register and for
"User Seeds" -- pre-creating accounts that may already be in a Group.
"""

import structlog
from allauth.socialaccount.models import SocialAccount
from django import forms
from django.contrib.auth.forms import *
from django.contrib.auth.models import Group, User
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.template import loader
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _
from django_recaptcha.fields import ReCaptchaField
from django_recaptcha.widgets import ReCaptchaV2Checkbox

from emailusernames.forms import EmailAuthenticationForm, EmailUserCreationForm
from emailusernames.utils import get_user, user_exists
from sefaria.helper.crm.crm_mediator import CrmMediator
from sefaria.settings import DEBUG, MOBILE_APP_KEY

logger = structlog.get_logger(__name__)

SEED_GROUP = "User Seeds"


class SefariaDeleteUserForm(EmailAuthenticationForm):
    email = forms.EmailField(
        max_length=75, widget=forms.EmailInput(attrs={"placeholder": _("Email Address to delete")})
    )
    password = forms.CharField(widget=forms.PasswordInput(attrs={"placeholder": _("Admin Password")}))


class SefariaDeleteSheet(forms.Form):
    sid = forms.CharField(max_length=20, widget=forms.TextInput(attrs={"placeholder": _("Sheet ID to delete")}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"placeholder": _("Admin Password")}))


class SefariaMergeAccountsForm(forms.Form):
    source = forms.CharField(
        label=_("Source account (will be deleted)"), max_length=254, help_text=_("Enter the user ID or email address.")
    )
    destination = forms.CharField(
        label=_("Destination account (will remain)"), max_length=254, help_text=_("Enter the user ID or email address.")
    )
    profile_mode = forms.ChoiceField(
        label=_("Profile information"),
        initial="fill",
        choices=(
            ("fill", _("Fill empty destination fields")),
            ("override", _("Replace destination fields with source fields (blank source fields are skipped)")),
            ("none", _("Keep destination profile information")),
        ),
    )
    password = forms.CharField(
        label=_("Your admin password"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    accounts_quiet = forms.BooleanField(
        label=_("Both users have stopped editing and syncing, and their pending requests and jobs have finished.")
    )
    confirmation = forms.CharField(label=_("Type MERGE to confirm"))

    def clean(self):
        cleaned = super().clean()
        for field in ("source", "destination"):
            value = cleaned.get(field)
            if value and not value.isdecimal():
                try:
                    validate_email(value)
                except forms.ValidationError:
                    self.add_error(field, _("Enter a user ID or a valid email address."))
        if cleaned.get("confirmation") and cleaned["confirmation"] != "MERGE":
            self.add_error("confirmation", _("Type MERGE exactly to confirm."))
        return cleaned


class SefariaLoginForm(EmailAuthenticationForm):
    email = forms.EmailField(max_length=75, widget=forms.EmailInput(attrs={"placeholder": _("Email Address")}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"placeholder": _("Password")}))


class SefariaNewUserForm(EmailUserCreationForm):
    email = forms.EmailField(
        max_length=75, widget=forms.EmailInput(attrs={"placeholder": _("Email Address"), "autocomplete": "off"})
    )
    first_name = forms.CharField(widget=forms.TextInput(attrs={"placeholder": _("First Name"), "autocomplete": "off"}))
    last_name = forms.CharField(widget=forms.TextInput(attrs={"placeholder": _("Last Name"), "autocomplete": "off"}))
    password1 = forms.CharField(widget=forms.PasswordInput(attrs={"placeholder": _("Password"), "autocomplete": "off"}))
    subscribe_educator = forms.BooleanField(
        label=_("I am an educator"), help_text=_("I am an educator"), initial=False, required=False
    )

    captcha_lang = "iw" if get_language() == "he" else "en"
    captcha = ReCaptchaField(
        widget=ReCaptchaV2Checkbox(
            attrs={
                "data-theme": "white"
                # 'data-size': 'compact',
            },
            # api_params={'hl': captcha_lang}
        )
    )

    class Meta:
        model = User
        fields = ("email",)

    def __init__(self, *args, **kwargs):
        super(EmailUserCreationForm, self).__init__(*args, **kwargs)
        self.fields.pop("password2", None)
        # order_fields preserves any field not listed (placed at the end) and goes through
        # Django's form internals — safer than reassigning self.fields to a new dict.
        self.order_fields(["email", "first_name", "last_name", "password1", "captcha", "subscribe_educator"])

    def clean_email(self):
        email = self.cleaned_data["email"]
        if user_exists(email):
            user = get_user(email)
            if not user.groups.filter(name=SEED_GROUP).exists():
                social = SocialAccount.objects.filter(user=user)
                # Not wrapped in _(): register_api (Mobile's AuthPage.js) still text-matches these verbatim.
                if social.filter(provider="google").exists():
                    raise forms.ValidationError(
                        "This email address is already registered via Google Sign-In.", code="sso_google_exists"
                    )
                if social.filter(provider="apple").exists():
                    raise forms.ValidationError(
                        "This email address is already registered via Apple Sign-In.", code="sso_apple_exists"
                    )
                raise forms.ValidationError("An account with this email address already exists.", code="email_exists")
        return email

    def save(self, commit=True):
        email = self.cleaned_data["email"]
        if user_exists(email):
            # A 'User Seed' existing for this email address.
            user = get_user(email)
            user.set_password(self.cleaned_data["password1"])
            seed_group = Group.objects.get(name=SEED_GROUP)
            user.groups.remove(seed_group)
        else:
            user = super().save(commit=False)

        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]

        if commit:
            user.save()

        try:
            crm_mediator = CrmMediator()
            crm_mediator.create_crm_user(
                user.email,
                first_name=user.first_name,
                last_name=user.last_name,
                lang=get_language(),
                educator=self.cleaned_data["subscribe_educator"],
            )
        except Exception as e:
            logger.error(f"failed to add user to CRM: {e}")

        return user


class SefariaNewUserFormAPI(SefariaNewUserForm):
    mobile_app_key = forms.CharField(widget=forms.HiddenInput())

    def __init__(self, *args, **kwargs):
        super(SefariaNewUserForm, self).__init__(*args, **kwargs)
        # don't require captcha on API form
        # instead, require that the correct app_key is sent
        self.fields.pop("captcha")

    def clean_mobile_app_key(self):
        mobile_app_key = self.cleaned_data["mobile_app_key"]
        if mobile_app_key != MOBILE_APP_KEY:
            raise forms.ValidationError(_("Incorrect mobile_app_key provided"))


# TODO: Check back on me
# This class doesn't seem to be getting called at all -- it's referenced in urls.py,
# but I'm not 100% convinced anything coded here actually sends the email template outside of the django defaults (rmn)
#
class SefariaPasswordResetForm(PasswordResetForm):
    email = forms.EmailField(
        max_length=75, widget=forms.TextInput(attrs={"placeholder": _("Email Address"), "autocomplete": "off"})
    )

    def send_mail(
        self,
        subject_template_name,
        email_template_name,
        context,
        from_email,
        to_email,
        html_email_template_name=None,
    ):
        """
        As PasswordResetForm.send_mail, with Mandrill click tracking off so the reset link points at Sefaria.
        Copied from Django 6.0.4: compare with upstream when upgrading Django.
        """
        subject = "".join(loader.render_to_string(subject_template_name, context).splitlines())
        body = loader.render_to_string(email_template_name, context)
        email_message = EmailMultiAlternatives(subject, body, from_email, [to_email])
        if html_email_template_name is not None:
            email_message.attach_alternative(loader.render_to_string(html_email_template_name, context), "text/html")
        email_message.track_clicks = False
        try:
            email_message.send()
        except Exception:
            logger.exception("Failed to send password reset email", user_id=context["user"].pk)


class SefariaSetPasswordForm(SetPasswordForm):
    new_password1 = forms.CharField(
        label=_("New password"),
        widget=forms.PasswordInput(attrs={"placeholder": _("Enter New Password")}),
        strip=False,
        help_text=password_validation.password_validators_help_text_html(),
    )
    new_password2 = forms.CharField(
        label=_("New password confirmation"),
        strip=False,
        widget=forms.PasswordInput(attrs={"placeholder": _("Repeat New Password")}),
    )
