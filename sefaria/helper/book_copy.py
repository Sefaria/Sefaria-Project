"""
Copy new books from a cauldron to prod: decide with the ORM on the cauldron, move raw documents
from the laptop, refresh prod's web pods one at a time.

Why: saving books through the API saves one Index at a time, and every save makes every prod
process rebuild its index maps and TOC at once; dozens in a row took prod's web pods down
(2026-12-02). Here nothing on prod is bumped: the documents are inserted raw, then each web pod is
restarted in turn, so at most one is rebuilding.

The pieces and where they run (pod scripts live in book_copy_pod_scripts/, read by pod_script()):
  source.py       cauldron scratch pod, ORM: validates the books, lists what they need
  this module     laptop, pymongo: checks the destination, fetches raw documents, inserts, undoes
  mongo_info.py   a cauldron web pod: which Mongo it uses
  prepare.py      destination web pod, no library: drops the shared-cache keys new processes read
  pod_check.py    each destination web pod: does its own gunicorn serve the books?
  finish.py       destination web pod, no library: checks the rebuilt TOC, re-stamps data.js, bans Varnish
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from bson import ObjectId
from pymongo.errors import BulkWriteError

POD_SCRIPTS_DIR = Path(__file__).with_name("book_copy_pod_scripts")


def pod_script(name):
    """The source of a script run inside a pod (book_copy_pod_scripts/<name>.py)."""
    return (POD_SCRIPTS_DIR / f"{name}.py").read_text()


# What may follow a book title in a ref: nothing (whole book), a titled node ("Title, Introduction"),
# or a section number ("Title 1:2").
REF_TAIL = r"(?:$|, | \d)"

INSERT_ORDER = ("term", "category", "index", "vstate", "texts", "links", "index_queue")

# Shared-cache keys a starting process reads instead of building (Library._shared_cache_objects plus
# the book-title lists). Dropped before the restarts so the first new pod rebuilds them from Mongo.
SHARED_CACHE_KEYS = (
    "toc",
    "toc_with_authors",
    "toc_json",
    "topic_toc",
    "topic_toc_json",
    "topic_toc_category_mapping",
    "term_mapping",
    "term_mapping_json",
    "virtualBooks",
    "books_en",
    "books_en_json",
    "books_he",
    "books_he_json",
)


def title_regex(titles):
    """A regex matching refs in any of `titles`, longest first so a title that is a prefix of another can't win."""
    alternatives = "|".join(re.escape(t) for t in sorted(titles, key=len, reverse=True))
    return f"^(?:{alternatives}){REF_TAIL}"


def links_query(title):
    """Links with a ref in `title`. The plain `^title` prefix is what lets Mongo use the refs index
    (any `|` in a regex makes it scan every link -- millions); the second regex then keeps only refs
    that really are this book's, not a longer title starting with it."""
    return {"$and": [{"refs": {"$regex": "^" + re.escape(title)}}, {"refs": {"$regex": title_regex([title])}}]}


def ref_book(ref, titles):
    """The title in `titles` a normalized ref belongs to (the longest that matches), or None."""
    cut_points = [len(ref)] + [m.start() for m in re.finditer(r", | \d", ref)]
    matches = [ref[:i] for i in cut_points if ref[:i] in titles]
    return max(matches, key=len) if matches else None


@dataclass
class Plan:
    dest: str = "prod"  # where the books go, for messages
    books: list = field(default_factory=list)
    dropped: dict = field(default_factory=dict)  # title -> reason
    docs: dict = field(default_factory=lambda: {c: [] for c in INSERT_ORDER})
    existing_terms: list = field(default_factory=list)
    existing_categories: list = field(default_factory=list)
    skipped_links: list = field(default_factory=list)  # (refs, reason)
    errors: list = field(default_factory=list)  # block the whole copy

    def summary(self):
        lines = [f"Books to copy ({len(self.books)}): " + ", ".join(self.books)]
        lines += [f"  DROPPED {t}: {reason}" for t, reason in self.dropped.items()]
        lines += [f"  {c}: {len(self.docs[c])} to insert" for c in INSERT_ORDER]
        if self.existing_terms:
            lines.append(f"  terms already on {self.dest} (skipped): {', '.join(sorted(self.existing_terms))}")
        if self.existing_categories:
            lines.append(
                f"  categories already on {self.dest} (skipped): "
                + ", ".join("/".join(p) for p in self.existing_categories)
            )
        if self.skipped_links:
            lines.append(f"  links skipped: {len(self.skipped_links)} (first: {self.skipped_links[0]})")
        lines += [f"  ERROR {e}" for e in self.errors]
        return "\n".join(lines)


def build_plan(source_report, src, dst, dest="prod"):
    """
    :param source_report: source.py's result -- what the cauldron's ORM validated and found needed
    :param src: the cauldron's Mongo database (raw reads of the documents to move)
    :param dst: the destination's Mongo database (prod, or a cauldron when rehearsing)
    """
    plan = Plan(dest=dest)
    plan.errors += source_report.get("errors", [])
    books = {}
    for title, info in source_report["books"].items():
        if info.get("errors"):
            plan.dropped[title] = "invalid on the cauldron: " + "; ".join(info["errors"])
        else:
            books[title] = info

    def drop(title, reason):
        plan.dropped[title] = reason
        books.pop(title, None)

    # Anything of the book already on prod, or a title it would collide with.
    for title, info in list(books.items()):
        names = info["titles"]
        clash = dst.index.find_one(
            {"$or": [{"title": {"$in": names}}, {"schema.titles.text": {"$in": names}}]}, {"title": 1}
        )
        if clash:
            drop(title, f'index or one of its titles already on {dest} (in "{clash["title"]}")')
        elif dst.texts.find_one({"title": title}, {"_id": 1}):
            drop(title, f"texts already on {dest}")
        elif dst.vstate.find_one({"title": title}, {"_id": 1}):
            drop(title, f"vstate already on {dest}")
        elif dst.links.find_one(links_query(title), {"_id": 1}):
            drop(title, f"links already on {dest}")

    # Authors: the destination must have each AuthorTopic slug (prod's Index validation requires it).
    slugs = sorted({a for info in books.values() for a in info.get("authors", [])})
    known_authors = {t["slug"] for t in dst.topics.find({"slug": {"$in": slugs}, "subclass": "author"}, {"slug": 1})}
    for title, info in list(books.items()):
        missing = [a for a in info.get("authors", []) if a not in known_authors]
        if missing:
            drop(title, f"author topic not on {dest}: {', '.join(missing)}")

    # Base texts must be on prod or copied with it. Last of the drop rules: dropping one book, for any
    # reason, can strand another.
    prod_titles = set(dst.index.distinct("title"))
    changed = True
    while changed:
        changed = False
        for title, info in list(books.items()):
            missing = [b for b in info.get("base_text_titles", []) if b not in prod_titles and b not in books]
            if missing:
                drop(title, f"base text on neither {dest} nor in this copy: {', '.join(missing)}")
                changed = True

    # Categories and terms the remaining books need; whatever prod already has is skipped.
    paths, term_names = [], set()
    for info in books.values():
        term_names |= set(info["terms"])
        for p in info["category_paths"]:
            if p not in paths:
                paths.append(p)
    existing = set()
    if paths:  # exact whole-path matches ($in over arrays isn't portable across Mongo implementations)
        existing = {tuple(c["path"]) for c in dst.category.find({"$or": [{"path": p} for p in paths]}, {"path": 1})}
    plan.existing_categories = [list(p) for p in sorted(existing)]
    plan.docs["category"] = [src.category.find_one({"path": p}) for p in paths if tuple(p) not in existing]

    plan.existing_terms = [t["name"] for t in dst.term.find({"name": {"$in": sorted(term_names)}}, {"name": 1})]
    for name in sorted(term_names - set(plan.existing_terms)):
        term = src.term.find_one({"name": name})
        texts = [t["text"] for t in term.get("titles", [])]
        clash = dst.term.find_one({"titles.text": {"$in": texts}}, {"name": 1})
        if clash:
            plan.errors.append(f'term {name}: a title is already used by the {dest} term "{clash["name"]}"')
        else:
            plan.docs["term"].append(term)

    plan.books = sorted(books)
    plan.docs["index"] = list(src.index.find({"title": {"$in": plan.books}}))
    plan.docs["vstate"] = list(src.vstate.find({"title": {"$in": plan.books}}))
    plan.docs["texts"] = list(src.texts.find({"title": {"$in": plan.books}}))

    # Links (ids from the cauldron's ORM): every ref must be on prod or in this copy.
    for t in plan.books:
        plan.skipped_links += [(refs, f"invalid on the cauldron: {err}") for refs, err in books[t].get("bad_links", [])]
    # A ref may cite a book by any of its titles (e.g. an alternate English title), so map every
    # title -- of prod's books and of this copy's, kept or dropped -- to its book's primary title.
    owner = {}
    for doc in dst.index.find({}, {"title": 1, "schema.titles.text": 1}):
        for t in [doc["title"]] + [x["text"] for x in doc.get("schema", {}).get("titles", [])]:
            owner[t] = doc["title"]
    for title, info in source_report["books"].items():
        for t in [title] + info.get("titles", []):
            owner[t] = title
    # A dropped book that is already on the destination still has its refs there: keep links to it.
    dropped = {t for t in plan.dropped if t not in prod_titles}
    ids = list({ObjectId(i) for t in plan.books for i in books[t]["link_ids"]})
    for link in src.links.find({"_id": {"$in": ids}}):
        owners = [owner.get(ref_book(r, owner)) for r in link.get("refs", [])]
        if None in owners:
            plan.skipped_links.append((link.get("refs"), f"a ref is on neither {dest} nor in this copy"))
        elif dropped & set(owners):
            plan.skipped_links.append((link.get("refs"), "a ref is in a dropped book"))
        else:
            plan.docs["links"].append(link)

    # Search: every segment of every version, for the index-from-queue cron (whose pods start fresh).
    for t in plan.books:
        for lang, version in books[t]["versions"]:
            plan.docs["index_queue"] += [
                {"_id": ObjectId(), "ref": r, "lang": lang, "version": version, "type": "ref"}
                for r in books[t]["segments"]
            ]
    return plan


def execute(plan, dst, record):
    """Insert in dependency order. `record(collection, ids)` runs after each collection, so even a
    failure part way leaves an exact list of what was inserted."""
    if plan.errors:
        raise RuntimeError("the plan has errors; nothing was inserted")
    for coll in INSERT_ORDER:
        docs = plan.docs[coll]
        if not docs:
            continue
        ids = [d["_id"] for d in docs]
        try:
            dst[coll].insert_many(docs, ordered=True)
        except BulkWriteError as e:
            record(coll, ids[: (e.details or {}).get("nInserted", 0)])  # ordered: the first n went in
            raise
        except Exception:
            # e.g. a dropped tunnel or a failover part way through pymongo's batches: what went in is
            # unknown, so record them all -- undo deletes by _id, a no-op for any never inserted.
            record(coll, ids)
            raise
        record(coll, ids)


def _shared_titles(node, found):
    """Every term name a raw schema or alt structure uses, at any depth."""
    if isinstance(node, dict):
        if isinstance(node.get("sharedTitle"), str):
            found.add(node["sharedTitle"])
        for value in node.values():
            _shared_titles(value, found)
    elif isinstance(node, list):
        for value in node:
            _shared_titles(value, found)
    return found


@dataclass
class UndoPlan:
    blockers: list = field(default_factory=list)  # deleting would break books outside the run
    warnings: list = field(default_factory=list)  # added to the run's books since; undo would orphan it
    keep: dict = field(default_factory=dict)  # collection -> ids to leave, as others use them now
    kept_names: list = field(default_factory=list)


def plan_undo(dst, inserted):
    """What outside this run came to depend on what it inserted (a later run, or an editor's work)."""
    plan = UndoPlan()
    ours = {coll: set(ids) for coll, ids in inserted.items()}
    titles = {d["title"] for d in dst.index.find({"_id": {"$in": list(ours.get("index", ()))}}, {"title": 1})}
    categories = list(dst.category.find({"_id": {"$in": list(ours.get("category", ()))}}))
    terms = list(dst.term.find({"_id": {"$in": list(ours.get("term", ()))}}, {"name": 1}))

    used_terms, used_paths = set(), set()

    def use_path(path):
        used_paths.update(tuple(path[:i]) for i in range(1, len(path) + 1))

    fields = {"title": 1, "categories": 1, "base_text_titles": 1, "collective_title": 1}
    if terms:
        fields.update({"schema": 1, "alt_structs": 1})
    for index in dst.index.find({}, fields):
        if index["_id"] in ours.get("index", ()):
            continue
        bases = sorted(titles & set(index.get("base_text_titles") or []))
        if bases:
            plan.blockers.append(f"{index['title']} is a commentary on {', '.join(bases)}")
        use_path(index.get("categories") or [])
        used_terms.add(index.get("collective_title"))
        _shared_titles([index.get("schema"), index.get("alt_structs")], used_terms)
    for category in dst.category.find({}, {"path": 1, "sharedTitle": 1}):
        if category["_id"] not in ours.get("category", ()):
            use_path(category["path"])
            used_terms.add(category.get("sharedTitle"))

    kept_categories = [c for c in categories if tuple(c["path"]) in used_paths]
    used_terms |= {c.get("sharedTitle") for c in kept_categories}
    kept_terms = [t for t in terms if t["name"] in used_terms]
    plan.keep = {"category": [c["_id"] for c in kept_categories], "term": [t["_id"] for t in kept_terms]}
    plan.kept_names = ["category " + "/".join(c["path"]) for c in kept_categories]
    plan.kept_names += ["term " + t["name"] for t in kept_terms]

    for title in sorted(titles):
        versions = sum(v["_id"] not in ours.get("texts", ()) for v in dst.texts.find({"title": title}, {"_id": 1}))
        links = sum(x["_id"] not in ours.get("links", ()) for x in dst.links.find(links_query(title), {"_id": 1}))
        if versions or links:
            plan.warnings.append(f"{title}: {versions} versions and {links} links added since would be left orphaned")
    return plan


def undo(dst, inserted, keep=None):
    """Delete what `execute` recorded, in reverse order, except the ids in `keep` ({collection: ids}).
    Returns {collection: deleted}."""
    counts = {}
    for coll in reversed(INSERT_ORDER):
        kept = set((keep or {}).get(coll, ()))
        ids = [i for i in inserted.get(coll, []) if i not in kept]
        if ids:
            counts[coll] = dst[coll].delete_many({"_id": {"$in": ids}}).deleted_count
    return counts


def parse_source_output(text):
    """source.py's output lines -> the report build_plan takes."""
    report = {"books": {}, "errors": []}
    done = False
    for line in text.splitlines():
        if line.startswith("BOOK "):
            book = json.loads(line[5:])
            report["books"][book["title"]] = book["info"]
        elif line.startswith("SOURCE_DONE "):
            report.update(json.loads(line[12:]))
            done = True
    if not done:
        raise ValueError("the validation didn't finish (no SOURCE_DONE line)")
    return report
