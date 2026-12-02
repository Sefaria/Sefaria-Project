"""
Siddur personalization: the reader's nusach, in one place.

A logged-in reader's nusach lives at ``profile.settings["siddur"]["nusach"]``; an anonymous
reader's in the ``siddur_nusach`` session cookie. Every value is checked against
``NUSACH_KEYS``. There is deliberately no default in ``UserProfile``'s settings: settings are
deep-merged on update, so a default would be written onto every profile on its next save.
The country default is applied on the client (``defaultNusach()`` in
``static/js/sefaria/siddur.js``) and never saved.
"""

from django.utils.translation import gettext as _

from remote_config import remoteConfigCache
from remote_config.keys import CLIENT_REMOTE_CONFIG_JSON
from sefaria.constants.model import NUSACH_KEYS, SIDDUR_SETTING_KEY

SETTING_KEY = SIDDUR_SETTING_KEY
NUSACH_FIELD = "nusach"
NUSACH_COOKIE = "siddur_nusach"
FEATURE_FLAG = "siddur_personalization"

# Marker returned by clean_settings_update when the update asks to remove the saved nusach.
CLEAR = object()


def is_enabled():
    """The siddur_personalization flag, inside the client remote-config JSON."""
    config = remoteConfigCache.get(CLIENT_REMOTE_CONFIG_JSON, {}) or {}
    return bool(config.get(FEATURE_FLAG)) if isinstance(config, dict) else False


def is_siddur_index(index):
    """Whether `index` is in the Liturgy › Siddur category (read from the Index, not a title list)."""
    return list(getattr(index, "categories", None) or [])[:2] == ["Liturgy", "Siddur"]


def siddur_description():
    """The search description for siddur text pages. A placeholder until product's wording replaces it."""
    return _(
        "Explore Jewish prayer on Sefaria in the siddur of your tradition: Ashkenaz, Sefard, Edot HaMizrach, Chabad and more, in Hebrew and English."
    )


def valid_nusach(value):
    """`value` when it is one of the nusach keys, else None."""
    return value if isinstance(value, str) and value in NUSACH_KEYS else None


def profile_nusach(profile):
    """The nusach saved on `profile`, validated, or None."""
    siddur = (getattr(profile, "settings", None) or {}).get(SETTING_KEY)
    return valid_nusach(siddur.get(NUSACH_FIELD)) if isinstance(siddur, dict) else None


def request_nusach(request, profile=None):
    """The reader's nusach: from the profile when logged in, else from the cookie, else None."""
    if request.user.is_authenticated:
        return profile_nusach(profile)
    return valid_nusach(request.COOKIES.get(NUSACH_COOKIE))


def clean_settings_update(settings_update):
    """
    Validate ``settings_update[SETTING_KEY]`` in place, for a settings dict posted to a public
    endpoint. A valid key is kept as ``{"nusach": key}``; an explicit empty value (``""`` or
    ``None``) is removed from the update and CLEAR is returned so the caller can delete the
    saved value (a deep merge never removes a key); anything else is dropped. Returns None when
    there is nothing to clear, including when the update does not mention the siddur at all.
    """
    if not isinstance(settings_update, dict) or SETTING_KEY not in settings_update:
        return None
    siddur = settings_update.pop(SETTING_KEY)
    if not isinstance(siddur, dict) or NUSACH_FIELD not in siddur:
        return None
    value = siddur[NUSACH_FIELD]
    if value in ("", None):
        return CLEAR
    if valid_nusach(value):
        settings_update[SETTING_KEY] = {NUSACH_FIELD: value}
    return None


def clear_nusach(profile):
    """Remove the saved nusach from `profile` (not saved here)."""
    siddur = profile.settings.get(SETTING_KEY)
    if isinstance(siddur, dict):
        siddur.pop(NUSACH_FIELD, None)
        if not siddur:
            profile.settings.pop(SETTING_KEY, None)
    elif SETTING_KEY in profile.settings:
        profile.settings.pop(SETTING_KEY, None)


def set_nusach(profile, nusach):
    """Save a valid `nusach` on `profile`. Returns True when it saved."""
    if not valid_nusach(nusach):
        return False
    profile.update({"settings": {SETTING_KEY: {NUSACH_FIELD: nusach}}})
    profile.save()
    return True
