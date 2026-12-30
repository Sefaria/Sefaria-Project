import datetime
import re
from io import StringIO

import mongomock
import pytest
from bson import Int64, ObjectId
from django.core.management import CommandError, call_command

from sefaria.helper import book_copy as bc
from sefaria.helper import book_refresh as br


def _plan(report, src, dst, **kwargs):
    """What import_books would do with an export of `report`'s books from `src`."""
    return bc.build_plan({"books": report["books"], "docs": bc.collect(report["books"], src)}, dst, **kwargs)


def test_title_regex_matches_only_refs_of_the_book():
    rx = re.compile(bc.title_regex(["Kehati on Mishnah Berakhot"]))
    for ref in ("Kehati on Mishnah Berakhot", "Kehati on Mishnah Berakhot 1:2", "Kehati on Mishnah Berakhot, Intro 3"):
        assert rx.match(ref), ref
    for ref in ("Kehati on Mishnah Berakhot2 1", "Kehati on Mishnah Berakhota 1", "Mishnah Berakhot 1:1"):
        assert not rx.match(ref), ref
    assert re.match(bc.title_regex(["A (B) C."]), "A (B) C. 1")
    assert not re.match(bc.title_regex(["A (B) C."]), "A xBx Cx 1")


def test_ref_book_picks_the_longest_matching_title():
    titles = {"Mishnah Berakhot", "Kehati on Mishnah Berakhot"}
    assert bc.ref_book("Kehati on Mishnah Berakhot 1:1:1", titles) == "Kehati on Mishnah Berakhot"
    assert bc.ref_book("Mishnah Berakhot 1:1", titles) == "Mishnah Berakhot"
    assert bc.ref_book("Mishnah Berakhot", titles) == "Mishnah Berakhot"
    assert bc.ref_book("Kehati on Mishnah Berakhot, Introduction 2", titles) == "Kehati on Mishnah Berakhot"
    assert bc.ref_book("Mishnah Peah 1:1", titles) is None


def test_shared_cache_keys_cover_what_a_starting_process_reads():
    from sefaria.model import library

    library_keys = {scache_key for _, scache_key, _ in library._shared_cache_objects.values()}
    assert library_keys <= set(bc.SHARED_CACHE_KEYS)


# --- plan / execute / undo over two in-memory databases ---

KEHATI = ["Mishnah", "Modern Commentary on Mishnah", "Kehati"]
GOOD_LINK, ORPHAN_LINK = ObjectId(), ObjectId()


def _index(title, categories, he=None):
    return {
        "title": title,
        "categories": categories,
        "schema": {"titles": [{"lang": "en", "text": title}, {"lang": "he", "text": he or title[::-1]}]},
    }


def _book(title, base, errors=(), authors=()):
    """One book as book_export.check_book reports it."""
    return {
        "errors": list(errors),
        "titles": [title, title[::-1]],
        "base_text_titles": [base],
        "terms": ["Introduction", "Kehati"],
        "category_paths": [KEHATI[:1], KEHATI[:2], KEHATI],
        "versions": [["he", "v"]],
        "segments": [f"{title} 1:1:1", f"{title} 1:1:2"],
        "link_ids": [str(GOOD_LINK), str(ORPHAN_LINK)],
        "authors": list(authors),
    }


@pytest.fixture
def dbs():
    client = mongomock.MongoClient()
    src, dst = client["src"], client["dst"]
    for db in (src, dst):  # prod already has the base text, the top categories and one term
        db.index.insert_one(_index("Mishnah Berakhot", ["Mishnah", "Seder Zeraim"]))
        db.category.insert_many(
            [
                {"path": KEHATI[:1], "sharedTitle": "Mishnah"},
                {"path": KEHATI[:2], "sharedTitle": "Modern"},
            ]
        )
        db.term.insert_one({"name": "Introduction", "titles": [{"lang": "en", "text": "Introduction"}]})
    src.category.insert_one({"path": KEHATI, "sharedTitle": "Kehati"})
    src.term.insert_one({"name": "Kehati", "titles": [{"text": "Kehati"}]})
    src.index.insert_many([_index("Kehati on Mishnah Berakhot", KEHATI), _index("Kehati on Mishnah Peah", KEHATI)])
    src.texts.insert_one({"title": "Kehati on Mishnah Berakhot", "versionTitle": "v", "language": "he"})
    src.vstate.insert_one({"title": "Kehati on Mishnah Berakhot"})
    src.links.insert_many(
        [
            {"_id": GOOD_LINK, "refs": ["Mishnah Berakhot 1:1", "Kehati on Mishnah Berakhot 1:1:1"]},
            {"_id": ORPHAN_LINK, "refs": ["Kehati on Mishnah Berakhot 1:1:2", "Tosefta Berakhot 1:1"]},
        ]
    )
    report = {
        "books": {
            "Kehati on Mishnah Berakhot": _book("Kehati on Mishnah Berakhot", "Mishnah Berakhot"),
            "Kehati on Mishnah Peah": _book("Kehati on Mishnah Peah", "Mishnah Peah"),  # base text nowhere
            "Broken": _book("Broken", "Mishnah Berakhot", errors=["index: IndexSchemaError: bad"]),
        }
    }
    return report, src, dst


def test_plan_copies_only_whats_new_and_drops_books_that_cant_go(dbs):
    report, src, dst = dbs

    plan = _plan(report, src, dst)

    assert plan.books == ["Kehati on Mishnah Berakhot"]
    assert "base text" in plan.dropped["Kehati on Mishnah Peah"]
    assert "invalid on the cauldron" in plan.dropped["Broken"]
    assert [c["path"] for c in plan.docs["category"]] == [KEHATI]
    assert [t["name"] for t in plan.docs["term"]] == ["Kehati"]
    assert plan.existing_terms == ["Introduction"]
    assert [link["_id"] for link in plan.docs["links"]] == [GOOD_LINK]
    assert len(plan.skipped_links) == 1
    assert len(plan.docs["index_queue"]) == 2  # 2 segments x 1 version
    assert not plan.errors


def test_execute_then_undo_leaves_prod_as_it_was(dbs):
    report, src, dst = dbs
    before = {c: dst[c].count_documents({}) for c in bc.INSERT_ORDER}
    plan = _plan(report, src, dst)
    inserted = {}

    bc.execute(plan, dst, lambda coll, ids: inserted.__setitem__(coll, ids))

    assert dst.index.find_one({"title": "Kehati on Mishnah Berakhot"})
    assert dst.category.find_one({"path": KEHATI})
    assert _plan(report, src, dst).books == []  # now it's on prod, so a second run drops it

    bc.undo(dst, inserted)
    assert {c: dst[c].count_documents({}) for c in bc.INSERT_ORDER} == before


def test_a_title_collision_drops_the_book(dbs):
    report, src, dst = dbs
    dst.index.insert_one(_index("Other Name", ["Mishnah"], he="Kehati on Mishnah Berakhot"))

    plan = _plan(report, src, dst)

    assert "Kehati on Mishnah Berakhot" not in plan.books
    assert "already on prod" in plan.dropped["Kehati on Mishnah Berakhot"]  # dest defaults to prod


def test_a_new_term_reusing_an_existing_title_blocks_the_copy(dbs):
    report, src, dst = dbs
    dst.term.insert_one({"name": "Kehati-ish", "titles": [{"text": "Kehati"}]})

    plan = _plan(report, src, dst)

    assert any("Kehati-ish" in e for e in plan.errors)
    with pytest.raises(bc.BookCopyError):
        bc.execute(plan, dst, lambda *a: None)


def test_a_link_citing_a_prod_book_by_an_alternate_title_is_kept(dbs):
    report, src, dst = dbs
    dst.index.update_one(
        {"title": "Mishnah Berakhot"}, {"$push": {"schema.titles": {"lang": "en", "text": "M. Berakhot"}}}
    )
    src.links.update_one(
        {"_id": ORPHAN_LINK}, {"$set": {"refs": ["Kehati on Mishnah Berakhot 1:1:2", "M. Berakhot 1:2"]}}
    )

    plan = _plan(report, src, dst)

    assert sorted(link["_id"] for link in plan.docs["links"]) == sorted([GOOD_LINK, ORPHAN_LINK])
    assert plan.skipped_links == []


def test_messages_name_the_destination(dbs):
    report, src, dst = dbs
    dst.index.insert_one(_index("Other Name", ["Mishnah"], he="Kehati on Mishnah Berakhot"))

    plan = _plan(report, src, dst, dest="currently-learning")

    assert "already on currently-learning" in plan.dropped["Kehati on Mishnah Berakhot"]
    assert "prod" not in plan.summary()


def test_a_book_whose_author_topic_is_missing_on_the_destination_is_dropped(dbs):
    report, src, dst = dbs
    dst.topics.insert_one({"slug": "pinchas-kehati", "subclass": "author"})
    dst.topics.insert_one({"slug": "not-an-author", "subclass": "person"})
    report["books"]["Kehati on Mishnah Berakhot"]["authors"] = ["pinchas-kehati", "not-an-author"]

    plan = _plan(report, src, dst)

    assert "author topic not on prod: not-an-author" in plan.dropped["Kehati on Mishnah Berakhot"]

    report["books"]["Kehati on Mishnah Berakhot"]["authors"] = ["pinchas-kehati"]
    assert _plan(report, src, dst).books == ["Kehati on Mishnah Berakhot"]


def test_links_to_a_selected_book_already_on_the_destination_are_kept(dbs):
    # The selection includes a book prod already has (e.g. a rerun of a category): it is dropped, but
    # its refs are on prod, so links between it and a new book still go.
    report, src, dst = dbs
    report["books"]["Mishnah Berakhot"] = _book("Mishnah Berakhot", "Mishnah Berakhot")

    plan = _plan(report, src, dst)

    assert "already on prod" in plan.dropped["Mishnah Berakhot"]
    assert GOOD_LINK in [link["_id"] for link in plan.docs["links"]]


def test_an_insert_stopped_by_ctrl_c_has_already_recorded_its_ids(dbs, monkeypatch):
    report, src, dst = dbs
    plan = _plan(report, src, dst)
    inserted = {}

    class Interrupted:
        def insert_many(self, docs, ordered=True):
            raise KeyboardInterrupt

    monkeypatch.setattr(bc, "_taken_ids", lambda *args: set())
    with pytest.raises(KeyboardInterrupt):
        bc.execute(plan, {"term": Interrupted()}, lambda coll, ids: inserted.__setitem__(coll, ids))

    assert list(inserted["term"]) == [d["_id"] for d in plan.docs["term"]]


@pytest.mark.parametrize(
    "where, collection, query, reason",
    [
        ("src", "index", {"title": "Kehati on Mishnah Berakhot"}, "marked unreleased on the cauldron"),
        ("src", "texts", {"title": "Kehati on Mishnah Berakhot"}, "has a version marked unreleased"),
        ("src", "category", {"path": KEHATI}, "in a category marked unreleased on the cauldron"),
        ("dst", "category", {"path": KEHATI[:2]}, "in a category marked unreleased on prod"),
        ("dst", "index", {"title": "Mishnah Berakhot"}, "base text is marked unreleased on prod"),
    ],
)
def test_a_book_that_would_arrive_hidden_is_dropped(dbs, where, collection, query, reason):
    report, src, dst = dbs
    {"src": src, "dst": dst}[where][collection].update_one(query, {"$set": {"unreleased": True}})

    plan = _plan(report, src, dst)

    assert plan.books == []
    assert reason in plan.dropped["Kehati on Mishnah Berakhot"]


def test_an_unreleased_link_is_skipped(dbs):
    report, src, dst = dbs
    src.links.update_one({"_id": GOOD_LINK}, {"$set": {"unreleased": True}})

    plan = _plan(report, src, dst)

    assert plan.docs["links"] == []
    assert any("unreleased" in reason for _, reason in plan.skipped_links)


def test_a_bundle_carries_documents_exactly(tmp_path):
    path = str(tmp_path / "b.bson.gz")
    doc = {"_id": ObjectId(), "n": Int64(5), "f": 1.0, "t": "בראשית", "when": datetime.datetime(2026, 1, 2)}
    bc.write_bundle(path, "my-cauldron", {"B": {"errors": []}}, {"texts": [doc]})

    bundle = bc.read_bundle(path)

    assert bundle == {"source": "my-cauldron", "books": {"B": {"errors": []}}, "docs": {"texts": [doc]}}
    assert isinstance(bundle["docs"]["texts"][0]["n"], Int64)


def test_a_bundle_without_its_end_is_refused(tmp_path):
    import gzip

    import bson

    path = tmp_path / "b.bson.gz"
    path.write_bytes(gzip.compress(bson.encode({"kind": "source", "name": "c"})))
    with pytest.raises(bc.BookCopyError, match="incomplete"):
        bc.read_bundle(str(path))


def test_the_toc_check_compares_whole_titles_in_the_toc():
    toc = [
        {"category": "Mishnah", "contents": [{"title": "Kehati on Mishnah Berakhot 2"}, {"title": "פירוש"}]},
        {"category": "Kehati on Mishnah Berakhot notes", "contents": []},
    ]

    titles = br.toc_titles(toc)

    assert "Kehati on Mishnah Berakhot" not in titles  # only inside longer strings
    assert "פירוש" in titles  # non-ASCII matches as itself


def test_escapes_ban_patterns_like_the_varnish_wrapper():
    # Same steps as url_regex/invalidate_title: ":" -> ".", re.escape, spaces -> "_", backslashes doubled.
    assert br.ban_pattern("A (B): C") == r"A\\_\\(B\\)\\.\\_C"


def test_a_base_text_dropped_for_its_author_drops_its_commentary_too(dbs):
    report, src, dst = dbs
    report["books"]["Mishnah Peah"] = _book("Mishnah Peah", "Mishnah Berakhot", authors=["nobody"])
    src.index.insert_one(_index("Mishnah Peah", ["Mishnah"]))

    plan = _plan(report, src, dst)

    assert "author topic" in plan.dropped["Mishnah Peah"]
    assert "base text" in plan.dropped["Kehati on Mishnah Peah"]


@pytest.fixture
def copied(dbs):
    """(dst, ids inserted) after copying Kehati on Mishnah Berakhot with its new term and category."""
    report, src, dst = dbs
    inserted = {}
    bc.execute(_plan(report, src, dst), dst, lambda coll, ids: inserted.__setitem__(coll, ids))
    return dst, inserted


def test_undo_has_nothing_to_keep_when_only_the_run_uses_its_documents(copied):
    dst, inserted = copied

    plan = bc.plan_undo(dst, inserted)

    assert (plan.blockers, plan.warnings, plan.kept_names) == ([], [], [])


def test_undo_keeps_a_category_and_its_term_that_a_later_book_uses(copied):
    dst, inserted = copied
    dst.index.insert_one(_index("Kehati on Mishnah Demai", KEHATI))

    plan = bc.plan_undo(dst, inserted)
    bc.undo(dst, inserted, plan.keep)

    assert not plan.blockers
    assert dst.category.find_one({"path": KEHATI})
    assert dst.term.find_one({"name": "Kehati"})  # used only through the kept category
    assert not dst.index.find_one({"title": "Kehati on Mishnah Berakhot"})


def test_undo_keeps_a_term_used_deep_in_another_books_schema(copied):
    dst, inserted = copied
    other = _index("Other", ["Mishnah"])
    other["schema"]["nodes"] = [{"nodes": [{"sharedTitle": "Kehati"}]}]
    dst.index.insert_one(other)

    assert bc.plan_undo(dst, inserted).kept_names == ["term Kehati"]


def test_undo_is_blocked_by_a_later_commentary_and_later_additions(copied):
    dst, inserted = copied
    title = "Kehati on Mishnah Berakhot"
    dst.index.insert_one({**_index("Notes on Kehati", ["Mishnah"]), "base_text_titles": [title]})
    dst.texts.insert_one({"title": title, "versionTitle": "added later", "language": "en"})
    dst.links.insert_one({"refs": [f"{title} 1:1:2", "Mishnah Berakhot 1:2"]})

    plan = bc.plan_undo(dst, inserted)

    assert plan.blockers == [
        f"Notes on Kehati is a commentary on {title}",
        f"{title}: 1 versions and 1 links were added since",
    ]


@pytest.mark.parametrize(
    "collection, change",
    [
        ("index", {"title": "Renamed"}),
        ("index", {"enDesc": "Better description"}),
        ("texts", {"chapter": [["corrected"]]}),
        ("links", {"type": "commentary"}),
    ],
)
def test_undo_is_blocked_when_a_copied_document_was_edited(copied, collection, change):
    dst, inserted = copied
    _id = next(iter(inserted[collection]))
    dst[collection].update_one({"_id": _id}, {"$set": change})

    plan = bc.plan_undo(dst, inserted)

    assert any("edited since" in b and f"({collection})" in b for b in plan.blockers)
    with pytest.raises(bc.BookCopyError, match="put back"):  # even if edited after the plan was made
        bc.undo(dst, inserted)
    assert dst[collection].find_one({"_id": _id})


def test_an_edit_during_the_undo_puts_back_what_it_deleted(copied):
    dst, inserted = copied
    everything = {c: sorted(dst[c].find(), key=lambda d: str(d["_id"])) for c in bc.INSERT_ORDER}
    edit = {"$set": {"enDesc": "edited while the undo runs"}}

    def beat():
        if not dst.texts.count_documents({}):  # queue, links and texts are gone already
            dst.index.update_one({"title": "Kehati on Mishnah Berakhot"}, edit)

    with pytest.raises(bc.EditedMeanwhile, match="Kehati on Mishnah Berakhot"):
        bc.undo(dst, inserted, beat=beat)

    dst.index.update_one({"title": "Kehati on Mishnah Berakhot"}, {"$unset": {"enDesc": ""}})
    assert {c: sorted(dst[c].find(), key=lambda d: str(d["_id"])) for c in bc.INSERT_ORDER} == everything


def test_undo_keeps_an_edited_category_and_term(copied):
    dst, inserted = copied
    dst.category.update_one({"path": KEHATI}, {"$set": {"enDesc": "New"}})

    plan = bc.plan_undo(dst, inserted)
    bc.undo(dst, inserted, plan.keep)

    assert not plan.blockers
    assert plan.kept_names == ["category " + "/".join(KEHATI), "term Kehati"]
    assert dst.category.find_one({"path": KEHATI})


def test_undo_is_not_blocked_by_what_the_site_rewrites_itself(copied):
    dst, inserted = copied
    dst.vstate.update_one({"title": "Kehati on Mishnah Berakhot"}, {"$set": {"content": "recounted"}})
    dst.index_queue.update_many({}, {"$set": {"generation": 2}})

    plan = bc.plan_undo(dst, inserted)
    bc.undo(dst, inserted, plan.keep)

    assert not plan.blockers
    assert dst.vstate.count_documents({}) == dst.index_queue.count_documents({}) == 0


def test_undo_warns_of_sheets_and_topics_that_cite_the_book(copied):
    dst, inserted = copied
    dst.sheets.insert_one({"id": 1, "includedRefs": ["Kehati on Mishnah Berakhot 1:1"]})
    dst.topic_links.insert_one({"expandedRefs": ["Kehati on Mishnah Berakhot 1:1:1"]})

    plan = bc.plan_undo(dst, inserted)

    assert "1 sheets and 1 topic links" in plan.warnings[0]
    assert not plan.blockers


# --- _ids: a cauldron starts as a copy of prod, so one document can have changed its title on prod since ---


def test_a_book_renamed_on_the_destination_is_dropped_and_survives(dbs):
    report, src, dst = dbs
    index = src.index.find_one({"title": "Kehati on Mishnah Berakhot"})
    dst.index.insert_one({**_index("New Name", KEHATI[:2]), "_id": index["_id"]})

    plan = _plan(report, src, dst)

    assert plan.books == []
    assert "same _id" in plan.dropped["Kehati on Mishnah Berakhot"]


def test_a_book_without_its_index_in_the_export_is_dropped(dbs):
    report, src, dst = dbs
    src.index.delete_one({"title": "Kehati on Mishnah Berakhot"})

    plan = _plan(report, src, dst)

    assert plan.books == [] and not plan.docs["links"]
    assert "missing from the export" in plan.dropped["Kehati on Mishnah Berakhot"]


@pytest.mark.parametrize("title", ["Job_", "job", "Iyov"])
def test_only_a_books_main_title_can_be_exported(monkeypatch, title):
    from types import SimpleNamespace

    from sefaria.helper import book_export

    index = SimpleNamespace(title="Job", _validate=lambda: None)
    monkeypatch.setattr(book_export.library, "get_index", lambda t: index)

    assert book_export.check_books([title])[title]["errors"] == ['not the main title of a book; use "Job"']


ALTERNATE = "Kehati on Mishnah Berakhot"[::-1]


def test_a_link_on_the_destination_by_an_alternate_title_drops_the_book(dbs):
    report, src, dst = dbs
    dst.links.insert_one({"refs": [f"{ALTERNATE} 1:1", "Mishnah Berakhot 1:1"]})

    assert "links already on prod" in _plan(report, src, dst).dropped["Kehati on Mishnah Berakhot"]


def test_a_link_to_a_book_whose_title_only_starts_the_same_doesnt_count(dbs):
    report, src, dst = dbs
    longer = "Kehati on Mishnah Berakhot, Abridged"
    dst.index.insert_one(_index(longer, ["Mishnah"]))
    dst.links.insert_one({"refs": [f"{longer} 1:1", "Mishnah Berakhot 1:1"]})

    assert _plan(report, src, dst).books == ["Kehati on Mishnah Berakhot"]


def test_undo_is_blocked_by_a_later_link_by_an_alternate_title(copied):
    dst, inserted = copied
    dst.links.insert_one({"refs": [f"{ALTERNATE} 1:1", "Mishnah Berakhot 1:1"]})

    assert "0 versions and 1 links were added since" in bc.plan_undo(dst, inserted).blockers[0]


def test_a_link_changed_on_the_destination_is_skipped(dbs):
    report, src, dst = dbs
    dst.links.insert_one({"_id": GOOD_LINK, "refs": ["Mishnah Berakhot 1:1", "Mishnah Berakhot 1:2"]})

    plan = _plan(report, src, dst)

    assert plan.books and not plan.docs["links"]


@pytest.mark.parametrize(
    "collection, other", [("category", {"path": ["Elsewhere"]}), ("term", {"name": "Renamed", "titles": []})]
)
def test_a_renamed_category_or_term_blocks_the_copy(dbs, collection, other):
    report, src, dst = dbs
    ours = src[collection].find_one({"sharedTitle": "Kehati"} if collection == "category" else {"name": "Kehati"})
    dst[collection].insert_one({**other, "_id": ours["_id"]})

    assert any("same _id" in e for e in _plan(report, src, dst).errors)


@pytest.mark.parametrize("collection", ["term", "category", "index", "vstate", "texts", "links"])
def test_a_document_that_took_an_id_after_the_plan_survives_the_failed_copy_and_its_undo(dbs, collection):
    report, src, dst = dbs
    plan, inserted = _plan(report, src, dst), {}
    theirs = {"_id": plan.docs[collection][0]["_id"], "title": "Theirs", "name": "Theirs", "path": ["X"], "refs": []}
    dst[collection].insert_one(theirs)

    with pytest.raises(bc.BookCopyError, match="taken since"):
        bc.execute(plan, dst, inserted.__setitem__)
    bc.undo(dst, inserted, bc.plan_undo(dst, inserted).keep)

    assert dst[collection].find_one({"_id": theirs["_id"]}) == theirs
    assert not dst.index.find_one({"title": "Kehati on Mishnah Berakhot"})


# --- titles of sections ---


def test_tree_titles_are_those_the_library_uses():
    from sefaria.model.schema import SchemaNode

    def titles(en, he, **kwargs):
        return [{"lang": lang, "text": t, "primary": True, **kwargs} for lang, t in (("en", en), ("he", he))]

    leaf = {"nodeType": "JaggedArrayNode", "depth": 1, "addressTypes": ["Integer"], "sectionNames": ["Line"]}
    schema = {
        "key": "Book",
        "titles": titles("Book", "ספר"),
        "nodes": [
            {**leaf, "key": "default", "default": True},
            {
                "key": "Part",
                "titles": titles("Part", "חלק") + [{"lang": "en", "text": "The Part", "presentation": "alone"}],
                "nodes": [{**leaf, "key": "Intro", "titles": titles("Intro", "הקדמה")}],
            },
        ],
    }
    ours = bc.all_titles(schema, {})
    node = SchemaNode(schema)

    assert ours == set(node.all_tree_titles("en")) | set(node.all_tree_titles("he"))
    assert {"Book, Part, Intro", "The Part", "The Part, Intro"} <= ours


@pytest.mark.parametrize("title", ["Kehati on Mishnah Berakhot", "Kehati on Mishnah Berakhot, Introduction"])
def test_a_title_of_a_section_on_the_destination_drops_the_book(dbs, title):
    report, src, dst = dbs
    src.index.update_one(
        {"title": "Kehati on Mishnah Berakhot"}, {"$set": {"schema.nodes": [{"sharedTitle": "Introduction"}]}}
    )
    other = _index("Other", ["Mishnah"])
    other["schema"]["nodes"] = [{"titles": [{"lang": "en", "text": title, "presentation": "alone"}]}]
    dst.index.insert_one(other)

    plan = _plan(report, src, dst)

    assert f'the title "{title}" (in "Other")' in plan.dropped["Kehati on Mishnah Berakhot"]


# --- the run record and the lock ---


@pytest.fixture
def db():
    return mongomock.MongoClient()["dst"]


def test_a_run_records_ids_in_chunks(db, monkeypatch):
    monkeypatch.setattr(bc, "IDS_PER_DOCUMENT", 2)
    run, prints = bc.Run.create(db, bc.Lock(db), books=["B"]), {ObjectId(): bytes([i]) * 16 for i in range(5)}

    run.record("links", prints)

    assert db[bc.RUN_IDS].count_documents({}) == 3
    assert bc.Run(db, run.id).inserted() == {"links": prints}


def test_a_new_run_is_refused_while_another_is_unfinished(db):
    lock = bc.Lock(db)
    run = bc.Run.create(db, lock, books=["B"])
    with pytest.raises(bc.BookCopyError, match="unfinished"):
        bc.Run.create(db, lock, books=["C"])

    db[bc.RUNS].delete_one({"_id": run.id})  # ids are per second; this test is faster
    db[bc.RUNS].insert_many([{"_id": "earlier", "status": "undone"}, {"_id": "later", "status": "done"}])
    bc.Run.create(db, lock, books=["C"])


def test_only_one_job_holds_the_lock(db):
    first = bc.Lock(db)
    with pytest.raises(bc.BookCopyError, match="still working"):
        bc.Lock(db)

    db[bc.LOCKS].update_one({}, {"$set": {"beat": bc.now() - datetime.timedelta(minutes=11)}})
    second = bc.Lock(db)  # the first job died without a word
    with pytest.raises(bc.BookCopyError, match="took over"):
        first.beat()  # or it was only slow: it must stop
    first.release()  # which doesn't free the second's
    with pytest.raises(bc.BookCopyError, match="still working"):
        bc.Lock(db)

    second.release()
    bc.Lock(db)


def test_a_job_that_lost_the_lock_deletes_nothing_more(copied):
    dst, inserted = copied
    lock = bc.Lock(dst)
    dst[bc.LOCKS].update_one({}, {"$set": {"holder": "another"}})

    with pytest.raises(bc.BookCopyError, match="took over"):
        bc.undo(dst, inserted, beat=lock.beat)
    assert dst.links.count_documents({}) == 1


# --- the refresh, over a fake cluster ---


class _FakeCluster:
    """A deleted pod is replaced at once by a new Ready one."""

    def __init__(self, pools, created):
        self.pools = {pool: [br.Pod(f"{pool}-{i}", True, created, "ip") for i in range(n)] for pool, n in pools.items()}
        self.deleted = []

    def pods(self, pool):
        return sorted(self.pools.get(pool, []), key=lambda p: p.name)

    def delete(self, name):
        self.deleted.append(name)
        for pods in self.pools.values():
            for i, pod in enumerate(pods):
                if pod.name == name:
                    pods[i] = br.Pod(f"{name}-new", True, bc.now() + datetime.timedelta(seconds=1), "ip")


class _FakeCaches:
    def __init__(self, toc_results=()):
        self.steps, self.toc_results = [], iter(toc_results)

    def drop_startup_keys(self):
        self.steps.append("drop")

    def wrong_in_toc(self, titles, expect_present):
        self.steps.append("toc")
        return next(self.toc_results, [])

    def restamp(self):
        self.steps.append("restamp")

    def ban(self, titles):
        self.steps.append("ban")
        return []

    def update_book_search(self, titles, present):
        self.steps.append(("search", present))


@pytest.fixture
def pods_answer(monkeypatch):
    """What each pod check reports as wrong (nothing, unless a test adds to it); and no real sleeping."""
    wrong = []
    monkeypatch.setattr(br, "wrong_in_pod", lambda *args: list(wrong))
    monkeypatch.setattr(br.Refresh, "_sleep", lambda self, seconds: None)
    return wrong


def _refresh(db, pools=None, pod_age_hours=2, toc_results=()):
    """A refresh that began an hour ago, so pods older than that are still to restart."""
    run = bc.Run.create(db, bc.Lock(db), books=["B"])
    run.set(refresh_started=bc.now() - datetime.timedelta(hours=1))
    cluster = _FakeCluster(
        pools or {"web": 2, "name": 1, "tasks": 2}, bc.now() - datetime.timedelta(hours=pod_age_hours)
    )
    caches = _FakeCaches(toc_results)
    return run, cluster, caches, br.Refresh(run, cluster, caches, "host", lambda message: None)


def test_refresh_restarts_web_pods_then_the_others(db, pods_answer):
    run, cluster, caches, refresh = _refresh(db)

    refresh.go(expect_present=True, done_status="done")

    assert cluster.deleted == ["web-0", "web-1", "name-0", "tasks-0", "tasks-1"]
    assert caches.steps == ["drop", "toc", "restamp", "ban", ("search", True)]
    assert run.doc()["status"] == "done"
    assert run.doc()["refresh_started"] is None


def test_resume_with_every_pod_restarted_doesnt_drop_the_toc_it_then_checks(db, pods_answer):
    _, cluster, caches, refresh = _refresh(db, pod_age_hours=0)

    refresh.go(expect_present=True, done_status="done")

    assert cluster.deleted == []
    assert "drop" not in caches.steps


def test_refresh_rebuilds_a_stale_toc_by_restarting_one_more_pod(db, pods_answer):
    run, cluster, caches, refresh = _refresh(db, pod_age_hours=0, toc_results=[["B"], []])

    refresh.go(expect_present=True, done_status="done")

    assert cluster.deleted == ["web-0"]
    assert caches.steps[:3] == ["toc", "drop", "toc"]
    assert run.doc()["status"] == "done"


def test_refresh_stops_if_the_toc_is_still_wrong(db, pods_answer):
    run, _, caches, refresh = _refresh(db, toc_results=[["B"], ["B"]])

    with pytest.raises(bc.BookCopyError, match="missing from the rebuilt TOC"):
        refresh.go(expect_present=True, done_status="done")
    assert "restamp" not in caches.steps
    assert run.doc()["status"] != "done"


def test_a_pod_that_doesnt_serve_the_books_stops_the_restarts(db, pods_answer):
    pods_answer.append("B: not served")
    _, cluster, _, refresh = _refresh(db)

    with pytest.raises(bc.BookCopyError, match="No more pods restarted"):
        refresh.go(expect_present=True, done_status="done")
    assert cluster.deleted == ["web-0"]


def test_a_pod_still_starting_doesnt_stop_the_refresh(db, monkeypatch, pods_answer):
    run, cluster, _, refresh = _refresh(db, pod_age_hours=0)
    cluster.pools["web"].append(br.Pod("web-new", False, bc.now(), None))
    asked = []
    monkeypatch.setattr(br, "wrong_in_pod", lambda ip, *args: asked.append(ip) or [])

    refresh.go(expect_present=True, done_status="done")

    assert asked == ["ip", "ip"]
    assert run.doc()["status"] == "done"


def test_after_an_undo_a_book_made_again_by_someone_else_is_left_alone(db, pods_answer):
    db.index.insert_one({"title": "B"})
    _, _, _, refresh = _refresh(db)

    refresh.go(expect_present=False, done_status="undone")

    assert refresh.titles == []


# --- the import command, end to end but for the cluster and the caches ---


@pytest.fixture
def importer(dbs, tmp_path, monkeypatch, pods_answer):
    """(run import_books with these arguments and return its output, path of an exported file, destination)"""
    import sefaria.system.database as database

    report, src, dst = dbs
    path = str(tmp_path / "books.bson.gz")
    bc.write_bundle(path, "my-cauldron", report["books"], bc.collect(report["books"], src))
    monkeypatch.setattr(database, "db", dst)
    monkeypatch.setattr(
        type(dst.client.admin), "command", lambda self, name: {"isWritablePrimary": True}, raising=False
    )
    monkeypatch.setattr(br, "Cluster", lambda env, ns: _FakeCluster({"web": 1}, datetime.datetime(2026, 1, 1)))
    monkeypatch.setattr(br, "Caches", _FakeCaches)

    def run(*args):
        out = StringIO()
        call_command("import_books", *args, stdout=out)
        return out.getvalue()

    return run, path, dst


def test_import_is_a_dry_run_unless_told_to_execute(importer):
    run, path, dst = importer

    assert "nothing was inserted" in run(path)

    assert not dst.index.find_one({"title": "Kehati on Mishnah Berakhot"})
    assert dst[bc.RUNS].count_documents({}) == 0


def test_latest_takes_the_cauldrons_newest_export_and_names_it_for_the_real_run(importer, monkeypatch):
    from types import SimpleNamespace

    from sefaria.google_storage_manager import GoogleStorageManager

    run, path, _ = importer
    names = ["new-20261201-100000", "new-20261203-090000", "new-shmuel-20261227-163505", "new-kehati"]
    blobs = [SimpleNamespace(name=f"book_copy/{n}.bson.gz") for n in names]
    listing = SimpleNamespace(list_blobs=lambda prefix: [b for b in blobs if b.name.startswith(prefix)])
    monkeypatch.setattr(GoogleStorageManager, "get_bucket", lambda name: listing)
    bundle = bc.read_bundle(path)
    monkeypatch.setattr(bc, "read_bundle", lambda file: bundle)
    monkeypatch.setenv("BOOK_COPY_BUCKET", "bkt")
    monkeypatch.setenv("BOOK_COPY_LAUNCHER", "run.sh prod production")

    output = run("--latest", "new")

    assert "run.sh prod production import_books gs://bkt/book_copy/new-20261203-090000.bson.gz --execute" in output
    with pytest.raises(CommandError, match="no exports from other"):
        run("--latest", "other")


def test_import_then_undo(importer):
    run, path, dst = importer
    before = {c: dst[c].count_documents({}) for c in bc.INSERT_ORDER}

    run(path, "--execute")

    record = dst[bc.RUNS].find_one()
    assert record["status"] == "done"
    assert dst[bc.LOCKS].find_one()["beat"] is None  # released
    assert dst.index.find_one({"title": "Kehati on Mishnah Berakhot"})

    assert "nothing was deleted" in run("--undo", record["_id"])
    assert dst.index.find_one({"title": "Kehati on Mishnah Berakhot"})

    run("--undo", record["_id"], "--execute")
    assert {c: dst[c].count_documents({}) for c in bc.INSERT_ORDER} == before
    assert "undone" in run("--list")


def test_an_undo_that_would_lose_work_deletes_nothing(importer):
    run, path, dst = importer
    run(path, "--execute")
    dst.texts.update_one({"title": "Kehati on Mishnah Berakhot"}, {"$set": {"chapter": ["corrected"]}})
    after_edit = {c: list(dst[c].find()) for c in bc.INSERT_ORDER}
    record = dst[bc.RUNS].find_one()

    for args in ([], ["--execute"]):
        with pytest.raises(CommandError, match="nothing was deleted"):
            run("--undo", record["_id"], *args)

    assert {c: list(dst[c].find()) for c in bc.INSERT_ORDER} == after_edit
    assert dst[bc.RUNS].find_one()["status"] == "done"


def test_an_undo_that_took_itself_back_leaves_the_run_done(importer, monkeypatch):
    run, path, dst = importer
    run(path, "--execute")
    record = dst[bc.RUNS].find_one()

    def edited(*args):
        raise bc.EditedMeanwhile("edited")

    with monkeypatch.context() as m:
        m.setattr(bc, "undo", edited)
        with pytest.raises(CommandError, match="edited"):
            run("--undo", record["_id"], "--execute")
    assert dst[bc.RUNS].find_one() == record

    run("--undo", record["_id"], "--execute")
    assert dst[bc.RUNS].find_one()["status"] == "undone"


@pytest.mark.parametrize("action", ["--undo", "--resume", "copy"])
def test_nothing_runs_beside_another_job_or_an_unfinished_run(importer, action):
    run, path, dst = importer
    dst[bc.RUNS].insert_one({"_id": "old", "status": "done", "source": "x", "books": ["Old"]})
    args = [path, "--execute"] if action == "copy" else [action, "old"] + ["--execute"] * (action == "--undo")

    with bc.Lock(dst), pytest.raises(CommandError, match="still working"):
        run(*args)
    dst[bc.RUNS].insert_one({"_id": "new", "status": "refreshing copy", "source": "x", "books": ["New"]})
    with pytest.raises(CommandError, match="run new is unfinished"):
        run(*args)

    assert dst[bc.RUNS].find_one({"_id": "old"})["status"] == "done"


@pytest.mark.parametrize("execute", [[], ["--execute"]])
def test_importing_again_after_a_copy_stopped_part_way_names_that_run(importer, execute):
    run, path, dst = importer
    run(path, "--execute")
    dst[bc.RUNS].update_one({}, {"$set": {"status": "copying"}})

    with pytest.raises(CommandError, match="is unfinished .*--undo it first"):  # not "nothing to copy"
        run(path, *execute)


def test_a_run_that_stopped_during_the_restarts_can_be_resumed(importer, pods_answer):
    run, path, dst = importer
    pods_answer.append("not served")
    with pytest.raises(CommandError, match="No more pods restarted"):
        run(path, "--execute")
    record = dst[bc.RUNS].find_one()
    assert record["status"] == "refreshing copy"

    pods_answer.clear()
    run("--resume", record["_id"])

    assert dst[bc.RUNS].find_one()["status"] == "done"
