"""
Copy new books from a cauldron to prod: decide with the ORM on the cauldron, move raw documents
from the laptop, refresh prod's web pods one at a time.

Why: saving books through the API saves one Index at a time, and every save makes every prod
process rebuild its index maps and TOC at once; dozens in a row took prod's web pods down
(2026-12-02). Here nothing on prod is bumped: the documents are inserted raw, then each web pod is
restarted in turn, so at most one is rebuilding.

Three pieces run in three places:
  SOURCE_SCRIPT   cauldron web pod, ORM: validates the books, lists what they need
  this module     laptop, pymongo: checks prod, fetches raw documents, inserts, undoes
  PREPARE_SCRIPT  prod web pod, no library: drops the shared-cache keys new processes read
  FINISH_SCRIPT   prod web pod, no library: checks the rebuilt TOC, re-stamps data.js, bans Varnish
"""

import json
import re
from dataclasses import dataclass, field

from bson import ObjectId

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
    :param source_report: SOURCE_SCRIPT's result -- what the cauldron's ORM validated and found needed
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

    # Base texts must be on prod or copied with it; dropping one book can strand another.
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
    dropped = set(plan.dropped)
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
        try:
            dst[coll].insert_many(docs, ordered=True)
        except Exception as e:
            record(coll, [d["_id"] for d in docs[: getattr(e, "details", {}).get("nInserted", 0)]])
            raise
        record(coll, [d["_id"] for d in docs])


def undo(dst, inserted):
    """Delete exactly what `execute` recorded, in reverse order. Returns {collection: deleted}."""
    counts = {}
    for coll in reversed(INSERT_ORDER):
        if inserted.get(coll):
            counts[coll] = dst[coll].delete_many({"_id": {"$in": inserted[coll]}}).deleted_count
    return counts


# --- scripts piped into pods: `python - '<json args>'` (see scripts/copy_books_to_prod.py) ---

# Cauldron scratch pod (see scripts/copy_books_to_prod.py): the ORM there sees the cauldron's own Mongo and
# caches, so the checks match the data being copied. Prints one line per book as it goes --
# "BOOK {title, info}" -- then "SOURCE_DONE {...}"; parse_source_output() assembles the report.
# Light on memory: one book at a time, link refs read raw and each distinct ref parsed once, the
# Ref cache cleared after every book.
SOURCE_SCRIPT = r"""
import gc, json, re, resource, sys
import django
django.setup()
from sefaria.model import library, Ref, Category, VersionSet
from sefaria.system.database import db
from sefaria import settings

args = json.loads(sys.argv[1])
titles = list(args.get("titles") or [])
if args.get("category"):
    path = args["category"]
    titles += [i.title for i in library.all_index_records() if i.categories[:len(path)] == path]
titles = list(dict.fromkeys(titles))
print("TOTAL " + json.dumps(len(titles)), flush=True)

def node_terms(node, found):
    if getattr(node, "sharedTitle", None):
        found.add(node.sharedTitle)
    for child in getattr(node, "children", []):
        node_terms(child, found)
    return found

def check_book(t):
    info = {"errors": []}
    try:
        idx = library.get_index(t)
        idx._validate()
    except Exception as e:
        info["errors"].append(f"index: {type(e).__name__}: {e}")
        return info
    info["titles"] = sorted({idx.title} | set(idx.nodes.all_node_titles("en")) | set(idx.nodes.all_node_titles("he")))
    info["base_text_titles"] = list(getattr(idx, "base_text_titles", []) or [])
    terms = node_terms(idx.nodes, set())
    for struct in idx.get_alt_structures().values():
        node_terms(struct, terms)
    if getattr(idx, "collective_title", None):
        terms.add(idx.collective_title)
    paths = [idx.categories[:i] for i in range(1, len(idx.categories) + 1)]
    for p in paths:
        cat = Category().load({"path": p})
        if cat is None:
            info["errors"].append(f"category {'/'.join(p)} missing")
        elif getattr(cat, "sharedTitle", None):
            terms.add(cat.sharedTitle)
    info["terms"], info["category_paths"] = sorted(terms), paths
    info["versions"] = []
    for v in VersionSet({"title": idx.title}):
        try:
            v._validate()
        except Exception as e:
            info["errors"].append(f"version {v.language}/{v.versionTitle}: {type(e).__name__}: {e}")
        info["versions"].append([v.language, v.versionTitle])
    info["segments"] = [r.normal() for r in idx.all_segment_refs()]
    info["link_ids"], bad, checked = [], [], {}
    # The plain prefix lets Mongo use the refs index; Ref.regex() alone (it has "|") scans every link.
    prefix = "^" + re.escape(idx.title)
    for link in db.links.find({"$and": [{"refs": {"$regex": prefix}}, {"refs": {"$regex": Ref(idx.title).regex()}}]}, {"refs": 1}):
        problems = []
        for r in link.get("refs", []):
            if r not in checked:
                try:
                    Ref(r)
                    checked[r] = None
                except Exception as e:
                    checked[r] = f"{type(e).__name__}: {e}"
            if checked[r]:
                problems.append(checked[r])
        if problems:
            bad.append([link.get("refs"), problems[0]])
        else:
            info["link_ids"].append(str(link["_id"]))
    if bad:
        info["bad_links"] = bad
    return info

for t in titles:
    print("BOOK " + json.dumps({"title": t, "info": check_book(t)}, ensure_ascii=False), flush=True)
    Ref.clear_cache()
    gc.collect()

mongo = {"host": settings.MONGO_HOST, "port": settings.MONGO_PORT, "db": settings.SEFARIA_DB}
peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // (1024 * 1024 if sys.platform == 'darwin' else 1024)  # bytes on macOS, KB on Linux
print("SOURCE_DONE " + json.dumps({"mongo": mongo, "peak_memory_mb": peak_mb}), flush=True)
"""


def parse_source_output(text):
    """SOURCE_SCRIPT's output lines -> the report build_plan takes."""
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


# Any web pod: the Mongo this deployment uses (to reach a cauldron's Mongo by port-forward).
MONGO_INFO_SCRIPT = r"""
import json
import django
django.setup()
from sefaria import settings
print("MONGO_INFO " + json.dumps({"host": settings.MONGO_HOST, "port": settings.MONGO_PORT, "db": settings.SEFARIA_DB}))
"""

# Prod web pod, before the restarts. No library is loaded. Running processes keep what they have;
# a process that starts afterwards finds these keys empty and builds them from Mongo (new books included).
PREPARE_SCRIPT = r"""
import json, sys
import django
django.setup()
from sefaria.system import cache as scache

for key in json.loads(sys.argv[1])["keys"]:
    scache.delete_shared_cache_elem(key)
print("PREPARE_RESULT " + json.dumps({"deleted_keys": True}))
"""

# Any web pod, no library: ask this pod's own gunicorn (127.0.0.1, so no Varnish or load balancer) for
# each book, a few times since each request may reach a different worker. After a copy every book must
# come back as an index; after an undo, as "No book named".
POD_CHECK_SCRIPT = r"""
import json, sys, urllib.parse, urllib.request

args = json.loads(sys.argv[1])
wrong = []
for title in args["titles"]:
    url = "http://127.0.0.1:80/api/v2/raw/index/" + urllib.parse.quote(title.replace(" ", "_"))
    for _ in range(args.get("tries", 4)):
        request = urllib.request.Request(url, headers={"Host": args["host"], "X-Forwarded-Proto": "https"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                body = json.loads(response.read() or b"{}")
            present = body.get("title") == title
        except Exception as e:
            wrong.append(f"{title}: {type(e).__name__}: {e}")
            break
        if present != args["expect_present"]:
            wrong.append(f"{title}: " + ("not served" if args["expect_present"] else "still served"))
            break
print("POD_CHECK " + json.dumps({"wrong": wrong}))
"""

# Prod web pod, after every web pod restarted. No library is loaded.
FINISH_SCRIPT = r"""
import json, re, sys, time
import django
django.setup()
from sefaria.settings import USE_VARNISH
from sefaria.system import cache as scache

args = json.loads(sys.argv[1])
titles, expect_present = args["titles"], args["expect_present"]
toc_json = scache.get_shared_cache_elem("toc_json") or ""
wrong = [t for t in titles if (json.dumps(t)[1:-1] in toc_json) != expect_present]
result = {"toc_wrong": wrong}  # present after a copy / absent after an undo, as expected?
if not wrong:
    # Pages link /data.<last_cached>.js (cached a year). During the restarts an old pod could render the
    # new stamp with its old TOC, so stamp again now that every pod has the new books.
    scache.set_shared_cache_elem("last_cached", time.time())
    result["data_js_restamped"] = True
if USE_VARNISH:
    from sefaria.system.varnish.common import ban_url
    for t in titles:  # also clears "No book named" answers cached from old pods during the restarts
        ban_url(re.escape(t.replace(" ", "_")))
    result["varnish_banned"] = len(titles)
print("FINISH_RESULT " + json.dumps(result))
"""
