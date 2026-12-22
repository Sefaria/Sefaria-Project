"""The author's chapter headings, stored as a titled alt structure over the book's numbered text.

The builder tests are pure. The persistence tests run the real model layer on the mocked
Mongo, like tasks_test.py, and remove the book they create."""

from datetime import datetime
from types import SimpleNamespace

import pytest

from sefaria.community_books.errors import PersistenceError
from sefaria.community_books.parser import (
    ALT_STRUCT_NAME,
    Chapter,
    ParseResult,
    Section,
    build_alt_structs,
    build_schema,
)
from sefaria.community_books.service import CommunityBookService, IndexRepository, UploadForm
from sefaria.community_books.statuses import CommunityBookStatus
from sefaria.model import Index, Ref, library
from sefaria.system.database import db

from .service_test import FakeClock, FakeLedger, FakeRepository, FakeStorage, FakeUploadedFile, _docx_bytes, _user

TITLE = "Alt Struct Community Book"
SUBMITTER_ID = 9301


def _chapter(title, *section_titles):
    sections = [Section(title=s, content=[f"{s} text"], word_count=2) for s in section_titles]
    content = [] if sections else [f"{title} text"]
    return Chapter(title=title, sections=sections, content=content, word_count=2)


def _result(*chapters, depth=1):
    return ParseResult(chapters=list(chapters), total_words=2 * len(chapters), structure_depth=depth)


def _titles(node):
    """(English primary, Hebrew primary) of a serialized node."""
    primary = {t["lang"]: t["text"] for t in node["titles"] if t.get("primary")}
    return primary["en"], primary["he"]


def _chapter_nodes(alt_structs):
    return alt_structs[ALT_STRUCT_NAME]["nodes"]


# --- Builder ---


def test_alt_struct_one_level_book_maps_each_heading_to_its_chapter():
    alt = build_alt_structs(_result(_chapter("Beginnings"), _chapter("The Road")), TITLE, is_hebrew=False)

    assert [(n["nodeType"], n["depth"], n["wholeRef"], n["refs"], _titles(n)) for n in _chapter_nodes(alt)] == [
        ("ArrayMapNode", 0, f"{TITLE} 1", [], ("Beginnings", "פרק א")),
        ("ArrayMapNode", 0, f"{TITLE} 2", [], ("The Road", "פרק ב")),
    ]


def test_alt_struct_two_level_book_titles_chapters_and_maps_each_section():
    result = _result(_chapter("First", "Opening", "Middle"), _chapter("Second", "Close"), depth=2)

    chapters = _chapter_nodes(build_alt_structs(result, TITLE, is_hebrew=False))

    assert [(_titles(ch), [(s["nodeType"], s["wholeRef"], _titles(s)) for s in ch["nodes"]]) for ch in chapters] == [
        (
            ("First", "פרק א"),
            [
                ("ArrayMapNode", f"{TITLE} 1:1", ("Opening", "סעיף א")),
                ("ArrayMapNode", f"{TITLE} 1:2", ("Middle", "סעיף ב")),
            ],
        ),
        (("Second", "פרק ב"), [("ArrayMapNode", f"{TITLE} 2:1", ("Close", "סעיף א"))]),
    ]


def test_alt_struct_hebrew_book_keeps_hebrew_headings_and_numbers_english():
    result = _result(_chapter("פתיחה", "ראשון"), _chapter("סיום", "אחרון"), depth=2)

    chapters = _chapter_nodes(build_alt_structs(result, TITLE, is_hebrew=True))

    assert [(_titles(ch), _titles(ch["nodes"][0])) for ch in chapters] == [
        (("Chapter 1", "פתיחה"), ("Section 1", "ראשון")),
        (("Chapter 2", "סיום"), ("Section 1", "אחרון")),
    ]


def test_alt_struct_hebrew_book_blank_section_heading_gets_a_hebrew_numeral():
    result = _result(_chapter("פתיחה", "  "), _chapter("סיום", "אחרון"), depth=2)

    first_section = _chapter_nodes(build_alt_structs(result, TITLE, is_hebrew=True))[0]["nodes"][0]

    assert _titles(first_section) == ("Section 1", "סעיף א")


def test_alt_struct_hyphens_and_accents_become_an_ascii_english_title():
    result = _result(_chapter("Part-One \u2014 D\u00e9but"), _chapter("Well\u2011Known"))

    assert [_titles(n)[0] for n in _chapter_nodes(build_alt_structs(result, TITLE, is_hebrew=False))] == [
        "Part One Debut",
        "Well Known",
    ]


def test_alt_struct_english_book_with_a_heading_that_has_no_ascii_falls_back_to_the_number():
    result = _result(_chapter("Opening"), _chapter("פרק שני"))

    assert [_titles(n) for n in _chapter_nodes(build_alt_structs(result, TITLE, is_hebrew=False))] == [
        ("Opening", "פרק א"),
        ("Chapter 2", "פרק ב"),
    ]


UNSAFE_HEADINGS = ["Hello, World", "Mr. Smith: a/b", "a_b", "...", " , : / "]


def test_alt_struct_english_headings_lose_punctuation_a_title_cannot_carry():
    result = _result(*(_chapter(h) for h in UNSAFE_HEADINGS))
    assert [_titles(n)[0] for n in _chapter_nodes(build_alt_structs(result, TITLE, is_hebrew=False))] == [
        "Hello World",
        "Mr Smith a b",
        "a b",
        "Chapter 4",
        "Chapter 5",
    ]


def test_alt_struct_hebrew_headings_lose_punctuation_a_title_cannot_carry():
    result = _result(_chapter("שלום, עולם"), _chapter("א:ב-ג"), _chapter(",.:"))
    assert [_titles(n)[1] for n in _chapter_nodes(build_alt_structs(result, TITLE, is_hebrew=True))] == [
        "שלום עולם",
        "א ב ג",
        "פרק ג",
    ]


@pytest.mark.parametrize("is_hebrew", [False, True])
def test_alt_struct_punctuated_headings_save_and_their_alt_refs_resolve(clean_book, repo, is_hebrew):
    headings = ["שלום, עולם", "א:ב/ג"] if is_hebrew else ["Hello, World", "Mr. Smith: a/b"]
    alt = build_alt_structs(_result(*(_chapter(h) for h in headings)), TITLE, is_hebrew=is_hebrew)

    fields = _index_fields()
    fields["schema"] = build_schema(2, TITLE, "ספר בדיקה")
    repo.save_submission(fields, _version_attrs(), alt)

    base = "ספר בדיקה" if is_hebrew else TITLE
    names = [_titles(n)[1 if is_hebrew else 0] for n in _chapter_nodes(alt)]
    assert [Ref(f"{base}, {name}").normal() for name in names] == [f"{TITLE} 1", f"{TITLE} 2"]


def test_alt_struct_duplicate_titles_within_a_level_get_a_numeric_suffix():
    result = _result(_chapter("Part-A"), _chapter("Part A"), _chapter("Part A 2"), _chapter("Part\u2013A"))

    assert [_titles(n)[0] for n in _chapter_nodes(build_alt_structs(result, TITLE, is_hebrew=False))] == [
        "Part A",
        "Part A 3",
        "Part A 2",
        "Part A 4",
    ]


def test_alt_struct_duplicate_hebrew_headings_get_a_numeric_suffix():
    result = _result(_chapter("פתיחה "), _chapter("פתיחה"))

    assert [_titles(n)[1] for n in _chapter_nodes(build_alt_structs(result, TITLE, is_hebrew=True))] == [
        "פתיחה",
        "פתיחה 2",
    ]


def test_alt_struct_sections_in_different_chapters_may_share_a_title():
    result = _result(_chapter("One", "Notes"), _chapter("Two", "Notes"), depth=2)

    chapters = _chapter_nodes(build_alt_structs(result, TITLE, is_hebrew=False))

    assert [_titles(ch["nodes"][0])[0] for ch in chapters] == ["Notes", "Notes"]


# --- Confirm ---


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", [("Beginnings", "פרק א"), ("The Road", "פרק ב")]),
        ("he", [("Chapter 1", "Beginnings"), ("Chapter 2", "The Road")]),
    ],
)
def test_alt_struct_confirm_hands_the_parsed_headings_to_the_repository(language, expected):
    repo = FakeRepository()
    service = CommunityBookService(
        repository=repo,
        storage=FakeStorage(),
        clock=FakeClock(),
        ledger=FakeLedger(),
        settings=SimpleNamespace(COMMUNITY_BOOK_ADMIN_IDS=[]),
        notifier=lambda *args: None,
        parser=lambda file_obj, fmt, depth: _result(_chapter("Beginnings"), _chapter("The Road")),
    )
    uploader = _user(1)
    form = UploadForm(title_en="Confirmed Book", title_he="ספר", language=language)
    token = service.upload(uploader, FakeUploadedFile(_docx_bytes()), form)["upload_token"]

    service.confirm(uploader, token)

    nodes = _chapter_nodes(repo.stored("Confirmed Book").alt_structs)
    assert [(n["wholeRef"], _titles(n)) for n in nodes] == [
        (f"Confirmed Book {n}", titles) for n, titles in enumerate(expected, start=1)
    ]


# --- Persistence ---

CHAPTER = [["First opening", "First middle"], ["Second close"]]
FIRST = _result(_chapter("First", "Opening", "Middle"), _chapter("Second", "Close"), depth=2)
SECOND = _result(_chapter("Prologue", "Dawn", "Noon"), _chapter("Epilogue", "Dusk"), depth=2)


def _index_fields() -> dict:
    return {
        "title": TITLE,
        "schema": build_schema(2, TITLE, f"{TITLE} he"),
        "communityBook": {
            "status": CommunityBookStatus.SUBMITTED,
            "submittedBy": SUBMITTER_ID,
            "submittedAt": datetime(2026, 12, 1),
            "reviewedBy": None,
            "rejectionReason": None,
            "topics": [],
        },
        "enDesc": "",
        "heDesc": "",
    }


def _version_attrs(chapter=CHAPTER) -> dict:
    return {
        "language": "en",
        "versionTitle": "Author Submission - Tester",
        "versionSource": "memory://alt-struct",
        "chapter": chapter,
        "actualLanguage": "en",
        "isSource": True,
        "isPrimary": True,
        "direction": "ltr",
    }


def _refused_alt_structs() -> dict:
    """A structure Index refuses to save: a primary English title with a hyphen."""
    alt = build_alt_structs(FIRST, TITLE, is_hebrew=False)
    _chapter_nodes(alt)[0]["titles"][0]["text"] = "Not-Allowed"
    return alt


def _purge() -> None:
    if TITLE in library._index_map:
        library.remove_index_record_from_cache(library._index_map[TITLE])
    db.index.delete_many({"title": TITLE})
    db.texts.delete_many({"title": TITLE})
    db.vstate.delete_many({"title": TITLE})
    db.history.delete_many({"ref": {"$regex": f"^{TITLE}"}})
    db.index_queue.delete_many({"ref": {"$regex": f"^{TITLE}"}})


@pytest.fixture
def clean_book():
    _purge()
    yield
    _purge()
    library.rebuild_toc()


@pytest.fixture
def repo():
    return IndexRepository(publisher=lambda title: None)


def _stored_chapter_titles() -> list:
    stored = db.index.find_one({"title": TITLE})
    return [
        (_titles(ch)[0], [_titles(s)[0] for s in ch["nodes"]]) for ch in stored["alt_structs"][ALT_STRUCT_NAME]["nodes"]
    ]


def _reject_stored_book(repo) -> None:
    idx = Index().load({"title": TITLE})
    idx.communityBook["status"] = CommunityBookStatus.REJECTED
    idx.communityBook["rejectionReason"] = "No"
    repo.save(idx)


def test_alt_struct_is_stored_with_the_index_and_its_titles_resolve_to_the_text(clean_book, repo):
    repo.save_submission(_index_fields(), _version_attrs(), build_alt_structs(FIRST, TITLE, is_hebrew=False))

    assert (
        _stored_chapter_titles(),
        Ref(f"{TITLE}, First, Middle").normal(),
        Ref(f"{TITLE}, Second, Close").text("en").text,
    ) == (
        [("First", ["Opening", "Middle"]), ("Second", ["Close"])],
        f"{TITLE} 1:2",
        "Second close",
    )


def test_alt_struct_titles_reach_the_reader_alts_of_a_chapter(clean_book, repo):
    repo.save_submission(_index_fields(), _version_attrs(), build_alt_structs(FIRST, TITLE, is_hebrew=False))

    alts = library.get_index(TITLE).get_trimmed_alt_structs_for_ref(Ref(f"{TITLE} 1"))

    assert [(a["en"], a["he"]) for a in alts] == [(["Opening"], ["סעיף א"]), (["Middle"], ["סעיף ב"])]


def test_resubmit_replaces_the_alt_struct(clean_book, repo):
    repo.save_submission(_index_fields(), _version_attrs(), build_alt_structs(FIRST, TITLE, is_hebrew=False))
    _reject_stored_book(repo)

    repo.save_submission(_index_fields(), _version_attrs(), build_alt_structs(SECOND, TITLE, is_hebrew=False))

    assert (_stored_chapter_titles(), Ref(f"{TITLE}, Epilogue, Dusk").normal()) == (
        [("Prologue", ["Dawn", "Noon"]), ("Epilogue", ["Dusk"])],
        f"{TITLE} 2:1",
    )


def test_resubmit_rollback_restores_the_previous_alt_struct_and_text(clean_book, repo):
    repo.save_submission(_index_fields(), _version_attrs(), build_alt_structs(FIRST, TITLE, is_hebrew=False))
    _reject_stored_book(repo)

    with pytest.raises(PersistenceError):
        repo.save_submission(_index_fields(), _version_attrs([["Replaced"], ["Text"]]), _refused_alt_structs())

    stored = db.index.find_one({"title": TITLE})
    assert (
        _stored_chapter_titles(),
        stored["communityBook"]["status"],
        [v["chapter"] for v in db.texts.find({"title": TITLE})],
        Ref(f"{TITLE}, First, Middle").normal(),
    ) == (
        [("First", ["Opening", "Middle"]), ("Second", ["Close"])],
        CommunityBookStatus.REJECTED,
        [CHAPTER],
        f"{TITLE} 1:2",
    )


def test_rollback_of_a_new_book_whose_alt_struct_is_refused_leaves_nothing(clean_book, repo):
    with pytest.raises(PersistenceError):
        repo.save_submission(_index_fields(), _version_attrs(), _refused_alt_structs())

    assert (db.index.count_documents({"title": TITLE}), db.texts.count_documents({"title": TITLE})) == (0, 0)


# --- default_struct: the reader uses an alt structure as the contents only when the Index names it ---


def _stored_default_struct():
    return db.index.find_one({"title": TITLE}).get("default_struct")


def test_confirm_names_the_alt_struct_as_the_default_struct_the_reader_reads(clean_book, repo):
    repo.save_submission(_index_fields(), _version_attrs(), build_alt_structs(FIRST, TITLE, is_hebrew=False))

    details = library.get_index(TITLE).contents(v2=True)

    assert (_stored_default_struct(), details.get("default_struct"), ALT_STRUCT_NAME in details["alts"]) == (
        ALT_STRUCT_NAME,
        ALT_STRUCT_NAME,
        True,
    )


def test_resubmit_keeps_the_default_struct_consistent_with_the_new_alt_struct(clean_book, repo):
    repo.save_submission(_index_fields(), _version_attrs(), build_alt_structs(FIRST, TITLE, is_hebrew=False))
    _reject_stored_book(repo)

    repo.save_submission(_index_fields(), _version_attrs(), build_alt_structs(SECOND, TITLE, is_hebrew=False))

    details = library.get_index(TITLE).contents(v2=True)
    assert (_stored_default_struct(), details.get("default_struct") in details["alts"]) == (ALT_STRUCT_NAME, True)


def test_resubmit_without_headings_drops_the_default_struct_with_the_alt_struct(clean_book, repo):
    repo.save_submission(_index_fields(), _version_attrs(), build_alt_structs(FIRST, TITLE, is_hebrew=False))
    _reject_stored_book(repo)

    repo.save_submission(_index_fields(), _version_attrs(), None)

    stored = db.index.find_one({"title": TITLE})
    assert ("alt_structs" in stored, "default_struct" in stored) == (False, False)


def test_resubmit_rollback_restores_the_default_struct(clean_book, repo):
    repo.save_submission(_index_fields(), _version_attrs(), build_alt_structs(FIRST, TITLE, is_hebrew=False))
    _reject_stored_book(repo)

    with pytest.raises(PersistenceError):
        repo.save_submission(_index_fields(), _version_attrs([["Replaced"], ["Text"]]), _refused_alt_structs())

    assert _stored_default_struct() == ALT_STRUCT_NAME
