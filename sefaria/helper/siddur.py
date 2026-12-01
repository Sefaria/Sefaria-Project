"""
Siddur personalization ("My Siddur"): the siddurim offered, in one place.

``SIDDUR_BOOKS`` is the single authority for which books are offered, the nusach of each, their
order within a nusach and their nicknames. The tagging script (``scripts/set_siddur_nusach.py``),
validation and what the client shows (``siddurBooks`` in base props) all read it. The section
map (``data/siddur/``) is the authority only for refs.

The nusach tags are candidates read from the titles; content has not confirmed them. The keys
are Index titles but sit outside the rename cascade: a test checks they are real titles.
"""

# Display names of each nusach, in NUSACH_KEYS order.
NUSACH_NAMES = {
    "ashkenaz": {"en": "Ashkenaz", "he": "אשכנז"},
    "sefard": {"en": "Sefard", "he": "ספרד"},
    "edot": {"en": "Edot HaMizrach", "he": "עדות המזרח"},
    "chabad": {"en": "Chabad", "he": 'חב"ד'},
}

# Index title -> nusach, order within the nusach (0 is offered first) and nickname per language.
# An empty nickname shows the book's own title in that language. Hebrew nicknames are not
# written yet. `versions` pins a version when a link to the book is built: Edot HaMizrach's
# merged English includes a Portuguese version.
SIDDUR_BOOKS = {
    "The Koren Shalem Siddur; Ashkenaz": {"nusach": "ashkenaz", "order": 0, "nickname": {"en": "Koren", "he": ""}},
    "Siddur Ashkenaz": {"nusach": "ashkenaz", "order": 1, "nickname": {"en": "Metsuda", "he": ""}},
    "Siddur Sefard": {"nusach": "sefard", "order": 0, "nickname": {"en": "Siddur Shalem", "he": ""}},
    "Weekday Siddur Sefard Linear": {"nusach": "sefard", "order": 1, "nickname": {"en": "Weekday Linear", "he": ""}},
    "Shabbat Siddur Sefard Linear": {"nusach": "sefard", "order": 2, "nickname": {"en": "Shabbat Linear", "he": ""}},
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
