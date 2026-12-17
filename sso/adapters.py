from __future__ import annotations

import hashlib
import urllib.error
import urllib.parse
import urllib.request

import structlog
from allauth.account.adapter import DefaultAccountAdapter
from allauth.core import context as allauth_context
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.contrib.auth.models import User
from django.db import transaction
from django.utils.http import url_has_allowed_host_and_scheme
from google.cloud.exceptions import GoogleCloudError
from PIL import Image

from api.tasks import dispatch_copy_learning_level_from_ac
from sefaria.google_storage_manager import GoogleStorageManager
from sefaria.helper.crm.crm_mediator import CrmMediator
from sefaria.helper.file import get_resized_file
from sefaria.helper.user_id_sequence import advance_user_id_sequence_past_profiles
from sefaria.model.user_profile import UserProfile
from sefaria.utils.util import epoch_time

logger = structlog.get_logger(__name__)


def import_gravatar(profile):
    """
    Attempt to fetch the user's Gravatar and upload it to Google Storage.
    Used by both SSO registration (sso/adapters.py) and email registration
    (sefaria/views.py process_register_form) so both registration paths get
    the same treatment.
    """
    email_hash = hashlib.md5(profile.email.lower().encode("utf-8")).hexdigest()
    gravatar_url = f"https://www.gravatar.com/avatar/{email_hash}?d=404&s=250"
    try:
        with urllib.request.urlopen(gravatar_url, timeout=5) as r:
            bucket_name = GoogleStorageManager.PROFILES_BUCKET
            with Image.open(r) as image:
                now = epoch_time()
                big_pic_url = GoogleStorageManager.upload_file(
                    get_resized_file(image, (250, 250)),
                    f"{profile.slug}-{now}.png",
                    bucket_name,
                    None,
                )
                small_pic_url = GoogleStorageManager.upload_file(
                    get_resized_file(image, (80, 80)),
                    f"{profile.slug}-{now}-small.png",
                    bucket_name,
                    None,
                )
                profile.profile_pic_url = big_pic_url
                profile.profile_pic_url_small = small_pic_url
    except urllib.error.HTTPError as e:
        logger.info("Gravatar HTTP error", code=e.code)
    except urllib.error.URLError as e:
        logger.info("Gravatar URL error", reason=str(e.reason))
    except GoogleCloudError as e:
        logger.warning("Google Storage error during Gravatar import", error=str(e))
    except OSError as e:
        logger.info("Gravatar image error", error=str(e))


class SefariaAccountAdapter(DefaultAccountAdapter):
    # Google's redirect-mode SSO (static/js/auth/useSsoSignIn.jsx) can't carry `next` as
    # a query param on login_uri — Google requires an exact-match registered redirect
    # URI with no query string — so the client stashes it in this short-lived cookie
    # instead. Apple's OAuth2 flow already threads `next` via allauth's own `state`
    # mechanism and never reaches these fallbacks. Keep this name in sync with the JS.
    SSO_NEXT_COOKIE = "sefaria_sso_next"

    def is_open_for_signup(self, request):
        # Email/password accounts are created only by Sefaria's own /register, which has the captcha.
        # This closes allauth's headless signup endpoint; SSO signups are opened by the social adapter.
        return False

    def populate_username(self, request, user):
        # emailusernames requires username == email
        user.username = user.email

    def confirm_email(self, request, email_address):
        # allauth's own confirm page (/accounts/confirm-email/<key>/) and headless verify endpoint accept the key of an
        # emailed developer-settings link, because it is an allauth confirmation key. They would confirm it without the
        # account's row lock and the checks of powered_by.developer.confirm_email. allauth sends no confirmation mail of
        # its own here (ACCOUNT_EMAIL_VERIFICATION is "none"), so refusing every other confirmation loses nothing.
        from powered_by.developer import EMAIL_CONFIRMATION_FLAG

        if not getattr(request, EMAIL_CONFIRMATION_FLAG, False):
            return False
        return super().confirm_email(request, email_address)

    def render_mail(self, template_prefix, email, context, headers=None):
        # Account mail carries one-time links: Mandrill click tracking would rewrite them to its own redirect.
        message = super().render_mail(template_prefix, email, context, headers=headers)
        message.track_clicks = False
        return message

    def is_safe_url(self, url):
        # DefaultAccountAdapter.is_safe_url falls back to settings.ALLOWED_HOSTS, which
        # we run as ["*"] in production for multi-domain routing (see DOMAIN_MODULES).
        # allauth's own fallback for "*" degenerates into checking a URL's host against
        # itself, i.e. it accepts any external URL. Scope the check to the current
        # request's host instead, matching the pattern in sefaria/views.py's register().
        request = allauth_context.request
        return bool(request) and url_has_allowed_host_and_scheme(
            url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        )

    def _next_from_cookie(self, request):
        raw_next_url = request.COOKIES.get(self.SSO_NEXT_COOKIE)
        if not raw_next_url:
            return None
        # Python's cookie parser never percent-decodes values, so the encodeURIComponent()
        # applied client-side (useSsoSignIn.jsx) has to be undone here explicitly.
        next_url = urllib.parse.unquote(raw_next_url)
        return next_url if self.is_safe_url(next_url) else None

    def get_login_redirect_url(self, request):
        # allauth calls this vs. get_signup_redirect_url below based on whether the SSO
        # redirect that's concluding was a login or a signup — the only place that
        # distinction is available for redirect-mode SSO (mobile web), so it's captured
        # here for ClearSsoNextCookieMiddleware to relay to the frontend as an outcome
        # cookie, read by authAnalytics.js's resumePendingAuthAttempt().
        request._sefaria_sso_outcome = "existing_user_login"
        return self._next_from_cookie(request) or super().get_login_redirect_url(request)

    def get_signup_redirect_url(self, request):
        request._sefaria_sso_outcome = "created_new_account"
        return self._next_from_cookie(request) or super().get_signup_redirect_url(request)


class SefariaSocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request, sociallogin):
        # The default defers to the account adapter, which refuses email/password signups.
        return True

    def pre_social_login(self, request, sociallogin):
        """
        Called after sociallogin.lookup() has run (so is_existing already
        reflects whether allauth's own provider-verified-email match
        succeeded), but before the user is logged in or created.

        Product decision: SSO always wins on an email collision, whether or
        not the provider marked the email verified. This covers cases beyond
        "provider says unverified" (e.g. someone registering with an email
        they don't own, or a stolen mailbox) where whoever can authenticate
        as that address via Google/Apple should take over the account, not
        be blocked by it.

        - is_existing=True: allauth's own lookup() already matched via a
          provider-verified email (SOCIALACCOUNT_EMAIL_AUTHENTICATION). It
          drives the password wipe + connect itself. Nothing to do here.
        - is_existing=False, email matches an existing Django user: take the
          account over ourselves — wipe its password and connect this
          SocialAccount to it, so login proceeds against that (now SSO-only)
          account instead of hitting allauth's own email-conflict signup
          flow, which would otherwise reject the login entirely.
        - is_existing=False, no matching user: brand-new user. save_user()
          will handle them. Nothing to do here.
        """
        if sociallogin.is_existing:
            return
        email = (sociallogin.user.email or "").lower()
        if not email:
            return
        try:
            existing_user = User.objects.get(email__iexact=email)
        except User.DoesNotExist:
            return
        if existing_user.has_usable_password():
            existing_user.set_unusable_password()
            existing_user.save(update_fields=["password"])
        sociallogin.connect(request, existing_user)

    def save_user(self, request, sociallogin, form=None):
        """
        Called only for brand-new users (email-collision users are connected
        to their existing Django account in pre_social_login/allauth's own
        matching, and never reach this method).

        After the base implementation creates the Django User and SocialAccount
        row, we:
        1. Create the MongoDB UserProfile (slug, language setting, Gravatar pic),
           then start copying their newsletter learning level from ActiveCampaign
           in the background
        2. Register the user in Salesforce CRM — wrapped in its own try/except
           so a CRM outage doesn't affect the user or profile already created above

        The Django User/SocialAccount creation and the initial UserProfile save
        are wrapped together so a UserProfile failure rolls back the Django rows
        too, instead of leaving a user who can authenticate via SSO but has no
        profile (mirrors sefaria/views.py's process_register_form).
        """
        # Read by sso.views._social_login_or_error to report outcome=created_new_account.
        request._sefaria_new_social_user = True
        advance_user_id_sequence_past_profiles()
        with transaction.atomic():
            user = super().save_user(request, sociallogin, form)

            p = UserProfile(id=user.id, user_registration=True)
            p.assign_slug()
            p.join_invited_collections()
            if hasattr(request, "interfaceLang"):
                p.settings["interface_language"] = request.interfaceLang
            p.save()

        import_gravatar(p)
        p.save()  # import_gravatar runs outside the transaction (slow network call) and only mutates p, so it must be saved again here
        # After the last save: the copy runs in the background and only fills in an empty learning level
        dispatch_copy_learning_level_from_ac(p)

        try:
            CrmMediator().create_crm_user(
                user.email,
                first_name=user.first_name,
                last_name=user.last_name,
                lang=getattr(request, "LANGUAGE_CODE", "en"),
                educator=False,
            )
        except Exception:
            logger.error("SSO: failed to create CRM user", exc_info=True)

        return user
