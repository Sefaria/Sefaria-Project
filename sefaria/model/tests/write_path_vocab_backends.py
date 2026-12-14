"""
Postgres cleanup, by key, of the fixtures of the resource, lexicon and term / category write-path tests
(``wp_resources_test``, ``wp_lexicon_test``, ``wp_terms_categories_test``); the counterpart of
``write_path_backends.purge_work_rows`` / ``purge_topic_rows`` for these records.

Fixture keys: websites, terms, term translations, term schemes, categories and lexicons are named ``WPChar ...``;
webpage and media URLs have a host ``wpchar-...``; manuscripts and linker terms a slug ``wpchar-...``; guides, passages
and manuscript pages point into ``WPChar`` works (and go with them, ``write_path_backends.purge_work_rows``).

This module is not collected by pytest.
"""

from __future__ import annotations

PREFIX = "WPChar"
SLUG_PREFIX = PREFIX.lower() + "-"
OTHER_TEXT = "coalesce(new_values::text, old_values::text)"
KEY_TEXT = "coalesce(key, '')"


def fixture_text(column):
    """SQL: the text `column` names a fixture (`WPChar ` or `wpchar-` somewhere in it)."""
    return f"(strpos({column}, '{PREFIX} ') > 0 OR strpos({column}, '{SLUG_PREFIX}') > 0)"


def purge_resource_rows():
    """Remove the fixture external resources from Postgres, by key, in one transaction: webpages and media whose URL
    host starts with `wpchar-`, websites named `WPChar ...`, manuscripts with a `wpchar-` slug and their pages, the
    webpages, manuscript pages, media, guides and passages that point into a `WPChar ` work (or whose targets are
    refs kept as written into one), and their change-log and problem rows. Ref-topic links and notes are not
    touched."""
    from text_model.migration.resources import delete_resources
    from text_model.repository.write_resources import rematch_webpages
    from text_model.repository.write_unit import write_unit

    host = "://" + SLUG_PREFIX
    n, p = len(PREFIX) + 1, PREFIX + " "
    with write_unit("test-purge:resources") as unit:
        with unit.conn.cursor() as cur:
            ids = [r[0] for r in unit.execute(
                "SELECT external_resource_id FROM webpage WHERE strpos(url, %s) > 0", (host,))]  # fmt: skip
            delete_resources(cur, ids, "webpage")
            ids = [r[0] for r in unit.execute(
                "SELECT external_resource_id FROM media WHERE strpos(media_url, %s) > 0", (host,))]  # fmt: skip
            delete_resources(cur, ids, "media")
            manuscripts = [r[0] for r in unit.execute(
                "SELECT manuscript_id FROM manuscript WHERE left(slug, %s) = %s",
                (len(SLUG_PREFIX), SLUG_PREFIX))]  # fmt: skip
            ids = [r[0] for r in unit.execute(
                "SELECT external_resource_id FROM manuscript_page WHERE manuscript_id = ANY(%s)",
                (manuscripts,))]  # fmt: skip
            delete_resources(cur, ids, "manuscript_page")
            unit.execute("DELETE FROM manuscript WHERE manuscript_id = ANY(%s)", (manuscripts,))
            for kind in ("guide", "manuscript_page", "media", "webpage"):
                ids = [r[0] for r in unit.execute(
                    "SELECT DISTINCT r.external_resource_id FROM resource_target rt JOIN external_resource r "
                    "USING (external_resource_id) WHERE r.kind = %s AND left(rt.unresolved_ref, %s) = %s",
                    (kind, n, p))]  # fmt: skip
                delete_resources(cur, ids, kind)
            # resources and passages that point into a fixture work (which stays: a book shared by a test module)
            works = [r[0] for r in unit.execute("SELECT work_id FROM work WHERE left(title, %s) = %s", (n, p))]
            anchors = [r[0] for r in unit.execute(
                "SELECT a.anchor_id FROM anchor a JOIN structure s USING (structure_id) WHERE s.work_id = ANY(%s)",
                (works,))]  # fmt: skip
            found = unit.execute(
                "SELECT r.external_resource_id, r.kind FROM resource_target rt JOIN chunk c USING (chunk_id) "
                "JOIN external_resource r USING (external_resource_id) WHERE c.work_id = ANY(%s) "
                "UNION SELECT r.external_resource_id, r.kind FROM resource_target rt "
                "JOIN external_resource r USING (external_resource_id) WHERE rt.anchor_id = ANY(%s)",
                (works, anchors),
            )
            for kind in ("guide", "manuscript_page", "media", "webpage"):
                delete_resources(cur, [i for i, k in found if k == kind], kind)
            passages = [r[0] for r in unit.execute("SELECT passage_id FROM passage WHERE anchor_id = ANY(%s)",
                                                   (anchors,))]  # fmt: skip
            unit.execute("DELETE FROM match_template WHERE passage_id = ANY(%s)", (passages,))
            unit.execute("DELETE FROM passage WHERE passage_id = ANY(%s)", (passages,))
        gone = unit.execute("DELETE FROM website WHERE left(name, %s) = %s RETURNING website_id, domains", (n, p))
        unit.execute("UPDATE webpage SET website_id = NULL WHERE website_id = ANY(%s)", ([g[0] for g in gone or []],))
        rematch_webpages(unit, [d for _i, ds in gone or [] for d in ds or []])
        unit.execute(
            "DELETE FROM change_log WHERE entity_type IN ('webpage', 'website', 'manuscript', 'manuscript page', "
            f"'media', 'guide', 'passage') AND ({fixture_text('entity_key')} OR {fixture_text(OTHER_TEXT)})"
        )
        unit.execute(
            "DELETE FROM text_model_migration.problem WHERE domain = 'write' AND (left(unit, 10) = 'resources:' "
            f"OR left(unit, 6) = 'links:') AND ({fixture_text('unit')} OR {fixture_text(KEY_TEXT)})"
        )


def purge_lexicon_rows(entries_only=False):
    """Remove the fixture lexicons (`WPChar ...`) and their entries from Postgres, by key, in one transaction, with
    the entries' placements and chunks under a fixture dictionary node. `entries_only`: the lexicon rows stay (a
    dictionary node of a fixture work still names them: the order of a teardown is entries, the work, the lexicon)."""
    from text_model.repository.write_library import delete_unreferenced_chunks
    from text_model.repository.write_unit import write_unit

    n, p = len(PREFIX) + 1, PREFIX + " "
    with write_unit("test-purge:lexicon") as unit:
        lexicons = [r[0] for r in unit.execute("SELECT lexicon_id FROM lexicon WHERE left(name, %s) = %s", (n, p))]
        chunks = [r[0] for r in unit.execute(
            "SELECT pl.chunk_id FROM dictionary_node d JOIN placement pl USING (node_id) WHERE d.lexicon_id = ANY(%s)",
            (lexicons,))]  # fmt: skip
        unit.execute("DELETE FROM lexicon_entry WHERE lexicon_id = ANY(%s)", (lexicons,))
        unit.execute("DELETE FROM placement WHERE chunk_id = ANY(%s)", (chunks,))
        delete_unreferenced_chunks(unit, chunks)
        if not entries_only:
            unit.execute("DELETE FROM lexicon WHERE lexicon_id = ANY(%s)", (lexicons,))
            unit.execute(
                "DELETE FROM text_model_migration.id_map WHERE entity = 'lexicon' AND left(key, %s) = %s", (n, p)
            )
        unit.execute(
            "DELETE FROM change_log WHERE entity_type IN ('lexicon entry', 'lexicon') "
            f"AND ({fixture_text('entity_key')} OR {fixture_text(OTHER_TEXT)})"
        )
        unit.execute(
            "DELETE FROM text_model_migration.problem WHERE domain = 'write' AND left(unit, 8) = 'lexicon:' "
            f"AND ({fixture_text('unit')} OR {fixture_text(KEY_TEXT)})"
        )


def purge_vocabulary_rows():
    """Remove the fixture categories, terms, term translations, term schemes and linker terms from Postgres, by key,
    in one transaction: categories titled `WPChar ...` (by their own title or their term) and the categories under
    them, terms and translations named `WPChar ...`, schemes named `WPChar...`, linker terms with a `wpchar-` slug;
    their id-map keys, change-log and problem rows. Fixture works are purged before (a work in a fixture category, a
    node titled by a fixture term)."""
    from text_model.repository.write_unit import write_unit

    n, p = len(PREFIX) + 1, PREFIX + " "
    with write_unit("test-purge:vocabulary") as unit:
        cats = [r[0] for r in unit.execute(
            "WITH RECURSIVE c AS (SELECT k.category_id FROM category k LEFT JOIN term t ON t.term_id = k.term_id "
            "WHERE left(t.name, %(n)s) = %(p)s OR EXISTS (SELECT 1 FROM title x WHERE x.category_id = k.category_id "
            "AND left(x.title_text, %(n)s) = %(p)s) UNION SELECT k.category_id FROM category k JOIN c "
            "ON k.parent_id = c.category_id) SELECT category_id FROM c",
            {"n": n, "p": p})]  # fmt: skip
        unit.execute("DELETE FROM match_template WHERE category_id = ANY(%s)", (cats,))
        unit.execute("DELETE FROM title WHERE category_id = ANY(%s)", (cats,))
        unit.execute("DELETE FROM category WHERE category_id = ANY(%s)", (cats,))
        unit.execute("DELETE FROM text_model_migration.id_map WHERE entity = 'category' AND id = ANY(%s)", (cats,))
        terms = [r[0] for r in unit.execute("SELECT term_id FROM term WHERE left(name, %s) = %s", (n, p))]
        unit.execute("DELETE FROM title WHERE term_id = ANY(%s)", (terms,))
        unit.execute("DELETE FROM term WHERE term_id = ANY(%s)", (terms,))
        unit.execute("DELETE FROM title WHERE left(term_translation_name, %s) = %s", (n, p))
        unit.execute("DELETE FROM term_translation WHERE left(name, %s) = %s", (n, p))
        unit.execute("DELETE FROM term_scheme WHERE left(name, %s) = %s", (len(PREFIX), PREFIX))
        unit.execute("DELETE FROM title WHERE left(linker_term_slug, %s) = %s", (len(SLUG_PREFIX), SLUG_PREFIX))
        unit.execute("DELETE FROM linker_term WHERE left(slug, %s) = %s", (len(SLUG_PREFIX), SLUG_PREFIX))
        unit.execute(
            "DELETE FROM text_model_migration.id_map WHERE entity IN ('term', 'term_scheme') AND left(key, %s) = %s",
            (len(PREFIX), PREFIX),
        )
        unit.execute(
            "DELETE FROM change_log WHERE entity_type IN ('term', 'category', 'term scheme') "
            f"AND ({fixture_text('entity_key')} OR {fixture_text(OTHER_TEXT)})"
        )
        unit.execute(
            "DELETE FROM text_model_migration.problem WHERE domain = 'write' AND left(unit, 6) = 'works:' "
            f"AND ({fixture_text('unit')} OR {fixture_text(KEY_TEXT)})"
        )


def leftover_counts(cur) -> dict:
    """Counts of the fixture rows of these domains left in Postgres (0 everywhere after a clean run)."""
    host = "://" + SLUG_PREFIX
    n, p = len(PREFIX) + 1, PREFIX + " "
    slug = (len(SLUG_PREFIX), SLUG_PREFIX)
    out = {}
    for name, sql, params in (
        ("webpage", "SELECT count(*) FROM webpage WHERE strpos(url, %s) > 0", (host,)),
        ("media", "SELECT count(*) FROM media WHERE strpos(media_url, %s) > 0", (host,)),
        ("website", "SELECT count(*) FROM website WHERE left(name, %s) = %s", (n, p)),
        ("manuscript", "SELECT count(*) FROM manuscript WHERE left(slug, %s) = %s", slug),
        ("resource_target_as_written", "SELECT count(*) FROM resource_target WHERE left(unresolved_ref, %s) = %s",
         (n, p)),
        ("lexicon", "SELECT count(*) FROM lexicon WHERE left(name, %s) = %s", (n, p)),
        ("lexicon_entry", "SELECT count(*) FROM lexicon_entry e JOIN lexicon l USING (lexicon_id) "
         "WHERE left(l.name, %s) = %s", (n, p)),
        ("term", "SELECT count(*) FROM term WHERE left(name, %s) = %s", (n, p)),
        ("term_translation", "SELECT count(*) FROM term_translation WHERE left(name, %s) = %s", (n, p)),
        ("term_scheme", "SELECT count(*) FROM term_scheme WHERE left(name, %s) = %s", (len(PREFIX), PREFIX)),
        ("linker_term", "SELECT count(*) FROM linker_term WHERE left(slug, %s) = %s", slug),
        ("category", "SELECT count(*) FROM category k LEFT JOIN term t ON t.term_id = k.term_id "
         "WHERE left(t.name, %s) = %s OR EXISTS (SELECT 1 FROM title x WHERE x.category_id = k.category_id "
         "AND left(x.title_text, %s) = %s)", (n, p, n, p)),
        ("change_log_other", "SELECT count(*) FROM change_log WHERE entity_type NOT IN ('text', 'index', 'version', "
         f"'link', 'note') AND ({fixture_text('entity_key')} OR {fixture_text(OTHER_TEXT)})", None),
        ("problem", "SELECT count(*) FROM text_model_migration.problem WHERE domain = 'write' "
         f"AND ({fixture_text('unit')} OR {fixture_text(KEY_TEXT)})", None),
    ):  # fmt: skip
        cur.execute(sql, params)
        out[name] = cur.fetchone()[0]
    return out
