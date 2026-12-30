"""
Publish new books from a cauldron to prod: what to copy, inserting it, undoing it.

Why: saving books through the API saves one Index at a time, and every save makes every prod
process rebuild its index maps and TOC at once; dozens in a row took prod's web pods down
(2026-12-02). Here nothing on prod is bumped: the documents are inserted raw, then the pods are
restarted one at a time, so at most one is rebuilding.

  manage.py export_books   a job in the cauldron: validates the books with the ORM (book_export.py),
                           writes them and what they need to one file (a "bundle")
  manage.py import_books   a job in prod: plans, inserts and undoes (this module), then restarts the
                           pods and refreshes the caches (book_refresh.py)

This module is plain pymongo: it never loads the library.
"""

import datetime
import gzip
import hashlib
import itertools
import re
import tempfile
from dataclasses import dataclass, field

import bson
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

# What may follow a book title in a ref: nothing (whole book), a titled node ("Title, Introduction"),
# or a section number ("Title 1:2").
REF_TAIL = r"(?:$|, | \d)"

INSERT_ORDER = ("term", "category", "index", "vstate", "texts", "links", "index_queue")
# Documents the site writes by itself, and the fields that still show whose they are.
DERIVED = {"vstate": ("title",), "index_queue": ("ref",)}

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


def batched(items, size):
    items = iter(items)
    while batch := list(itertools.islice(items, size)):
        yield batch


def title_regex(titles):
    """A regex matching refs in any of `titles`, longest first so a title that is a prefix of another can't win."""
    alternatives = "|".join(re.escape(t) for t in sorted(titles, key=len, reverse=True))
    return f"^(?:{alternatives}){REF_TAIL}"


def refs_query(field, titles):
    """Documents whose `field`, a list of refs, has one that starts with a title in `titles`: a book's main and
    alternate titles, as either may be cited. The plain `^title` prefixes are what lets Mongo use the field's index
    (any `|` in a regex makes it scan e.g. every link -- millions); the second regex then drops longer titles that
    only start the same."""
    return {
        "$or": [
            {"$and": [{field: {"$regex": "^" + re.escape(t)}}, {field: {"$regex": title_regex([t])}}]}
            for t in sorted(titles)
        ]
    }


def citing(collection, field, titles, others):
    """The documents (_id and `field`) that cite a book by any of its `titles`. `others`: titles of other books,
    since "Shulchan Arukh, Orach Chayim 1" is not a ref in a book called "Shulchan Arukh"."""
    known = {*titles, *others}
    for doc in collection.find(refs_query(field, titles), {field: 1}):
        if any(ref_book(r, known) in titles for r in doc[field]):
            yield doc


def root_titles(index):
    """The main and alternate titles of a raw index document, without those of its sections."""
    return {index["title"]} | {t["text"] for t in (index.get("schema") or {}).get("titles") or []}


def all_titles(schema, term_titles):
    """Every title of a raw schema and of the nodes in it, in both languages."""
    return tree_titles(schema, term_titles, "en") | tree_titles(schema, term_titles, "he")


def tree_titles(node, term_titles, lang, parents=()):
    """The titles in `lang` of a raw schema and the nodes in it, as TitledTreeNode.title_dict combines them.
    `term_titles`: {term name: its titles}, for nodes titled by a shared term."""
    shared = node.get("sharedTitle")
    titles = (term_titles.get(shared) if shared else node.get("titles")) or []
    combined = [t["text"] for t in titles if t["lang"] == lang and t.get("presentation") != "alone"]
    names = set(parents)
    if not (parents and node.get("default")):
        names = {f"{p}, {t}" for p in parents for t in combined} if parents else set(combined)
    names |= {t["text"] for t in titles if t["lang"] == lang and t.get("presentation") == "alone"}
    names |= {t["text"] for t in titles if t.get("presentation") == "both"}
    return names.union(*(tree_titles(child, term_titles, lang, names) for child in node.get("nodes") or []))


def ref_book(ref, titles):
    """The title in `titles` a normalized ref belongs to (the longest that matches), or None."""
    cut_points = [len(ref)] + [m.start() for m in re.finditer(r", | \d", ref)]
    matches = [ref[:i] for i in cut_points if ref[:i] in titles]
    return max(matches, key=len) if matches else None


class BookCopyError(Exception):
    """Stops a run, with a message for whoever runs it."""


class EditedMeanwhile(BookCopyError):
    """Someone edited a document while an undo was deleting; the undo took itself back."""


# --- the bundle: a gzipped stream of BSON entries {"kind", ...}, so documents move exactly as they are ---


EXPORTS = "book_copy"  # the bucket's folder


def collect(books, db):
    """What the bundle carries for `books` ({title: info}, from book_export.check_book): the raw documents."""
    valid = {title: info for title, info in books.items() if not info["errors"]}
    titles = list(valid)
    paths = [list(p) for p in sorted({tuple(p) for info in valid.values() for p in info["category_paths"]})]
    terms = sorted({t for info in valid.values() for t in info["terms"]})
    link_ids = list({ObjectId(i) for info in valid.values() for i in info["link_ids"]})
    return {
        "term": list(db.term.find({"name": {"$in": terms}})),
        "category": list(db.category.find({"$or": [{"path": p} for p in paths]})) if paths else [],
        "index": list(db.index.find({"title": {"$in": titles}})),
        "vstate": list(db.vstate.find({"title": {"$in": titles}})),
        "texts": list(db.texts.find({"title": {"$in": titles}})),
        "links": list(db.links.find({"_id": {"$in": link_ids}})),
    }


def write_bundle(path, source, books, docs):
    """Write the bundle to `path`, a local file or gs://bucket/name."""
    with tempfile.NamedTemporaryFile(suffix=".bson.gz") as tmp:
        with gzip.open(tmp.name, "wb") as f:
            f.write(bson.encode({"kind": "source", "name": source}))
            for title, info in books.items():
                f.write(bson.encode({"kind": "book", "title": title, "info": info}))
            for coll, coll_docs in docs.items():
                for doc in coll_docs:
                    f.write(bson.encode({"kind": "doc", "coll": coll, "doc": doc}))
            f.write(bson.encode({"kind": "end"}))
        if path.startswith("gs://"):
            _blob(path).upload_from_filename(tmp.name)
        else:
            with open(tmp.name, "rb") as written, open(path, "wb") as out:
                out.write(written.read())


def read_bundle(path):
    """-> {"source", "books": {title: info}, "docs": {collection: [documents]}}"""
    with tempfile.NamedTemporaryFile(suffix=".bson.gz") as tmp:
        if path.startswith("gs://"):
            _blob(path).download_to_filename(tmp.name)
            path = tmp.name
        bundle, complete = {"source": None, "books": {}, "docs": {}}, False
        with gzip.open(path, "rb") as f:
            for entry in bson.decode_file_iter(f):
                if entry["kind"] == "source":
                    bundle["source"] = entry["name"]
                elif entry["kind"] == "book":
                    bundle["books"][entry["title"]] = entry["info"]
                elif entry["kind"] == "doc":
                    bundle["docs"].setdefault(entry["coll"], []).append(entry["doc"])
                complete = entry["kind"] == "end"
    if not complete:
        raise BookCopyError(f"{path} is incomplete; export the books again")
    return bundle


def export_name(source):
    """Where in the bucket an export from `source` (a cauldron) goes; latest_export finds it by this name."""
    return f"{EXPORTS}/{source}-{datetime.datetime.now(datetime.UTC):%Y%m%d-%H%M%S}.bson.gz"


def latest_export(bucket, source):
    """gs:// URL of the newest export from `source`. Matches the whole name: "new" is not "new-shmuel"."""
    from sefaria.google_storage_manager import GoogleStorageManager

    pattern = re.compile(rf"{EXPORTS}/{re.escape(source)}-\d{{8}}-\d{{6}}\.bson\.gz")
    blobs = GoogleStorageManager.get_bucket(bucket).list_blobs(prefix=f"{EXPORTS}/{source}-")
    names = [b.name for b in blobs if pattern.fullmatch(b.name)]
    if not names:
        raise BookCopyError(f"no exports from {source} in gs://{bucket}/{EXPORTS}/")
    return f"gs://{bucket}/{max(names)}"


def _blob(url):
    from sefaria.google_storage_manager import GoogleStorageManager

    bucket, _, name = url.removeprefix("gs://").partition("/")
    return GoogleStorageManager.get_bucket(bucket).blob(name)


# --- planning ---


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


def build_plan(bundle, dst, dest="prod"):
    """
    :param bundle: read_bundle's result
    :param dst: the destination's Mongo database
    :param dest: its name, for messages
    """
    plan = Plan(dest=dest)
    source = {coll: bundle["docs"].get(coll, []) for coll in INSERT_ORDER}
    books = {}
    for title, info in bundle["books"].items():
        if info.get("errors"):
            plan.dropped[title] = "invalid on the cauldron: " + "; ".join(info["errors"])
        else:
            books[title] = info

    def drop(title, reason):
        plan.dropped[title] = reason
        books.pop(title, None)

    # Every title on prod -- of a book or of a section in it, as either may be cited -- and its book.
    term_titles = {t["name"]: t.get("titles") for t in source["term"]}
    term_titles.update({t["name"]: t.get("titles") for t in dst.term.find({}, {"name": 1, "titles": 1})})
    owner, prod_titles = {}, set()
    for doc in dst.index.find({}, {"title": 1, "schema": 1}):
        prod_titles.add(doc["title"])
        owner.update(dict.fromkeys(all_titles(doc.get("schema") or {}, term_titles), doc["title"]))
    owner.update({t: t for t in prod_titles})

    # Anything of the book already on prod, or a title it would collide with.
    schemas = {d["title"]: d.get("schema") or {} for d in source["index"]}
    taken = {coll: _taken_ids(dst, coll, source[coll]) for coll in INSERT_ORDER}
    taken_titles = {d["title"] for c in ("index", "vstate", "texts") for d in source[c] if d["_id"] in taken[c]}
    for title, info in list(books.items()):
        if title not in schemas:
            drop(title, "its index is missing from the export")
            continue
        clash = sorted((set(info["titles"]) | all_titles(schemas[title], term_titles)) & owner.keys())
        if clash:
            drop(title, f'already on {dest}: the title "{clash[0]}" (in "{owner[clash[0]]}")')
        elif title in taken_titles:
            drop(title, f"already on {dest} under another title (renamed there?): a document has the same _id")
        elif dst.texts.find_one({"title": title}, {"_id": 1}):
            drop(title, f"texts already on {dest}")
        elif dst.vstate.find_one({"title": title}, {"_id": 1}):
            drop(title, f"vstate already on {dest}")
        elif any(citing(dst.links, "refs", {title, *info["titles"]}, owner)):
            drop(title, f"links already on {dest}")

    # Unreleased content (the `unreleased` flag hides it from the public site): publishing is a decision
    # of its own, so a book that would arrive hidden is dropped, not silently released.
    hidden_books = {d["title"] for d in source["index"] if d.get("unreleased")}
    hidden_versions = {d["title"] for d in source["texts"] if d.get("unreleased")}
    hidden_paths = {tuple(c["path"]) for c in source["category"] if c.get("unreleased")}
    hidden_paths_there = {tuple(c["path"]) for c in dst.category.find({"unreleased": True}, {"path": 1})}
    hidden_books_there = set(dst.index.distinct("title", {"unreleased": True}))
    for title, info in list(books.items()):
        paths = {tuple(p) for p in info["category_paths"]}
        if title in hidden_books:
            drop(title, "marked unreleased on the cauldron")
        elif title in hidden_versions:
            drop(title, "has a version marked unreleased on the cauldron")
        elif paths & hidden_paths:
            drop(title, "in a category marked unreleased on the cauldron")
        elif paths & hidden_paths_there:
            drop(title, f"in a category marked unreleased on {dest}")
        elif hidden_books_there & set(info.get("base_text_titles", [])):
            drop(title, f"its base text is marked unreleased on {dest}")

    # Authors: the destination must have each AuthorTopic slug (prod's Index validation requires it).
    slugs = sorted({a for info in books.values() for a in info.get("authors", [])})
    known_authors = {t["slug"] for t in dst.topics.find({"slug": {"$in": slugs}, "subclass": "author"}, {"slug": 1})}
    for title, info in list(books.items()):
        missing = [a for a in info.get("authors", []) if a not in known_authors]
        if missing:
            drop(title, f"author topic not on {dest}: {', '.join(missing)}")

    # Base texts must be on prod or copied with it. Last of the drop rules: dropping one book, for any
    # reason, can strand another.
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
    category_docs = {tuple(c["path"]): c for c in source["category"]}
    plan.docs["category"] = [category_docs[tuple(p)] for p in paths if tuple(p) not in existing]
    for category in plan.docs["category"]:
        if category["_id"] in taken["category"]:
            plan.errors.append(f"category {'/'.join(category['path'])}: on {dest} under another path (same _id)")

    plan.existing_terms = [t["name"] for t in dst.term.find({"name": {"$in": sorted(term_names)}}, {"name": 1})]
    term_docs = {t["name"]: t for t in source["term"]}
    for name in sorted(term_names - set(plan.existing_terms)):
        term = term_docs.get(name)
        if not term:
            plan.errors.append(f"term {name}: missing on the cauldron")
            continue
        texts = [t["text"] for t in term.get("titles", [])]
        clash = dst.term.find_one({"titles.text": {"$in": texts}}, {"name": 1})
        if clash:
            plan.errors.append(f'term {name}: a title is already used by the {dest} term "{clash["name"]}"')
        elif term["_id"] in taken["term"]:
            plan.errors.append(f"term {name}: on {dest} under another name (same _id)")
        else:
            plan.docs["term"].append(term)

    plan.books = sorted(books)
    plan.docs["index"] = [d for d in source["index"] if d["title"] in books]
    plan.docs["vstate"] = [d for d in source["vstate"] if d["title"] in books]
    plan.docs["texts"] = [d for d in source["texts"] if d["title"] in books]

    # Links (ids from the cauldron's ORM): every ref must be on prod or in this copy.
    for t in plan.books:
        plan.skipped_links += [(refs, f"invalid on the cauldron: {err}") for refs, err in books[t].get("bad_links", [])]
    # A ref may cite a book by any of its titles (e.g. an alternate English title), so map every
    # title -- of prod's books and of this copy's, kept or dropped -- to its book's primary title.
    for title, info in bundle["books"].items():
        for t in [title] + info.get("titles", []):
            owner[t] = title
    # A dropped book that is already on the destination still has its refs there: keep links to it.
    dropped = {t for t in plan.dropped if t not in prod_titles}
    ids = {i for t in plan.books for i in books[t]["link_ids"]}
    for link in source["links"]:
        if str(link["_id"]) not in ids:
            continue
        owners = [owner.get(ref_book(r, owner)) for r in link.get("refs", [])]
        if None in owners:
            plan.skipped_links.append((link.get("refs"), f"a ref is on neither {dest} nor in this copy"))
        elif dropped & set(owners):
            plan.skipped_links.append((link.get("refs"), "a ref is in a dropped book"))
        elif link["_id"] in taken["links"]:
            plan.skipped_links.append((link.get("refs"), f"already on {dest} with other refs (same _id)"))
        elif link.get("unreleased"):
            plan.skipped_links.append((link.get("refs"), "marked unreleased on the cauldron"))
        elif hidden_books_there & set(owners):
            plan.skipped_links.append((link.get("refs"), f"a ref is in a book marked unreleased on {dest}"))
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


def fingerprint(coll, doc):
    """A hash of the document, to tell later whether it is still exactly what a run inserted."""
    if coll in DERIVED:  # rewritten by the site itself, and holds no one's work
        doc = {k: doc.get(k) for k in ("_id", *DERIVED[coll])}
    return hashlib.sha256(bson.encode(doc)).digest()[:16]


def _taken_ids(dst, coll, docs):
    """The _ids of `docs` that the destination already uses. A cauldron starts as a copy of prod, so e.g. a book
    renamed on prod since then has one _id and two titles."""
    ids = [d["_id"] for d in docs]
    return {d["_id"] for batch in batched(ids, 10_000) for d in dst[coll].find({"_id": {"$in": batch}}, {"_id": 1})}


def execute(plan, dst, record, beat=lambda: None):
    """Insert in dependency order. `record(collection, {_id: fingerprint})` runs before each collection goes in, so
    however the insert stops, undo knows every document that may be there (one that never went in is a no-op)."""
    if plan.errors:
        raise BookCopyError("the plan has errors; nothing was inserted")
    for coll in INSERT_ORDER:
        if plan.docs[coll]:
            if _taken_ids(dst, coll, plan.docs[coll]):
                raise BookCopyError(f"{coll}: an _id was taken since the plan was made")
            record(coll, {d["_id"]: fingerprint(coll, d) for d in plan.docs[coll]})
            for batch in batched(plan.docs[coll], 1000):
                beat()
                dst[coll].insert_many(batch, ordered=True)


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
    blockers: list = field(default_factory=list)  # undoing would lose or break work done since; nothing is deleted
    warnings: list = field(default_factory=list)  # what readers and editors made that cites the run's books
    keep: dict = field(default_factory=dict)  # collection -> ids to leave: edited since, or others use them now
    kept_names: list = field(default_factory=list)


def _name(doc):
    return " / ".join(str(doc[k]) for k in ("title", "versionTitle", "refs") if doc.get(k)) or str(doc["_id"])


def _changed(dst, coll, fingerprints):
    """Names of the documents with these _ids that aren't (or are no longer) what the run inserted."""
    fields = dict.fromkeys(DERIVED[coll], 1) if coll in DERIVED else None
    for batch in batched(fingerprints, 1000):
        for doc in dst[coll].find({"_id": {"$in": batch}}, fields):
            if fingerprint(coll, doc) != fingerprints[doc["_id"]]:
                yield _name(doc)


def plan_undo(dst, inserted):
    """What was done on the destination since the run, that deleting its documents would lose or break."""
    plan = UndoPlan()
    ours = {coll: inserted.get(coll, {}) for coll in INSERT_ORDER}
    names = {}  # {title of a book: its main and alternate titles}
    for index in dst.index.find({}, {"title": 1, "schema.titles": 1}):
        names[index["title"]] = root_titles(index)
    titles = {d["title"] for d in dst.index.find({"_id": {"$in": list(ours["index"])}}, {"title": 1})}
    categories = list(dst.category.find({"_id": {"$in": list(ours["category"])}}))
    terms = list(dst.term.find({"_id": {"$in": list(ours["term"])}}))

    for coll in ("index", "vstate", "texts", "links", "index_queue"):
        plan.blockers += [f"edited since: {name} ({coll})" for name in _changed(dst, coll, ours[coll])]

    used_terms, used_paths = set(), set()

    def use_path(path):
        used_paths.update(tuple(path[:i]) for i in range(1, len(path) + 1))

    fields = {"title": 1, "categories": 1, "base_text_titles": 1, "collective_title": 1}
    if terms:
        fields.update({"schema": 1, "alt_structs": 1})
    for index in dst.index.find({}, fields):
        if index["_id"] in ours["index"]:
            continue
        bases = sorted(titles & set(index.get("base_text_titles") or []))
        if bases:
            plan.blockers.append(f"{index['title']} is a commentary on {', '.join(bases)}")
        use_path(index.get("categories") or [])
        used_terms.add(index.get("collective_title"))
        _shared_titles([index.get("schema"), index.get("alt_structs")], used_terms)
    for category in dst.category.find({}):
        if fingerprint("category", category) != ours["category"].get(category["_id"]):  # another's, or edited since
            use_path(category["path"])
            used_terms.add(category.get("sharedTitle"))
    used_terms |= {t["name"] for t in terms if fingerprint("term", t) != ours["term"][t["_id"]]}  # edited since

    kept_categories = [c for c in categories if tuple(c["path"]) in used_paths]
    used_terms |= {c.get("sharedTitle") for c in kept_categories}
    kept_terms = [t for t in terms if t["name"] in used_terms]
    plan.keep = {"category": [c["_id"] for c in kept_categories], "term": [t["_id"] for t in kept_terms]}
    plan.kept_names = ["category " + "/".join(c["path"]) for c in kept_categories]
    plan.kept_names += ["term " + t["name"] for t in kept_terms]

    for title in sorted(titles):
        others = {name for book, book_names in names.items() if book != title for name in book_names}
        versions = sum(v["_id"] not in ours["texts"] for v in dst.texts.find({"title": title}, {"_id": 1}))
        links = sum(x["_id"] not in ours["links"] for x in citing(dst.links, "refs", names[title], others))
        if versions or links:
            plan.blockers.append(f"{title}: {versions} versions and {links} links were added since")
        sheets = sum(1 for _ in citing(dst.sheets, "includedRefs", names[title], others))
        topics = sum(1 for _ in citing(dst.topic_links, "expandedRefs", names[title], others))
        if sheets or topics:
            plan.warnings.append(
                f"{title}: {sheets} sheets and {topics} topic links cite it and will point to a missing book"
            )
    return plan


def undo(dst, inserted, keep=None, beat=lambda: None):
    """Delete what `execute` recorded, in reverse order, except the ids in `keep` ({collection: ids}).
    Every document is compared with what went in right before it is deleted; if one was edited meanwhile, what was
    already deleted is put back and EditedMeanwhile raised. Returns {collection: deleted}."""
    deleted = {}
    for coll in reversed(INSERT_ORDER):
        kept = set((keep or {}).get(coll, ()))
        prints = {i: p for i, p in inserted.get(coll, {}).items() if i not in kept}
        # What people edit goes one document at a time, so nothing can change between the check and the delete
        # but in the instant between two calls.
        for batch in batched(prints, 1000 if coll in ("links", *DERIVED) else 1):
            beat()
            docs = list(dst[coll].find({"_id": {"$in": batch}}))
            edited = [d for d in docs if fingerprint(coll, d) != prints[d["_id"]]]
            if edited:
                for put_back in INSERT_ORDER:
                    for lost in batched(deleted.get(put_back, []), 1000):
                        beat()
                        dst[put_back].insert_many(lost)
                raise EditedMeanwhile(
                    f"{_name(edited[0])} ({coll}) was edited during the undo; everything this undo deleted was put back"
                )
            dst[coll].delete_many({"_id": {"$in": batch}})
            deleted.setdefault(coll, []).extend(docs)
    return {coll: len(docs) for coll, docs in deleted.items()}


# --- the run record, in the destination's Mongo: what undo and resume work from ---

RUNS, RUN_IDS, LOCKS = "book_copy_runs", "book_copy_run_ids", "book_copy_locks"
IDS_PER_DOCUMENT = 100_000  # keeps a record of a big copy far below Mongo's 16 MB document limit
ABANDONED_AFTER = datetime.timedelta(minutes=10)


def now():
    return datetime.datetime.now(datetime.UTC).replace(tzinfo=None)  # as Mongo returns dates: UTC, naive


class Lock:
    """Held by the one job that may change the destination: copy, undo or resume, of any run. Taking it is one
    atomic write. A job that stopped without releasing it loses it after ABANDONED_AFTER; if that job was only
    slow, its next `beat`, which comes before every write, stops it."""

    def __init__(self, db):
        self.locks, self.mine = db[LOCKS], {"_id": "book_copy", "holder": ObjectId()}
        free = {"_id": "book_copy", "$or": [{"beat": None}, {"beat": {"$lt": now() - ABANDONED_AFTER}}]}
        try:
            self.locks.update_one(free, {"$set": {"holder": self.mine["holder"], "beat": now()}}, upsert=True)
        except DuplicateKeyError:  # the lock is there and isn't free
            raise BookCopyError("another import_books job (copy, undo or resume) is still working; nothing was changed")

    def beat(self):
        if not self.locks.update_one(self.mine, {"$set": {"beat": now()}}).matched_count:
            raise BookCopyError("another job took over from this one, which stopped")

    def release(self):
        self.locks.update_one(self.mine, {"$set": {"beat": None}})

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()


class Run:
    """One executed copy. `status`: copying -> refreshing copy -> done; undoing -> refreshing undo -> undone.
    Without a `lock` it can only be read."""

    def __init__(self, db, run_id, lock=None):
        self.db, self.id, self.lock = db, run_id, lock
        if not self.doc():
            raise BookCopyError(f"no run {run_id}; list them with import_books --list")

    @classmethod
    def create(cls, db, lock, **fields):
        cls.refuse_if_unfinished(db)
        run_id = now().strftime("%Y%m%d-%H%M%S")
        lock.beat()
        db[RUNS].insert_one({"_id": run_id, "status": "copying", **fields})
        return cls(db, run_id, lock)

    @staticmethod
    def refuse_if_unfinished(db, but=None):
        """Only one run at a time may be part way; `but` is the run about to be finished or undone."""
        other = db[RUNS].find_one({"_id": {"$ne": but}, "status": {"$nin": ["done", "undone"]}})
        if other:
            raise BookCopyError(f"run {other['_id']} is unfinished ({other['status']}); --resume or --undo it first")

    def doc(self):
        return self.db[RUNS].find_one({"_id": self.id})

    def set(self, **fields):
        self.beat()
        self.db[RUNS].update_one({"_id": self.id}, {"$set": fields})

    def beat(self):
        self.lock.beat()

    def record(self, coll, fingerprints):
        """`fingerprints`: {_id: fingerprint} of the documents about to go into `coll`."""
        self.beat()
        for chunk in batched(fingerprints.items(), IDS_PER_DOCUMENT):
            ids, prints = zip(*chunk)
            self.db[RUN_IDS].insert_one({"run": self.id, "coll": coll, "ids": ids, "fingerprints": prints})

    def inserted(self):
        """{collection: {_id: fingerprint}}"""
        result = {}
        for d in self.db[RUN_IDS].find({"run": self.id}):
            result.setdefault(d["coll"], {}).update(zip(d["ids"], d["fingerprints"], strict=True))
        return result
