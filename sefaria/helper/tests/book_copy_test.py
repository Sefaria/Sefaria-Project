import re

import mongomock
import pytest
from bson import ObjectId
from pymongo.errors import AutoReconnect, BulkWriteError

from sefaria.helper import book_copy as bc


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
    """One book as book_copy_pod_scripts/source.py reports it."""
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
        db.term.insert_one({"name": "Introduction", "titles": [{"text": "Introduction"}]})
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

    plan = bc.build_plan(report, src, dst)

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
    plan = bc.build_plan(report, src, dst)
    inserted = {}

    bc.execute(plan, dst, lambda coll, ids: inserted.__setitem__(coll, ids))

    assert dst.index.find_one({"title": "Kehati on Mishnah Berakhot"})
    assert dst.category.find_one({"path": KEHATI})
    assert bc.build_plan(report, src, dst).books == []  # now it's on prod, so a second run drops it

    bc.undo(dst, inserted)
    assert {c: dst[c].count_documents({}) for c in bc.INSERT_ORDER} == before


def test_a_title_collision_drops_the_book(dbs):
    report, src, dst = dbs
    dst.index.insert_one(_index("Other Name", ["Mishnah"], he="Kehati on Mishnah Berakhot"))

    plan = bc.build_plan(report, src, dst)

    assert "Kehati on Mishnah Berakhot" not in plan.books
    assert "already on prod" in plan.dropped["Kehati on Mishnah Berakhot"]  # dest defaults to prod


def test_a_new_term_reusing_an_existing_title_blocks_the_copy(dbs):
    report, src, dst = dbs
    dst.term.insert_one({"name": "Kehati-ish", "titles": [{"text": "Kehati"}]})

    plan = bc.build_plan(report, src, dst)

    assert any("Kehati-ish" in e for e in plan.errors)
    with pytest.raises(RuntimeError):
        bc.execute(plan, dst, lambda *a: None)


def test_a_link_citing_a_prod_book_by_an_alternate_title_is_kept(dbs):
    report, src, dst = dbs
    dst.index.update_one(
        {"title": "Mishnah Berakhot"}, {"$push": {"schema.titles": {"lang": "en", "text": "M. Berakhot"}}}
    )
    src.links.update_one(
        {"_id": ORPHAN_LINK}, {"$set": {"refs": ["Kehati on Mishnah Berakhot 1:1:2", "M. Berakhot 1:2"]}}
    )

    plan = bc.build_plan(report, src, dst)

    assert sorted(link["_id"] for link in plan.docs["links"]) == sorted([GOOD_LINK, ORPHAN_LINK])
    assert plan.skipped_links == []


def test_messages_name_the_destination(dbs):
    report, src, dst = dbs
    dst.index.insert_one(_index("Other Name", ["Mishnah"], he="Kehati on Mishnah Berakhot"))

    plan = bc.build_plan(report, src, dst, dest="currently-learning")

    assert "already on currently-learning" in plan.dropped["Kehati on Mishnah Berakhot"]
    assert "prod" not in plan.summary()


def test_a_book_whose_author_topic_is_missing_on_the_destination_is_dropped(dbs):
    report, src, dst = dbs
    dst.topics.insert_one({"slug": "pinchas-kehati", "subclass": "author"})
    dst.topics.insert_one({"slug": "not-an-author", "subclass": "person"})
    report["books"]["Kehati on Mishnah Berakhot"]["authors"] = ["pinchas-kehati", "not-an-author"]

    plan = bc.build_plan(report, src, dst)

    assert "author topic not on prod: not-an-author" in plan.dropped["Kehati on Mishnah Berakhot"]

    report["books"]["Kehati on Mishnah Berakhot"]["authors"] = ["pinchas-kehati"]
    assert bc.build_plan(report, src, dst).books == ["Kehati on Mishnah Berakhot"]


def test_links_to_a_selected_book_already_on_the_destination_are_kept(dbs):
    # The selection includes a book prod already has (e.g. a rerun of a category): it is dropped, but
    # its refs are on prod, so links between it and a new book still go.
    report, src, dst = dbs
    report["books"]["Mishnah Berakhot"] = _book("Mishnah Berakhot", "Mishnah Berakhot")

    plan = bc.build_plan(report, src, dst)

    assert "already on prod" in plan.dropped["Mishnah Berakhot"]
    assert GOOD_LINK in [link["_id"] for link in plan.docs["links"]]


class _FailingCollection:
    def __init__(self, error):
        self.error = error

    def insert_many(self, docs, ordered=True):
        raise self.error


@pytest.mark.parametrize(
    "error, recorded",
    [
        (BulkWriteError({"nInserted": 1, "writeErrors": []}), 1),  # ordered: exactly the first n went in
        (AutoReconnect("tunnel dropped"), 2),  # unknown how many went in: record them all
    ],
)
def test_a_failed_insert_still_records_what_may_have_gone_in(dbs, error, recorded):
    report, src, dst = dbs
    plan = bc.build_plan(report, src, dst)
    plan.docs = {c: [] for c in bc.INSERT_ORDER}
    plan.docs["texts"] = [{"_id": ObjectId()}, {"_id": ObjectId()}]
    inserted = {}

    with pytest.raises(type(error)):
        bc.execute(plan, {"texts": _FailingCollection(error)}, lambda coll, ids: inserted.__setitem__(coll, ids))

    assert len(inserted["texts"]) == recorded


def _finish_helpers():
    """toc_titles and ban_pattern from the finish pod script, without running the script."""
    import ast

    tree = ast.parse(bc.pod_script("finish"))
    namespace = {"re": re}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            exec(compile(ast.Module(body=[node], type_ignores=[]), "finish.py", "exec"), namespace)
    return namespace["toc_titles"], namespace["ban_pattern"]


def test_finish_compares_whole_titles_in_the_toc():
    toc_titles, _ = _finish_helpers()
    toc = [
        {"category": "Mishnah", "contents": [{"title": "Kehati on Mishnah Berakhot 2"}, {"title": "פירוש"}]},
        {"category": "Kehati on Mishnah Berakhot notes", "contents": []},
    ]

    titles = toc_titles(toc)

    assert "Kehati on Mishnah Berakhot" not in titles  # only inside longer strings
    assert "פירוש" in titles  # non-ASCII matches as itself


def test_finish_escapes_ban_patterns_like_the_varnish_wrapper():
    _, ban_pattern = _finish_helpers()

    # Same steps as url_regex/invalidate_title: ":" -> ".", re.escape, spaces -> "_", backslashes doubled.
    assert ban_pattern("A (B): C") == r"A\\_\\(B\\)\\.\\_C"


def test_a_base_text_dropped_for_its_author_drops_its_commentary_too(dbs):
    report, src, dst = dbs
    report["books"]["Mishnah Peah"] = _book("Mishnah Peah", "Mishnah Berakhot", authors=["nobody"])

    plan = bc.build_plan(report, src, dst)

    assert "author topic" in plan.dropped["Mishnah Peah"]
    assert "base text" in plan.dropped["Kehati on Mishnah Peah"]


@pytest.fixture
def copied(dbs):
    """(dst, ids inserted) after copying Kehati on Mishnah Berakhot with its new term and category."""
    report, src, dst = dbs
    inserted = {}
    bc.execute(bc.build_plan(report, src, dst), dst, lambda coll, ids: inserted.__setitem__(coll, ids))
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


def test_undo_is_blocked_by_a_later_commentary_and_warns_of_later_additions(copied):
    dst, inserted = copied
    title = "Kehati on Mishnah Berakhot"
    dst.index.insert_one({**_index("Notes on Kehati", ["Mishnah"]), "base_text_titles": [title]})
    dst.texts.insert_one({"title": title, "versionTitle": "added later", "language": "en"})
    dst.links.insert_one({"refs": [f"{title} 1:1:2", "Mishnah Berakhot 1:2"]})

    plan = bc.plan_undo(dst, inserted)

    assert plan.blockers == [f"Notes on Kehati is a commentary on {title}"]
    assert "1 versions and 1 links" in plan.warnings[0]


# --- the script's refresh, with a fake cluster ---


@pytest.fixture
def script(monkeypatch):
    import importlib.util

    path = bc.POD_SCRIPTS_DIR.parents[2] / "scripts" / "copy_books_to_prod.py"
    spec = importlib.util.spec_from_file_location("copy_books_to_prod", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.time, "sleep", lambda seconds: None)
    return module


class _FakeCluster:
    """Web pods only; a deleted pod is replaced at once by a new Ready one."""

    def __init__(self, created):
        self.web = {"p-web-0": created}

    def pods(self, prefix, created=False):
        return {name: (True, when) if created else True for name, when in self.web.items()}

    def ready_pod(self, prefix):
        return sorted(self.web)[0]

    def delete_pod(self, name):
        import datetime

        del self.web[name]
        self.web[f"{name}-new"] = datetime.datetime.now(datetime.UTC)


def _refresh(script, monkeypatch, tmp_path, pod_age_hours, finish_results):
    """Run a resumed refresh whose restarts began an hour ago; returns (steps, run)."""
    import datetime

    now = datetime.datetime.now(datetime.UTC)
    cluster, steps = _FakeCluster(now - datetime.timedelta(hours=pod_age_hours)), []
    results = iter(finish_results)

    def run_script(cluster_, pod, name, args, marker):
        steps.append(name)
        return {"prepare": dict, "pod_check": lambda: {"wrong": []}, "finish": lambda: next(results)}[name]()

    monkeypatch.setattr(script, "Cluster", lambda context: cluster)
    monkeypatch.setattr(script, "run_script", run_script)
    run = {"books": ["B"], "refresh_started": (now - datetime.timedelta(hours=1)).isoformat()}
    target = {"context": "c", "web_pods": "p-web-", "host": "h"}
    script.refresh(target, str(tmp_path), run, expect_present=True, done_status="done")
    return steps, run


def test_resume_with_every_pod_restarted_doesnt_drop_the_toc_it_then_checks(script, monkeypatch, tmp_path):
    steps, run = _refresh(script, monkeypatch, tmp_path, 0, [{"toc_wrong": []}])

    assert "prepare" not in steps
    assert run["status"] == "done"


def test_refresh_rebuilds_a_stale_toc_by_restarting_one_more_pod(script, monkeypatch, tmp_path):
    steps, run = _refresh(script, monkeypatch, tmp_path, 0, [{"toc_wrong": ["B"]}, {"toc_wrong": []}])

    assert steps == ["pod_check", "finish", "prepare", "pod_check", "finish"]
    assert run["status"] == "done"


def test_refresh_stops_if_the_toc_is_still_wrong(script, monkeypatch, tmp_path):
    with pytest.raises(SystemExit, match="missing from the rebuilt TOC"):
        _refresh(script, monkeypatch, tmp_path, 2, [{"toc_wrong": ["B"]}, {"toc_wrong": ["B"]}])


def test_validation_stops_when_its_scratch_pod_is_gone(script):
    class Gone:
        def exec(self, pod, command, timeout=None):
            if "job.rc 2>" in command[-1]:
                raise ConnectionError("container not running")
            return 0, "", ""

        def ended(self, pod):
            return "DeadlineExceeded"

    with pytest.raises(SystemExit, match="DeadlineExceeded"):
        script.run_detached(Gone(), "scratch", "source", {})
