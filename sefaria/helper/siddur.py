"""
Siddur personalization ("My Siddur"): the siddurim offered, in one place.

``SIDDUR_BOOKS`` is the single authority for which books are offered, the nusach of each, their
order within a nusach and their nicknames. Validation and what the client shows (``siddurBooks``
in base props) both read it. The section map (``data/siddur/``) is the authority only for refs.

Content has confirmed the nusach of each book (2026-12-23). The keys are Index titles but sit outside the
rename cascade: a test checks they are real titles.

The reader's choice is the ``id`` of one of these siddurim, never its title: ids are permanent, so
renaming a book means changing its title here and nobody's saved choice is lost. A logged-in reader's
lives at ``profile.settings["siddur"]``; an anonymous reader's in the ``siddur_choice`` session cookie.
Every read and write checks it with ``valid_choice``. There is deliberately no default in
``UserProfile``'s settings: settings are deep-merged on update, so a default would be written onto
every profile on its next save.
"""

SETTING_KEY = "siddur"  # in profile.settings
CHOICE_COOKIE = "siddur_choice"
# Set for a few minutes by /api/siddur/save-choice once it has saved the choice after login: the page it lands on
# arms My Siddur's menu note from it (MySiddurMenuNote.jsx), so backing out of login arms nothing.
SAVED_COOKIE = "siddur_saved"

# Marker returned by clean_settings_update when the update asks to remove the saved choice.
CLEAR = object()

# The nusachim, in the order they are offered, with their display names.
NUSACH_NAMES = {
    "ashkenaz": {"en": "Ashkenaz", "he": "אשכנז"},
    "sefard": {"en": "Sefard", "he": "ספרד"},
    "edot": {"en": "Edot HaMizrach", "he": "עדות המזרח"},
    "chabad": {"en": "Chabad", "he": 'חב"ד'},
}
NUSACH_KEYS = tuple(NUSACH_NAMES)

# Index title -> permanent id, nusach, order within the nusach (0 is offered first) and nickname per language.
# Readers' saved choices hold the id: never change one or give it to another book.
# An empty nickname shows the book's own title in that language. The nicknames follow content's naming
# table (2026-12-21); the one-book nusachim show no version list, so need none.
# `versions` pins a version when a link to the book is built: Edot HaMizrach's merged English
# includes a Portuguese version.
SIDDUR_BOOKS = {
    "The Koren Shalem Siddur; Ashkenaz": {
        "id": "ashkenaz-koren",
        "nusach": "ashkenaz",
        "order": 0,
        "nickname": {"en": "Koren", "he": "קורן"},
    },
    "Siddur Ashkenaz": {
        "id": "ashkenaz-metsuda",
        "nusach": "ashkenaz",
        "order": 1,
        "nickname": {"en": "Metsuda", "he": "מצודה"},
    },
    "Siddur Sefard": {
        "id": "sefard-standard",
        "nusach": "sefard",
        "order": 0,
        "nickname": {"en": "Standard", "he": "רגיל"},
    },
    "Weekday Siddur Sefard Linear": {
        "id": "sefard-weekday-linear",
        "nusach": "sefard",
        "order": 1,
        "nickname": {"en": "Weekday Linear", "he": "לינארי לימות החול"},
    },
    "Shabbat Siddur Sefard Linear": {
        "id": "sefard-shabbat-linear",
        "nusach": "sefard",
        "order": 2,
        "nickname": {"en": "Shabbat Linear", "he": "לינארי לשבת"},
    },
    "Siddur Edot HaMizrach": {
        "id": "edot-hamizrach",
        "nusach": "edot",
        "order": 0,
        "nickname": {"en": "", "he": ""},
        "versions": {"en": "Sefaria Community Translation"},
    },
    "Weekday Siddur Chabad": {"id": "chabad-weekday", "nusach": "chabad", "order": 0, "nickname": {"en": "", "he": ""}},
}

SIDDUR_IDS = frozenset(entry["id"] for entry in SIDDUR_BOOKS.values())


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
                        "id": SIDDUR_BOOKS[title]["id"],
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


def valid_choice(siddur_id):
    """True when `siddur_id` is the id of a siddur in SIDDUR_BOOKS."""
    return isinstance(siddur_id, str) and siddur_id in SIDDUR_IDS


def profile_choice(profile):
    """The siddur id saved on `profile` when valid, else None."""
    siddur_id = (getattr(profile, "settings", None) or {}).get(SETTING_KEY)
    return siddur_id if valid_choice(siddur_id) else None


def visit_choice(request):
    """The siddur id in the visit cookie when valid, else None."""
    siddur_id = request.COOKIES.get(CHOICE_COOKIE)
    return siddur_id if valid_choice(siddur_id) else None


def request_choice(request, profile=None):
    """The reader's siddur id: from the profile when logged in, else from the cookie."""
    if request.user.is_authenticated:
        return profile_choice(profile)
    return visit_choice(request)


def clean_settings_update(settings_update):
    """
    Validate ``settings_update[SETTING_KEY]`` in place, for a settings dict posted to a public
    endpoint. A valid siddur id is kept; an explicit empty value (``""``, ``None`` or ``{}``) is
    removed from the update and CLEAR is returned so the caller can delete the saved choice (a deep
    merge never removes a key); anything else is dropped. Returns None when there is nothing to
    clear, including when the update does not mention the siddur at all.
    """
    if not isinstance(settings_update, dict) or SETTING_KEY not in settings_update:
        return None
    siddur_id = settings_update.pop(SETTING_KEY)
    if siddur_id in ("", None, {}):
        return CLEAR
    if valid_choice(siddur_id):
        settings_update[SETTING_KEY] = siddur_id
    return None


def clear_choice(profile):
    """Remove the saved choice from `profile` (not saved here)."""
    profile.settings.pop(SETTING_KEY, None)


def set_choice(profile, siddur_id):
    """Save a valid choice on `profile`. Returns True when it saved."""
    if not valid_choice(siddur_id):
        return False
    profile.update({"settings": {SETTING_KEY: siddur_id}})
    profile.save()
    return True
