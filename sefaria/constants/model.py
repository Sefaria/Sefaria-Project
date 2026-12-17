ALLOWED_TAGS_IN_ABSTRACT_TEXT_RECORD = (
    "i",
    "b",
    "br",
    "u",
    "strong",
    "em",
    "big",
    "small",
    "img",
    "sup",
    "sub",
    "span",
    "a",
)
ALLOWED_ATTRS_IN_ABSTRACT_TEXT_RECORD = {
    "sup": ["class"],
    "span": ["class", "dir"],
    # There are three uses of i tags.
    # footnotes: uses content internal to <i> tag.
    # commentary placement: uses 'data-commentator', 'data-order', 'data-label'
    # structure placement (e.g. page transitions): uses 'data-overlay', 'data-value'
    "i": ["data-overlay", "data-value", "data-commentator", "data-order", "class", "data-label", "dir"],
    "img": ["src", "alt"],
    "a": ["dir", "class", "href", "data-ref", "data-ven", "data-vhe", "data-scroll-link"],
}

LANGUAGE_CODES = {
    # maps ISO language codes to their nother language (i.e. jrb to Arabic rather than Judeo-Arabic)
    "ar": "arabic",
    "de": "german",
    "en": "english",
    "eo": "esperanto",
    "es": "spanish",
    "fa": "persian",
    "fi": "finnish",
    "fr": "french",
    "he": "hebrew",
    "it": "italian",
    "lad": "ladino",
    "pl": "polish",
    "pt": "portuguese",
    "ru": "russian",
    "yi": "yiddish",
    "jrb": "arabic",
}


def get_direction_from_legacy_lang(lang):
    """
    Legacy en/he-bucket convention: "he" is rtl, everything else (including non-en/he languages
    forced into the "en" bucket to satisfy the old binary schema) is ltr.
    """
    return "rtl" if lang == "he" else "ltr"


def get_legacy_lang_from_direction(direction):
    """Inverse of get_direction_from_legacy_lang: the legacy en/he bucket for a given direction."""
    return "he" if direction == "rtl" else "en"


# Module constants that correspond to DOMAIN_MODULES keys
LIBRARY_MODULE = "library"
VOICES_MODULE = "voices"

# Topics with fewer sources than this are hidden from the A-Z listing, category browse pages, and Google search
MIN_SOURCES_FOR_TOPIC_DISPLAY = 3

# Key for the Library Assistant preference in `profile.settings`, re-exported by
# sefaria/helper/library_assistant.py as SETTING_KEY. Defined here, not there, to keep the
# dependency one-way: that helper imports UserProfile, which writes this key on creation.
LIBRARY_ASSISTANT_SETTING_KEY = "library_assistant"

# Siddur personalization: the nusach keys an Index may carry in its `nusach` attribute and a
# reader may store in profile.settings.siddur.nusach. The books of each nusach are SIDDUR_BOOKS in
# sefaria/helper/siddur.py, which the client receives as siddurBooks.
NUSACH_KEYS = ("ashkenaz", "sefard", "edot", "chabad")
SIDDUR_SETTING_KEY = "siddur"
