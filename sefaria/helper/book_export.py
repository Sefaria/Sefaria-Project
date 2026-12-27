"""
Validate books with the ORM and list what they need, for `manage.py export_books` (see book_copy.py).

Light on memory: one book at a time, link refs read raw and each distinct ref parsed once, the Ref
cache cleared after every book.
"""

import gc
import re

from sefaria.model import Category, Ref, VersionSet, library
from sefaria.system.database import db


def books_in(category):
    """Titles of every index under `category` (a path, as a list)."""
    return [i.title for i in library.all_index_records() if i.categories[: len(category)] == category]


def check_books(titles, log=lambda message: None):
    """{title: info}; see check_book."""
    books = {}
    for i, title in enumerate(titles, 1):
        books[title] = check_book(title)
        log(f"validated {i}/{len(titles)}: {title}")
        Ref.clear_cache()
        gc.collect()
    return books


def _node_terms(node, found):
    if getattr(node, "sharedTitle", None):
        found.add(node.sharedTitle)
    for child in getattr(node, "children", []):
        _node_terms(child, found)
    return found


def _check_links(index, info):
    info["link_ids"], info["bad_links"], checked = [], [], {}
    # The plain prefix lets Mongo use the refs index; Ref.regex() alone (it has "|") scans every link.
    prefix, exact = "^" + re.escape(index.title), Ref(index.title).regex()
    for link in db.links.find({"$and": [{"refs": {"$regex": prefix}}, {"refs": {"$regex": exact}}]}, {"refs": 1}):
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
            info["bad_links"].append([link.get("refs"), problems[0]])
        else:
            info["link_ids"].append(str(link["_id"]))


def check_book(title):
    """What build_plan needs to know about a book. With `errors`, the book can't be copied."""
    info = {"errors": []}
    try:
        index = library.get_index(title)
        index._validate()
    except Exception as e:
        info["errors"].append(f"index: {type(e).__name__}: {e}")
        return info
    names = {index.title} | set(index.nodes.all_node_titles("en")) | set(index.nodes.all_node_titles("he"))
    info["titles"] = sorted(names)
    info["base_text_titles"] = list(getattr(index, "base_text_titles", None) or [])
    info["authors"] = list(getattr(index, "authors", None) or [])  # AuthorTopic slugs; the destination must have them
    terms = _node_terms(index.nodes, set())
    for struct in index.get_alt_structures().values():
        _node_terms(struct, terms)
    if getattr(index, "collective_title", None):
        terms.add(index.collective_title)
    paths = [index.categories[:i] for i in range(1, len(index.categories) + 1)]
    for path in paths:
        category = Category().load({"path": path})
        if category is None:
            info["errors"].append(f"category {'/'.join(path)} missing")
        elif getattr(category, "sharedTitle", None):
            terms.add(category.sharedTitle)
    info["terms"], info["category_paths"] = sorted(terms), paths
    info["versions"] = []
    for version in VersionSet({"title": index.title}):
        try:
            version._validate()
        except Exception as e:
            info["errors"].append(f"version {version.language}/{version.versionTitle}: {type(e).__name__}: {e}")
        info["versions"].append([version.language, version.versionTitle])
    info["segments"] = [r.normal() for r in index.all_segment_refs()]
    _check_links(index, info)
    return info
