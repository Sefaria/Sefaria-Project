"""Term, term scheme, linker term and category writes on Postgres (step 4, writes, second half; complete-model.md
Decided 63).

`Term`, `TermScheme`, `NonUniqueTerm` and `Category` saves and deletes write TERM / TERM_TRANSLATION / SECTION_NAME,
TERM_SCHEME, LINKER_TERM and CATEGORY with their TITLE and MATCH_TEMPLATE rows, inside a write unit, by the rules of the
works loader (`works.load_vocabulary`, `works.load_categories`, `works.title_rows`) and of
`structures.load_linker_terms` / `load_category_match_templates`.

Where today's term lives (complete-model.md section 2) decides what a save writes:

* a **TERM** (a shared title, or a scheme member) stays a TERM: its scheme, its titles in stored order, and the
  parasha anchor of its `ref` (`links.load_term_anchors`' rule);
* a **TERM_TRANSLATION** (no structural role) stays one, unless the save gives it a scheme (the loader's rule then
  makes it a TERM); its `ref` is not kept (`term_ref_dropped`, as at load);
* a **section-name-only client term** (a SECTION_NAME row with `is_in_client_terms`) keeps its English name and takes
  the Hebrew primary title as `name_he`; other titles are not kept, as at load;
* a **new** term follows the loader's rule: a scheme makes it a TERM, a name already used as a section name makes it a
  client-term section name, anything else is a TERM_TRANSLATION. A name that becomes a shared title later (a category,
  a node or a collective title names it) is promoted to TERM by that save (`ensure_term`), as a reload would.

Attributes nothing reads are not stored (`order`, `good_to_promote`, `category`, `description`; Decided 35, 48).

**Renames follow by key.** Categories, nodes and works point at a term by id, so renaming a term renames every
category path, shared node title and collective title that uses it (MongoDB has no such cascade: the records keep the
old name and stop finding the term). Category paths are not stored: they are derived from the tree, and the id map
(entity `category`, keyed by path, which index saves use to find a work's category) is re-keyed after every change
that moves or renames a category (`rekey_category_paths`).
"""

from __future__ import annotations

from text_model.repository.write_loader import DocMongo, WriteContext
from text_model.repository.write_unit import write_unit

URL_SCHEMES = ("http://", "https://")


def _context(unit):
    return WriteContext(unit, DocMongo(), [], domain="works")


def synthetic_key(_id, collection):
    """The integer row key of a document `_id` built by `library_docs.synthetic_id(collection, <int>)`, or None (a
    hashed key, or another collection's id)."""
    from text_model.repository.library_docs import COLLECTION_CODES

    s = str(_id) if _id is not None else ""
    if len(s) != 24 or int(s[:2], 16) != COLLECTION_CODES[collection]:
        return None
    return int(s[2:], 16)


def _title_rows(ctx, titles, owner, entity):
    from text_model.migration.works import title_rows

    return title_rows(ctx, titles, owner, entity)


def _primary(titles, lang):
    from text_model.migration.works import primary_title

    return primary_title(titles, lang)


# ---------------------------------------------------------------------------------------------------------------------
# terms
# ---------------------------------------------------------------------------------------------------------------------


def _scheme_id(unit, ctx, scheme):
    if not scheme or not isinstance(scheme, str) or scheme.startswith(URL_SCHEMES):
        return None
    rows = unit.execute("SELECT term_scheme_id FROM term_scheme WHERE name = %s", (scheme,))
    if rows:
        return rows[0][0]
    # a scheme value without a scheme document: created, as at load (`term_scheme_created`)
    ctx.problem("term_scheme_created", scheme, "scheme value without a term_scheme document", entity="term_scheme",
                severity="info")  # fmt: skip
    sid = ctx.ids.get_or_create("term_scheme", scheme)
    unit.execute("INSERT INTO term_scheme (term_scheme_id, name) VALUES (%s, %s)", (sid, scheme))
    return sid


def _where(unit, name):
    """Where the term `name` lives: ('term', term_id) | ('translation', name) | ('section_name', id) | None."""
    rows = unit.execute("SELECT term_id FROM term WHERE name = %s", (name,))
    if rows:
        return "term", rows[0][0]
    if unit.execute("SELECT 1 FROM term_translation WHERE name = %s", (name,)):
        return "translation", name
    rows = unit.execute("SELECT section_name_id, is_in_client_terms FROM section_name WHERE name = %s", (name,))
    if rows:
        return ("section_name", rows[0][0]) if rows[0][1] else ("section_name_only", rows[0][0])
    return None


def _write_term_row(unit, ctx, term_id, name, doc, old_name=None):
    scheme = doc.get("scheme")
    if isinstance(scheme, str) and scheme.startswith(URL_SCHEMES):
        ctx.problem("term_scheme_url_nulled", name, scheme, entity="term", severity="info")
    sid = _scheme_id(unit, ctx, scheme)
    if term_id is None:
        term_id = ctx.ids.get_or_create("term", name)
        unit.execute("INSERT INTO term (term_id, name, term_scheme_id) VALUES (%s, %s, %s)", (term_id, name, sid))
    else:
        unit.execute("UPDATE term SET name = %s, term_scheme_id = %s WHERE term_id = %s", (name, sid, term_id))
        if old_name is not None and old_name != name:
            unit.execute("UPDATE text_model_migration.id_map SET key = %s WHERE entity = 'term' AND key = %s",
                         (name, old_name))  # fmt: skip
            ctx.ids.forget("term")
    unit.execute("DELETE FROM title WHERE term_id = %s", (term_id,))
    unit.copy("title", ["term_id", "language", "title_text", "is_primary", "display_mode"],
              [(term_id, *r) for r in _title_rows(ctx, doc.get("titles"), name, "term")])  # fmt: skip
    _write_term_anchor(unit, ctx, term_id, name, doc.get("ref"), scheme)
    return term_id


def _write_term_anchor(unit, ctx, term_id, name, ref, scheme):
    """`term.anchor_id` from the term's `ref` (`links.load_term_anchors`: a chunk is a one-segment range)."""
    from text_model.migration import links as loader
    from text_model.repository.write_links import _anchor_id
    from text_model.repository.write_text import WriteRefResolver

    anchor_id = None
    if ref is not None:
        if scheme != "Parasha":
            ctx.problem("term_ref_not_parasha", name, ref, entity="term", severity="warning")
        resolved = WriteRefResolver(ctx).resolve(ref)
        ar = loader.as_anchor_resolution(resolved)
        if ar is None:
            ctx.problem("term_ref_unresolved", name, {"ref": ref, "reason": resolved.reason}, entity="term",
                        severity="warning")  # fmt: skip
        else:
            anchor_id = _anchor_id(unit, ctx, ar)
    unit.execute("UPDATE term SET anchor_id = %s WHERE term_id = %s", (anchor_id, term_id))


def _write_translation(unit, ctx, name, doc, old_name=None):
    if old_name is not None and old_name != name:
        unit.execute("DELETE FROM title WHERE term_translation_name = %s", (old_name,))
        unit.execute("DELETE FROM term_translation WHERE name = %s", (old_name,))
    unit.execute("INSERT INTO term_translation (name) VALUES (%s) ON CONFLICT (name) DO NOTHING", (name,))
    unit.execute("DELETE FROM title WHERE term_translation_name = %s", (name,))
    unit.copy("title", ["term_translation_name", "language", "title_text", "is_primary", "display_mode"],
              [(name, *r) for r in _title_rows(ctx, doc.get("titles"), name, "term_translation")])  # fmt: skip
    if doc.get("ref") is not None:
        ctx.problem("term_ref_dropped", name, doc.get("ref"), entity="term")


def _remove_translation(unit, name):
    unit.execute("DELETE FROM title WHERE term_translation_name = %s", (name,))
    unit.execute("DELETE FROM term_translation WHERE name = %s", (name,))


def _term_uses(unit, term_id) -> tuple:
    """(categories, nodes, works) that name the TERM as their title."""
    return unit.execute(
        "SELECT (SELECT count(*) FROM category WHERE term_id = %(t)s), "
        "(SELECT count(*) FROM node WHERE term_id = %(t)s), "
        "(SELECT count(*) FROM work WHERE collective_term_id = %(t)s)",
        {"t": term_id},
    )[0]


def _delete_term_row(unit, term_id, name):
    unit.execute("DELETE FROM title WHERE term_id = %s", (term_id,))
    unit.execute("DELETE FROM term WHERE term_id = %s", (term_id,))
    unit.execute("DELETE FROM text_model_migration.id_map WHERE entity = 'term' AND key = %s", (name,))


def _is_term_scheme(doc):
    scheme = doc.get("scheme")
    return bool(scheme) and isinstance(scheme, str) and not scheme.startswith(URL_SCHEMES)


def save_term(term, is_new):
    """`Term.save` on Postgres (see the module docstring for where the term goes). Returns the document id the face
    serves for the term where it now lives."""
    from sefaria.system.exceptions import InputError
    from text_model.repository.library_docs import synthetic_id

    doc = {k: v for k, v in term._saveable_attrs().items() if k != "_id"}
    name = doc["name"]
    old_name = None if is_new else (term.pkeys_orig_values.get("name") or name)
    with write_unit(f"term:{name}") as unit:
        ctx = _context(unit)
        unit.lock_name("term", name)
        where = _where(unit, old_name or name)
        doc_id = synthetic_id("term", f"translation:{name}")
        if where is not None and where[0] == "section_name" and name != (old_name or name):
            # a renamed client term of a section name: the section name stays (nodes name it) and is no client term
            # any more; the term goes on under its new name as a new term would (what a reload gives)
            unit.execute("UPDATE section_name SET is_in_client_terms = false WHERE section_name_id = %s", (where[1],))
            where = _where(unit, name)
            if where is not None and where[0] in ("term", "translation"):
                raise InputError(f"A Term named {name!r} already exists")
        if where is not None and where[0] == "term":
            if not _is_term_scheme(doc) and not any(_term_uses(unit, where[1])):
                # no scheme and no category, node or work names it: the loader's rule makes it a term translation
                _delete_term_row(unit, where[1], old_name or name)
                _write_translation(unit, ctx, name, doc)
            else:
                term_id = _write_term_row(unit, ctx, where[1], name, doc, old_name)
                doc_id = synthetic_id("term", term_id)
                _after_term_rename(unit, term_id, old_name, name)
        elif where is not None and where[0] == "translation":
            if _is_term_scheme(doc):
                _remove_translation(unit, old_name or name)
                doc_id = synthetic_id("term", _write_term_row(unit, ctx, None, name, doc))
            else:
                _write_translation(unit, ctx, name, doc, old_name)
        elif where is not None and where[0] in ("section_name", "section_name_only"):
            if _is_term_scheme(doc):
                doc_id = synthetic_id("term", _write_term_row(unit, ctx, None, name, doc))
            else:
                doc_id = synthetic_id("term", f"section_name:{where[1]}")
                # the client term of a section name: its English name is the section name, its Hebrew the term's
                he = _primary(doc.get("titles"), "he") or ""
                unit.execute("UPDATE section_name SET name_he = %s, is_in_client_terms = true WHERE section_name_id = %s",
                             (he, where[1]))  # fmt: skip
        elif _is_term_scheme(doc):
            doc_id = synthetic_id("term", _write_term_row(unit, ctx, None, name, doc))
        else:
            _write_translation(unit, ctx, name, doc)
        ctx.finish()
        unit.stat("terms_written")
    return doc_id


def _after_term_rename(unit, term_id, old_name, name):
    """A TERM renamed: the categories titled by it have new paths (re-keyed), and the cached library records that
    show it (works with a node or collective title of it, the TOC) are refreshed after the commit."""
    if old_name is None or old_name == name:
        return
    titles = [r[0] for r in unit.execute(
        "SELECT DISTINCT w.title FROM work w JOIN structure s ON s.work_id = w.work_id JOIN node n "
        "ON n.structure_id = s.structure_id WHERE n.term_id = %s UNION SELECT title FROM work "
        "WHERE collective_term_id = %s", (term_id, term_id))]  # fmt: skip
    has_category = bool(unit.execute("SELECT 1 FROM category WHERE term_id = %s LIMIT 1", (term_id,)))
    if has_category:
        rekey_category_paths(unit, [r[0] for r in unit.execute(
            "SELECT category_id FROM category WHERE term_id = %s", (term_id,))])  # fmt: skip
        titles += [r[0] for r in unit.execute(
            "WITH RECURSIVE c AS (SELECT category_id FROM category WHERE term_id = %s UNION "
            "SELECT k.category_id FROM category k JOIN c ON k.parent_id = c.category_id) "
            "SELECT w.title FROM work w JOIN c ON c.category_id = w.category_id", (term_id,))]  # fmt: skip
    unit.after_commit.append(lambda: refresh_library_records(sorted(set(titles)), toc=has_category or bool(titles)))


def refresh_library_records(titles, toc=False):
    """The library's cached Index records of `titles` are rebuilt from the committed rows (and the TOC, if asked)."""
    from sefaria.model import library
    from sefaria.model.text import Index, Ref

    library.get_simple_term_mapping(rebuild=True)  # the records below read their shared titles from it
    for title in titles:
        idx = Index().load({"title": title})
        if idx is not None:
            library.refresh_index_record_in_cache(idx)
    if titles:
        library.reset_text_titles_cache()
        Ref.clear_cache()
    if toc:
        library.rebuild_toc()


def ensure_term(unit, ctx, name) -> int | None:
    """The TERM row of `name`, promoted from TERM_TRANSLATION or a client-term section name when a category, node or
    collective title starts to use it (it then has a structural role: the loader's rule makes it a TERM). None when no
    term of that name exists."""
    if not isinstance(name, str):
        return None
    where = _where(unit, name)
    if where is None or where[0] == "section_name_only":
        return None  # (a section name that is no client term is no term)
    if where[0] == "term":
        return where[1]
    term_id = ctx.ids.get_or_create("term", name)
    if where[0] == "translation":
        titles = unit.execute(
            "SELECT language, title_text, is_primary, display_mode FROM title WHERE term_translation_name = %s "
            "ORDER BY title_id",
            (name,),
        )
        _remove_translation(unit, name)
    else:
        he = unit.execute("SELECT name_he FROM section_name WHERE section_name_id = %s", (where[1],))[0][0]
        titles = [("en", name, True, None), ("he", he, True, None)]
    unit.execute("INSERT INTO term (term_id, name, term_scheme_id) VALUES (%s, %s, NULL)", (term_id, name))
    unit.copy("title", ["term_id", "language", "title_text", "is_primary", "display_mode"],
              [(term_id, *r) for r in titles])  # fmt: skip
    ctx.problem("term_promoted_to_shared_title", name, where[0], entity="term", severity="info")
    return term_id


def delete_term(term) -> None:
    """`Term.delete` on Postgres. A TERM that a category, node or work still names is refused (`InputError`): Postgres
    cannot keep a shared title that points nowhere, where MongoDB leaves the records with the name of a term that is
    gone."""
    from sefaria.system.exceptions import InputError

    name = term.pkeys_orig_values.get("name") or term.name
    with write_unit(f"term-delete:{name}") as unit:
        where = _where(unit, name)
        if where is None:
            return
        if where[0] == "term":
            tid = where[1]
            used = _term_uses(unit, tid)
            if any(used):
                raise InputError(
                    f"Term {name!r} is still used (categories {used[0]}, nodes {used[1]}, collective titles {used[2]})"
                )
            _delete_term_row(unit, tid, name)
        elif where[0] == "translation":
            _remove_translation(unit, name)
        elif where[0] == "section_name":
            # the section name stays (nodes name it); it is no longer a client term
            unit.execute("UPDATE section_name SET is_in_client_terms = false WHERE section_name_id = %s", (where[1],))


# ---------------------------------------------------------------------------------------------------------------------
# term schemes, linker terms
# ---------------------------------------------------------------------------------------------------------------------


def save_term_scheme(scheme, is_new) -> int:
    name = scheme.name
    old = None if is_new else scheme.pkeys_orig_values.get("name")
    with write_unit(f"term_scheme:{name}") as unit:
        ctx = _context(unit)
        rows = unit.execute("SELECT term_scheme_id FROM term_scheme WHERE name = %s", (old or name,))
        if rows:
            sid = rows[0][0]
            unit.execute("UPDATE term_scheme SET name = %s WHERE term_scheme_id = %s", (name, sid))
            if old and old != name:
                unit.execute("UPDATE text_model_migration.id_map SET key = %s WHERE entity = 'term_scheme' "
                             "AND key = %s", (name, old))  # fmt: skip
        else:
            sid = ctx.ids.get_or_create("term_scheme", name)
            unit.execute("INSERT INTO term_scheme (term_scheme_id, name) VALUES (%s, %s)", (sid, name))
        ctx.finish()
    return sid


def delete_term_scheme(scheme) -> None:
    from sefaria.system.exceptions import InputError

    name = scheme.pkeys_orig_values.get("name") or scheme.name
    with write_unit(f"term_scheme-delete:{name}") as unit:
        rows = unit.execute("SELECT term_scheme_id FROM term_scheme WHERE name = %s", (name,))
        if not rows:
            return
        if unit.execute("SELECT 1 FROM term WHERE term_scheme_id = %s LIMIT 1", (rows[0][0],)):
            raise InputError(f"Term scheme {name!r} still has terms")
        unit.execute("DELETE FROM term_scheme WHERE term_scheme_id = %s", (rows[0][0],))
        unit.execute("DELETE FROM text_model_migration.id_map WHERE entity = 'term_scheme' AND key = %s", (name,))


def save_linker_term(term, is_new) -> None:
    """`NonUniqueTerm.save` on Postgres: LINKER_TERM and its titles (`structures.load_linker_terms`). A changed slug
    moves the titles to the new slug; the old slug is deleted (refused by the database while a match template names
    it, as at load)."""
    slug = term.slug
    old = None if is_new else (getattr(term, "pkeys_orig_values", {}).get("slug") or getattr(term, "_orig_slug", None))
    with write_unit(f"linker_term:{slug}") as unit:
        ctx = _context(unit)
        unit.execute("INSERT INTO linker_term (slug) VALUES (%s) ON CONFLICT (slug) DO NOTHING", (slug,))
        unit.execute("DELETE FROM title WHERE linker_term_slug = %s", (slug,))
        unit.copy("title", ["linker_term_slug", "language", "title_text", "is_primary", "display_mode"],
                  [(slug, *r) for r in _title_rows(ctx, term.title_group.titles, slug, "linker_term")])  # fmt: skip
        if old and old != slug:
            unit.execute("DELETE FROM title WHERE linker_term_slug = %s", (old,))
            unit.execute("DELETE FROM linker_term WHERE slug = %s", (old,))


def delete_linker_term(slug) -> None:
    """`NonUniqueTerm.delete` on Postgres. A slug a match template still names is refused (`InputError`; the
    database's `linker_term_in_use_check`), where MongoDB leaves the templates naming a term that is gone."""
    from sefaria.system.exceptions import InputError

    with write_unit(f"linker_term-delete:{slug}") as unit:
        if unit.execute("SELECT 1 FROM match_template WHERE %s = ANY(term_slugs) LIMIT 1", (slug,)):
            raise InputError(f"Linker term {slug!r} is still named by match templates")
        unit.execute("DELETE FROM title WHERE linker_term_slug = %s", (slug,))
        unit.execute("DELETE FROM linker_term WHERE slug = %s", (slug,))


# ---------------------------------------------------------------------------------------------------------------------
# categories
# ---------------------------------------------------------------------------------------------------------------------


def _category_tree(unit):
    """({category_id: path}, {category_id: parent_id}) from the rows as the unit sees them (the face's own
    derivation of the paths)."""
    from text_model.repository import library_docs

    rows, titles = library_docs._category_rows(library_docs.Reader(unit.conn))
    return library_docs._category_paths(rows, titles), {r[0]: r[1] for r in rows}


def _category_paths(unit):
    return _category_tree(unit)[0]


def rekey_category_paths(unit, roots) -> int:
    """The id map's `category` keys (paths) of the categories `roots` and of everything below them follow the tree
    after a rename or a move. Returns how many changed."""
    paths, parents = _category_tree(unit)
    below = set(roots)
    grew = True
    while grew:  # (the tree is a few levels deep)
        more = {cid for cid, parent in parents.items() if parent in below and cid not in below}
        below |= more
        grew = bool(more)
    current = {cid: key for key, cid in unit.execute(
        "SELECT key, id FROM text_model_migration.id_map WHERE entity = 'category' AND id = ANY(%s)",
        (sorted(below),))}  # fmt: skip
    changed = [(cid, "/".join(paths[cid])) for cid in sorted(below & set(paths))
               if current.get(cid) != "/".join(paths[cid])]  # fmt: skip
    if not changed:
        return 0
    unit.execute("DELETE FROM text_model_migration.id_map WHERE entity = 'category' AND id = ANY(%s)",
                 ([c for c, _k in changed],))  # fmt: skip
    unit.execute_values("INSERT INTO text_model_migration.id_map (entity, key, id) VALUES %s "
                        "ON CONFLICT (entity, key) DO UPDATE SET id = EXCLUDED.id",
                        [("category", k, c) for c, k in changed])  # fmt: skip
    return len(changed)


def _category_id(unit, cat, is_new):
    """The row of a category being saved: by its document id (the face's synthetic id of the row), else by the path it
    was loaded with."""
    if is_new:
        return None
    cid = synthetic_key(getattr(cat, "_id", None), "category")
    if cid is not None and unit.execute("SELECT 1 FROM category WHERE category_id = %s", (cid,)):
        return cid
    orig = cat.pkeys_orig_values.get("path")
    if orig:
        rows = unit.execute("SELECT id FROM text_model_migration.id_map WHERE entity = 'category' AND key = %s",
                            ("/".join(orig),))  # fmt: skip
        if rows:
            return rows[0][0]
    return None


def save_category(cat, is_new):
    """`Category.save` on Postgres: CATEGORY (parent by path, title by term or TITLE rows, order, flags,
    descriptions) and its match templates, by the works loader's rules; then the id map's paths follow the tree.
    Returns the document id (the synthetic id the face serves)."""
    from sefaria.system.exceptions import InputError
    from text_model.migration.works import as_bool, as_text

    doc = {k: v for k, v in cat._saveable_attrs().items() if k != "_id"}
    path = list(doc["path"])
    key = "/".join(path)
    with write_unit(f"category:{key}") as unit:
        ctx = _context(unit)
        unit.lock_name("category", "*")  # paths are derived from the whole tree: one category writer at a time
        cid = _category_id(unit, cat, is_new)
        parent_id = None
        if len(path) > 1:
            rows = unit.execute("SELECT id FROM text_model_migration.id_map WHERE entity = 'category' AND key = %s",
                                ("/".join(path[:-1]),))  # fmt: skip
            if not rows:
                raise InputError(f"Category {key}: its parent {'/'.join(path[:-1])} does not exist")
            parent_id = rows[0][0]
        shared = doc.get("sharedTitle")
        term_id = ensure_term(unit, ctx, shared) if shared else None
        if shared and term_id is None:
            raise InputError(f"Category {key}: no term named {shared!r}")
        order = doc.get("order")
        if order is not None and not isinstance(order, int):
            ctx.problem("unexpected_type", key, {"field": "order", "value": repr(order)}, entity="category")
            order = None
        values = (
            parent_id, term_id, order, as_bool(ctx, doc.get("isPrimary"), key, "isPrimary", "category"),
            as_text(ctx, doc.get("searchRoot"), key, "searchRoot", "category"), doc.get("enDesc"), doc.get("heDesc"),
            doc.get("enShortDesc"), doc.get("heShortDesc"),
        )  # fmt: skip
        if cid is None:
            cid = ctx.ids.allocate("category", 1)[0]
            unit.execute(
                "INSERT INTO category (category_id, parent_id, term_id, position, is_primary, search_root, "
                "description_en, description_he, short_description_en, short_description_he) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (cid, *values),
            )
        else:
            if parent_id == cid:
                raise InputError(f"Category {key} cannot be its own parent")
            unit.execute(
                "UPDATE category SET parent_id = %s, term_id = %s, position = %s, is_primary = %s, search_root = %s, "
                "description_en = %s, description_he = %s, short_description_en = %s, short_description_he = %s "
                "WHERE category_id = %s",
                (*values, cid),
            )
        unit.execute("DELETE FROM title WHERE category_id = %s", (cid,))
        if not shared:
            unit.copy("title", ["category_id", "language", "title_text", "is_primary", "display_mode"],
                      [(cid, *r) for r in _title_rows(ctx, doc.get("titles"), key, "category")])  # fmt: skip
        _write_category_templates(unit, ctx, cid, key, doc.get("match_templates"))
        paths = _category_paths(unit)
        if paths.get(cid) != path:
            raise InputError(f"Category {key}: its title names {'/'.join(paths.get(cid) or [])!r}, not its path")
        dup = [c for c, p in paths.items() if p == path and c != cid]
        if dup:
            from sefaria.system.exceptions import DuplicateRecordError

            raise DuplicateRecordError(f"Category with path {path} already exists")
        rekey_category_paths(unit, [cid])
        ctx.finish()
        unit.stat("categories_written")
    return cid


def _write_category_templates(unit, ctx, cid, key, templates):
    unit.execute("DELETE FROM match_template WHERE category_id = %s", (cid,))
    rows = []
    for i, mt in enumerate(templates or []):
        slugs = mt.get("term_slugs") if isinstance(mt, dict) else None
        scope = mt.get("scope") if isinstance(mt, dict) else None
        if not isinstance(slugs, list) or scope not in (None, "alone", "any"):
            ctx.problem("bad_match_template", key, repr(mt)[:200], entity="match_template")
            continue
        known = {r[0] for r in unit.execute("SELECT slug FROM linker_term WHERE slug = ANY(%s)", (slugs,))}
        missing = [s for s in slugs if s not in known]
        if missing:
            ctx.problem("match_template_unknown_linker_term", key, {"slugs": missing}, entity="match_template")
            continue
        rows.append((cid, i, scope, slugs))
    unit.copy("match_template", ["category_id", "position", "match_scope", "term_slugs"], rows)


def delete_category(cat) -> None:
    """`Category.delete` on Postgres (after `can_delete`: no children in the TOC). A category that still has child
    categories or works in the database is refused (foreign keys)."""
    from sefaria.system.exceptions import InputError

    with write_unit("category-delete") as unit:
        cid = _category_id(unit, cat, False)
        if cid is None:
            return
        used = unit.execute(
            "SELECT (SELECT count(*) FROM category WHERE parent_id = %(c)s), "
            "(SELECT count(*) FROM work WHERE category_id = %(c)s)",
            {"c": cid},
        )[0]
        if any(used):
            raise InputError(f"Category {'/'.join(cat.path)} still has {used[0]} categories and {used[1]} works")
        unit.execute("DELETE FROM match_template WHERE category_id = %s", (cid,))
        unit.execute("DELETE FROM title WHERE category_id = %s", (cid,))
        unit.execute("DELETE FROM category WHERE category_id = %s", (cid,))
        unit.execute("DELETE FROM text_model_migration.id_map WHERE entity = 'category' AND id = %s", (cid,))


def ensure_terms_of_index(unit, ctx, doc) -> None:
    """Before an index save: the shared node titles and the collective title it names are TERM rows (`ensure_term`),
    as a reload would make them (they now have a structural role)."""
    from text_model.migration.works import iter_schema_nodes

    names = {doc.get("collective_title")}
    for root in [doc.get("schema") or {}, *(doc.get("alt_structs") or {}).values()]:
        names |= {n.get("sharedTitle") for n in iter_schema_nodes(root)}
    for name in sorted(n for n in names if isinstance(n, str) and n):
        ensure_term(unit, ctx, name)
