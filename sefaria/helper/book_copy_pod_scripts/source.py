"""
Runs in a cauldron scratch pod (see scripts/copy_books_to_prod.py), with the ORM: the cauldron's own Mongo
and caches, so the checks match the data being copied. Argument: JSON {"titles": [...], "category": [...]}.

Prints one line per book as it goes -- "BOOK {title, info}" -- then "SOURCE_DONE {...}";
book_copy.parse_source_output() assembles the report. Light on memory: one book at a time, link refs read
raw and each distinct ref parsed once, the Ref cache cleared after every book.
"""
# ruff: noqa: E402 -- django.setup() must run before the model imports

import gc
import json
import re
import resource
import sys

import django

django.setup()
from sefaria import settings
from sefaria.model import Category, Ref, VersionSet, library
from sefaria.system.database import db

args = json.loads(sys.argv[1])
titles = list(args.get("titles") or [])
if args.get("category"):
    path = args["category"]
    titles += [i.title for i in library.all_index_records() if i.categories[: len(path)] == path]
titles = list(dict.fromkeys(titles))
print("TOTAL " + json.dumps(len(titles)), flush=True)


def node_terms(node, found):
    if getattr(node, "sharedTitle", None):
        found.add(node.sharedTitle)
    for child in getattr(node, "children", []):
        node_terms(child, found)
    return found


def check_links(idx, info):
    info["link_ids"], bad, checked = [], [], {}
    # The plain prefix lets Mongo use the refs index; Ref.regex() alone (it has "|") scans every link.
    query = {"$and": [{"refs": {"$regex": "^" + re.escape(idx.title)}}, {"refs": {"$regex": Ref(idx.title).regex()}}]}
    for link in db.links.find(query, {"refs": 1}):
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
    info["authors"] = list(getattr(idx, "authors", []) or [])  # AuthorTopic slugs; the destination must have them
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
    check_links(idx, info)
    return info


for t in titles:
    print("BOOK " + json.dumps({"title": t, "info": check_book(t)}, ensure_ascii=False), flush=True)
    Ref.clear_cache()
    gc.collect()

mongo = {"host": settings.MONGO_HOST, "port": settings.MONGO_PORT, "db": settings.SEFARIA_DB}
peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // (1024 * 1024 if sys.platform == "darwin" else 1024)
print("SOURCE_DONE " + json.dumps({"mongo": mongo, "peak_memory_mb": peak_mb}), flush=True)
