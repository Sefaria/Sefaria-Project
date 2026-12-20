"""
Siddur personalization ("My Siddur"): the siddurim offered, in one place.

``SIDDUR_BOOKS`` is the single authority for which books are offered, the nusach of each, their
order within a nusach and their nicknames. The tagging script (``scripts/set_siddur_nusach.py``),
validation and what the client shows (``siddurBooks`` in base props) all read it. The section
map (``data/siddur/``) is the authority only for refs.

The nusach tags are candidates read from the titles; content has not confirmed them. The keys
are Index titles but sit outside the rename cascade: a test checks they are real titles.

The reader's choice is one nusach and one siddur of that nusach. A logged-in reader's lives at
``profile.settings["siddur"] = {"nusach": key, "book": title}``; an anonymous reader's in the
``siddur_nusach`` and ``siddur_book`` session cookies. Every read and write checks it with
``valid_choice``. There is deliberately no default in ``UserProfile``'s settings: settings are
deep-merged on update, so a default would be written onto every profile on its next save.
"""

from urllib.parse import unquote

from remote_config import remoteConfigCache
from remote_config.keys import CLIENT_REMOTE_CONFIG_JSON
from sefaria.constants.model import NUSACH_KEYS, SIDDUR_SETTING_KEY

SETTING_KEY = SIDDUR_SETTING_KEY
NUSACH_FIELD = "nusach"
BOOK_FIELD = "book"
NUSACH_COOKIE = "siddur_nusach"
BOOK_COOKIE = "siddur_book"
# Set for a few minutes by /api/siddur/save-choice once it has saved the choice after login: the page it lands on
# arms My Siddur's menu note from it (MySiddurMenuNote.jsx), so backing out of login arms nothing.
SAVED_COOKIE = "siddur_saved"
FEATURE_FLAG = "siddur_personalization"

# Marker returned by clean_settings_update when the update asks to remove the saved choice.
CLEAR = object()

# Display names of each nusach, in NUSACH_KEYS order.
NUSACH_NAMES = {
    "ashkenaz": {"en": "Ashkenaz", "he": "אשכנז"},
    "sefard": {"en": "Sefard", "he": "ספרד"},
    "edot": {"en": "Edot HaMizrach", "he": "עדות המזרח"},
    "chabad": {"en": "Chabad", "he": 'חב"ד'},
}

# Index title -> nusach, order within the nusach (0 is offered first) and nickname per language.
# An empty nickname shows the book's own title in that language. The Hebrew nicknames are proposed,
# not yet confirmed by content; the one-book nusachim show no version list, so need none.
# `versions` pins a version when a link to the book is built: Edot HaMizrach's merged English
# includes a Portuguese version.
SIDDUR_BOOKS = {
    "The Koren Shalem Siddur; Ashkenaz": {"nusach": "ashkenaz", "order": 0, "nickname": {"en": "Koren", "he": "קורן"}},
    "Siddur Ashkenaz": {"nusach": "ashkenaz", "order": 1, "nickname": {"en": "Metsuda", "he": "מצודה"}},
    "Siddur Sefard": {"nusach": "sefard", "order": 0, "nickname": {"en": "Siddur Shalem", "he": "סידור שלם"}},
    "Weekday Siddur Sefard Linear": {
        "nusach": "sefard",
        "order": 1,
        "nickname": {"en": "Weekday Linear", "he": "לימות החול"},
    },
    "Shabbat Siddur Sefard Linear": {
        "nusach": "sefard",
        "order": 2,
        "nickname": {"en": "Shabbat Linear", "he": "לשבת"},
    },
    "Siddur Edot HaMizrach": {
        "nusach": "edot",
        "order": 0,
        "nickname": {"en": "", "he": ""},
        "versions": {"en": "Sefaria Community Translation"},
    },
    "Weekday Siddur Chabad": {"nusach": "chabad", "order": 0, "nickname": {"en": "", "he": ""}},
}


def nusach_of_book(title):
    """The nusach the dict gives `title`, or None when the book is not offered."""
    entry = SIDDUR_BOOKS.get(title) if isinstance(title, str) else None
    return entry["nusach"] if entry else None


def books_for_nusach(nusach):
    """Titles of the books offered for `nusach`, in order."""
    return sorted((t for t, b in SIDDUR_BOOKS.items() if b["nusach"] == nusach), key=lambda t: SIDDUR_BOOKS[t]["order"])


def siddur_books_prop():
    """
    SIDDUR_BOOKS and NUSACH_NAMES for the client (base props ``siddurBooks``): the nusachim in
    NUSACH_KEYS order, each with its names and its books in order.
    """
    return {
        "nusachim": [
            {
                "key": nusach,
                "names": dict(NUSACH_NAMES[nusach]),
                "books": [
                    {
                        "title": title,
                        "nickname": dict(SIDDUR_BOOKS[title]["nickname"]),
                        **(
                            {"versions": dict(SIDDUR_BOOKS[title]["versions"])}
                            if "versions" in SIDDUR_BOOKS[title]
                            else {}
                        ),
                    }
                    for title in books_for_nusach(nusach)
                ],
            }
            for nusach in NUSACH_KEYS
        ]
    }


def is_enabled():
    """The siddur_personalization flag, inside the client remote-config JSON."""
    config = remoteConfigCache.get(CLIENT_REMOTE_CONFIG_JSON, {}) or {}
    return bool(config.get(FEATURE_FLAG)) if isinstance(config, dict) else False


def valid_choice(nusach, book):
    """True when `nusach` is a nusach key and SIDDUR_BOOKS lists `book` under it."""
    return isinstance(nusach, str) and nusach in NUSACH_KEYS and nusach_of_book(book) == nusach


def profile_choice(profile):
    """(nusach, book) saved on `profile` when valid, else (None, None)."""
    siddur = (getattr(profile, "settings", None) or {}).get(SETTING_KEY)
    if isinstance(siddur, dict) and valid_choice(siddur.get(NUSACH_FIELD), siddur.get(BOOK_FIELD)):
        return siddur[NUSACH_FIELD], siddur[BOOK_FIELD]
    return None, None


def visit_choice(request):
    """The (nusach, book) in the visit cookies, or (None, None) when they hold no valid choice."""
    # The client sets these with $.cookie, which percent-encodes the value (the Koren title has a
    # semicolon and spaces).
    nusach, book = (unquote(request.COOKIES.get(name) or "") for name in (NUSACH_COOKIE, BOOK_COOKIE))
    return (nusach, book) if valid_choice(nusach, book) else (None, None)


def request_choice(request, profile=None):
    """The reader's (nusach, book): from the profile when logged in, else from the cookies."""
    if request.user.is_authenticated:
        return profile_choice(profile)
    return visit_choice(request)


def clean_settings_update(settings_update):
    """
    Validate ``settings_update[SETTING_KEY]`` in place, for a settings dict posted to a public
    endpoint. A valid choice is kept as ``{"nusach": key, "book": title}``; an explicit empty
    value (``""``, ``None`` or ``{}``) is removed from the update and CLEAR is returned so the
    caller can delete the saved choice (a deep merge never removes a key); anything else is
    dropped. Returns None when there is nothing to clear, including when the update does not
    mention the siddur at all.
    """
    if not isinstance(settings_update, dict) or SETTING_KEY not in settings_update:
        return None
    siddur = settings_update.pop(SETTING_KEY)
    if siddur in ("", None, {}):
        return CLEAR
    if isinstance(siddur, dict) and valid_choice(siddur.get(NUSACH_FIELD), siddur.get(BOOK_FIELD)):
        settings_update[SETTING_KEY] = {NUSACH_FIELD: siddur[NUSACH_FIELD], BOOK_FIELD: siddur[BOOK_FIELD]}
    return None


def clear_choice(profile):
    """Remove the saved choice from `profile` (not saved here)."""
    profile.settings.pop(SETTING_KEY, None)


def set_choice(profile, nusach, book):
    """Save a valid choice on `profile`. Returns True when it saved."""
    if not valid_choice(nusach, book):
        return False
    profile.update({"settings": {SETTING_KEY: {NUSACH_FIELD: nusach, BOOK_FIELD: book}}})
    profile.save()
    return True
