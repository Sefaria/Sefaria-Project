"""
Shared builders and cleanup for the write-path characterization tests (``wp_*_test.py``).

These tests pin the *current* observable behaviour of the text-storage write paths (Index,
schema nodes, Version, links, version state, history) through the public ORM/API, so the
storage layer can be re-implemented underneath them. They create their own clearly-named
records and never touch real library records.

Naming convention: every record title starts with ``WPChar`` followed by a per-run tag made
of letters only. Digits are avoided on purpose -- a digit inside an Index title would be
parsed as a section address by the Ref parser. A leaked record can always be found (and
removed) with ``purge_all_wpchar_records()``.

This module is not collected by pytest (its name does not match pytest.ini's globs).
"""

import itertools
import random
import re
import string

import sefaria.model as model
from sefaria.model.tests import write_path_backends as backends
from sefaria.model.tests import write_path_vocab_backends as vocab_backends
from sefaria.system.database import db
from sefaria.system.exceptions import BookNameError

PREFIX = backends.PREFIX
RUN_TAG = "".join(random.choices(string.ascii_lowercase, k=6))

# On Postgres the text model lives in Postgres and MongoDB must stay read-only for the whole run: from here on, the
# Sefaria Mongo database is read through the guard (write_path_backends.MongoGuard), which keeps the writes of the
# collections that stay in MongoDB (notes, profiles, ...) in memory and refuses any other write.
BACKEND = backends.backend_name()
MONGO_GUARD = backends.MongoGuard(db.name)
if BACKEND == "postgres":
    MONGO_GUARD.start()

# Synthetic user ids, above the SYNTHETIC_USER_ID_FLOOR used by reader/conftest.py and
# build/ci/cleanup_test_data.py, so a profile doc created for them can never collide with
# a real user and is swept by CI's cleanup.
SYNTHETIC_USER_ID_FLOOR = 2_000_000_000
TEST_UID = SYNTHETIC_USER_ID_FLOOR + random.randrange(1, 100_000_000)

_HE_LETTERS = "אבגדהוזחטיכלמנסעפצקרשת"
_counter = itertools.count()


def _letters(n, alphabet, width=3):
    out = []
    for _ in range(width):
        n, r = divmod(n, len(alphabet))
        out.append(alphabet[r])
    return "".join(reversed(out))


def he_tag(s):
    """Deterministically map a latin-letter tag to Hebrew letters (for unique Hebrew titles)."""
    return "".join(_HE_LETTERS[ord(c) % len(_HE_LETTERS)] for c in s.lower() if c.isalpha())


def unique_titles(kind):
    """Return a fresh (english, hebrew) title pair unique to this run and this call."""
    n = next(_counter)
    suffix = _letters(n, string.ascii_lowercase)
    en = f"{PREFIX} {kind} {RUN_TAG}{suffix}"
    he = f"בדיקה {he_tag(kind)} {he_tag(RUN_TAG)}{_letters(n, _HE_LETTERS)}"
    return en, he


def vtitle(name):
    """Version titles are prefixed too, so leaked history rows keyed on versionTitle are findable."""
    return f"{PREFIX} {name} {RUN_TAG}"


# ---------------------------------------------------------------------------------------------
# Index builders
# ---------------------------------------------------------------------------------------------


def simple_index_dict(title, he_title, depth=2, section_names=None, categories=None, **extra):
    section_names = section_names or ["Chapter", "Verse", "Comment"][:depth]
    d = {
        "title": title,
        "categories": categories or ["Liturgy"],
        "schema": {
            "titles": [
                {"lang": "en", "text": title, "primary": True},
                {"lang": "he", "text": he_title, "primary": True},
            ],
            "nodeType": "JaggedArrayNode",
            "depth": depth,
            "sectionNames": section_names,
            "addressTypes": ["Integer"] * depth,
            "key": title,
        },
    }
    d.update(extra)
    return d


def make_simple_index(title, he_title, depth=2, **kwargs):
    return model.Index(simple_index_dict(title, he_title, depth=depth, **kwargs)).save()


def complex_index_dict(title, he_title, categories=None):
    """
    Root SchemaNode with a named depth-1 node "Intro" and a depth-2 default node, i.e. refs
    look like "<title>, Intro 3" and "<title> 2:1".
    """
    return {
        "title": title,
        "categories": categories or ["Liturgy"],
        "schema": {
            "nodeType": "SchemaNode",
            "key": title,
            "titles": [
                {"lang": "en", "text": title, "primary": True},
                {"lang": "he", "text": he_title, "primary": True},
            ],
            "nodes": [
                {
                    "nodeType": "JaggedArrayNode",
                    "key": "Intro",
                    "titles": [
                        {"lang": "en", "text": "Intro", "primary": True},
                        {"lang": "he", "text": "הקדמה", "primary": True},
                    ],
                    "depth": 1,
                    "sectionNames": ["Paragraph"],
                    "addressTypes": ["Integer"],
                },
                {
                    "nodeType": "JaggedArrayNode",
                    "key": "default",
                    "default": True,
                    "depth": 2,
                    "sectionNames": ["Chapter", "Verse"],
                    "addressTypes": ["Integer", "Integer"],
                },
            ],
        },
    }


def make_complex_index(title, he_title, **kwargs):
    return model.Index(complex_index_dict(title, he_title, **kwargs)).save()


def make_commentary_index(title, he_title, base_title, mapping="many_to_one", depth=3):
    section_names = ["Chapter", "Verse", "Comment"][:depth]
    return model.Index(
        simple_index_dict(
            title,
            he_title,
            depth=depth,
            section_names=section_names,
            dependence="Commentary",
            base_text_titles=[base_title],
            base_text_mapping=mapping,
        )
    ).save()


def make_version(title, vtitle_, language="en", chapter=None, **extra):
    d = {
        "title": title,
        "versionTitle": vtitle_,
        "versionSource": "https://example.com/wpchar",
        "language": language,
        "chapter": chapter if chapter is not None else [],
    }
    d.update(extra)
    return model.Version(d).save()


# ---------------------------------------------------------------------------------------------
# Cleanup
# ---------------------------------------------------------------------------------------------

_HISTORY_REF_FIELDS = [
    "ref",
    "title",
    "version",
    "new.refs",
    "old.refs",
    "new.ref",
    "old.ref",
    "new.title",
    "old.title",
]


def _history_query(pattern):
    return {"$or": [{f: {"$regex": pattern}} for f in _HISTORY_REF_FIELDS]}


def _prefix_regex(title):
    """
    A plain-prefix regex for `title`. Unlike Ref.regex() (which contains an alternation group and
    escaped spaces), a plain prefix gives MongoDB tight index bounds on `refs`, so cleanup does not
    scan the multi-million-document links index.
    """
    if re.fullmatch(r"[A-Za-z ]+", title):
        return "^" + title
    return "^" + re.escape(title)


def purge_title(title):
    """
    Remove every record this suite can create for `title`.

    Deliberately does NOT go through Index.delete(): its link cascade queries with Ref.regex(),
    which cannot use an index and costs a full scan of the links index per deleted book. Teardown
    is not the behaviour under test (the delete cascade is pinned by its own tests), so this drops
    the in-process library caches with the same library calls the cascade uses and removes the
    records with indexed prefix queries.
    """
    try:
        idx = model.library.get_index(title)
    except BookNameError:
        idx = None
    if idx is not None:
        model.library.remove_index_record_from_cache(idx)
        model.library.reset_text_titles_cache()
        try:
            model.library.delete_index_from_toc(idx)
        except Exception:
            pass
    if BACKEND == "postgres":
        # by key, in one transaction (write_path_backends.purge_work_rows); the Mongo overlay of the test is dropped
        backends.purge_work_rows(title)
        return
    pattern = _prefix_regex(title)
    db.index.delete_many({"title": title})
    db.texts.delete_many({"title": title})
    db.vstate.delete_many({"title": title})
    db.links.delete_many({"refs": {"$regex": pattern}})
    db.notes.delete_many({"ref": {"$regex": pattern}})
    db.index_queue.delete_many({"ref": {"$regex": pattern}})
    db.history.delete_many(_history_query(re.escape(title)))


def purge_profiles():
    db.profiles.delete_many({"id": TEST_UID})


def purge_all_wpchar_records():
    """Sweep anything with the WPChar prefix (all runs). Used as a last-resort cleanup."""
    if BACKEND == "postgres":
        backends.purge_postgres_prefix()
        return
    for d in db.index.find({"title": {"$regex": f"^{PREFIX} "}}, {"title": 1}):
        purge_title(d["title"])
    pattern = f"^{PREFIX} "
    db.texts.delete_many({"$or": [{"title": {"$regex": pattern}}, {"versionTitle": {"$regex": pattern}}]})
    db.vstate.delete_many({"title": {"$regex": pattern}})
    db.links.delete_many({"refs": {"$regex": pattern}})
    db.notes.delete_many({"ref": {"$regex": pattern}})
    db.index_queue.delete_many({"ref": {"$regex": pattern}})
    db.history.delete_many(_history_query(PREFIX))


def leftover_counts(pattern=f"^{PREFIX} "):
    """
    Counts of records whose identifying fields match `pattern` -- used to verify cleanup. Keep the
    pattern anchored: an unanchored regex cannot use the `refs` index and scans every link.
    """
    if BACKEND == "postgres":
        return backends.postgres_leftover_counts()
    return {
        "index": db.index.count_documents({"title": {"$regex": pattern}}),
        "texts": db.texts.count_documents(
            {"$or": [{"title": {"$regex": pattern}}, {"versionTitle": {"$regex": pattern}}]}
        ),
        "links": db.links.count_documents({"refs": {"$regex": pattern}}),
        "vstate": db.vstate.count_documents({"title": {"$regex": pattern}}),
        "history": db.history.count_documents(_history_query(pattern.lstrip("^"))),
        "notes": db.notes.count_documents({"ref": {"$regex": pattern}}),
        "index_queue": db.index_queue.count_documents({"ref": {"$regex": pattern}}),
    }


class TitleRegistry:
    """
    Hands out unique titles and purges everything created for them on teardown -- also when the
    test failed half-way. Titles are purged in reverse registration order so a dependent
    commentary is removed before its base text.
    """

    def __init__(self):
        self._titles = []

    def new(self, kind):
        en, he = unique_titles(kind)
        self._titles.append(en)
        return en, he

    def add(self, title):
        """Register an extra title (e.g. the target of a rename) for cleanup."""
        self._titles.append(title)
        return title

    def purge(self):
        for title in reversed(self._titles):
            purge_title(title)
        purge_profiles()
        if BACKEND == "postgres":
            for docs in MONGO_GUARD.stores.values():
                docs.clear()


# ---------------------------------------------------------------------------------------------
# External resources, lexicons, terms and categories (wp_resources_test, wp_lexicon_test,
# wp_terms_categories_test): recognisable keys and cleanup by key
# ---------------------------------------------------------------------------------------------

SLUG_PREFIX = backends.TOPIC_PREFIX  # "wpchar-": hosts of fixture URLs, manuscript and linker-term slugs


def unique_host(kind="site"):
    """A fixture host name unique to this run and call: `wpchar-<kind>-<tag>.test`."""
    return f"{SLUG_PREFIX}{kind}-{RUN_TAG}{_letters(next(_counter), string.ascii_lowercase)}.test"


def unique_name(kind):
    """A fixture name unique to this run and call (terms, schemes, categories, lexicons, manuscripts): the
    English name and a Hebrew one."""
    return unique_titles(kind)


def purge_resources():
    """Remove every fixture website, webpage, manuscript (and its pages), media record, and the guides and passages
    of fixture works. On Postgres by key (write_path_backends.purge_resource_rows)."""
    from sefaria.system.cache import gen_cache

    if BACKEND == "postgres":
        vocab_backends.purge_resource_rows()
    else:
        url = {"$regex": f"^https?://{SLUG_PREFIX}"}
        db.webpages.delete_many({"url": url})
        db.webpages_long_urls.delete_many({"url": url})
        db.websites.delete_many({"name": {"$regex": f"^{PREFIX} "}})
        db.manuscript_pages.delete_many({"manuscript_slug": {"$regex": f"^{SLUG_PREFIX}"}})
        db.manuscripts.delete_many({"slug": {"$regex": f"^{SLUG_PREFIX}"}})
        db.media.delete_many({"media_url": url})
        db.guide.delete_many({"ref": {"$regex": f"^{PREFIX} "}})
        db.passage.delete_many({"full_ref": {"$regex": f"^{PREFIX} "}})
    gen_cache.invalidate_local("websites_data")


def purge_lexicons(entries_only=False):
    """Remove the fixture lexicons (`WPChar ...`) and their entries (`entries_only`: before the fixture dictionary
    work is purged; the lexicon itself after it)."""
    if BACKEND == "postgres":
        vocab_backends.purge_lexicon_rows(entries_only=entries_only)
        return
    db.lexicon_entry.delete_many({"parent_lexicon": {"$regex": f"^{PREFIX} "}})
    if not entries_only:
        db.lexicon.delete_many({"name": {"$regex": f"^{PREFIX} "}})
    db.history.delete_many({"rev_type": {"$regex": "lexicon_entry$"}, "new.parent_lexicon": {"$regex": f"^{PREFIX} "}})


def purge_vocabulary(toc=False):
    """Remove the fixture categories, terms, term schemes and linker terms, and bring the library's term mapping
    (and, if a test put fixture categories into it, the table of contents) back in line."""
    if BACKEND == "postgres":
        vocab_backends.purge_vocabulary_rows()
    else:
        db.category.delete_many({"path": {"$regex": f"^{PREFIX} "}})
        db.term.delete_many({"name": {"$regex": f"^{PREFIX} "}})
        db.term_scheme.delete_many({"name": {"$regex": f"^{PREFIX}"}})
        db.non_unique_terms.delete_many({"slug": {"$regex": f"^{SLUG_PREFIX}"}})
        db.history.delete_many(
            {"rev_type": {"$regex": "(term|category)$"}, "$or": [
                {"new.name": {"$regex": f"^{PREFIX} "}}, {"old.name": {"$regex": f"^{PREFIX} "}},
                {"new.path": {"$regex": f"^{PREFIX} "}}, {"old.path": {"$regex": f"^{PREFIX} "}},
            ]}
        )  # fmt: skip
    model.library.get_simple_term_mapping(rebuild=True)
    if toc:
        model.library.rebuild_toc()
