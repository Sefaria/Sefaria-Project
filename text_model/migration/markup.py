"""Re-run the inline markup step alone: recompute each edition's dibbur hamatchil pair, then for every work in scope
re-read its versions from Mongo and rewrite its strings (STRING, STRING_STYLE, STRING_FOOTNOTE, STRING_MARKER),
reusing the chunk ids and top-level string ids, so nothing that points at chunks or strings breaks. Citation targets
are resolved again at the end (the marker rows are new).

Use it after a change to `text_model.markup` or to the edition review, without reloading works, structures or
editions: `load_text_model --domain markup [--titles ...]`.
"""

from __future__ import annotations

from text_model.migration import refnodes, texts
from text_model.migration.base import Context
from text_model.migration.dh_candidates import candidate_titles, dash_titles, load_candidate_indexes
from text_model.migration.works import scope_titles

DESCRIPTION = "inline markup re-run: dibbur hamatchil pairs, strings and markup rows, citation targets"
# rewritten on a rerun: VACUUM (ANALYZE) at the end of the run (text_model.migration)
REWRITTEN_TABLES = ["string", "string_style", "string_footnote", "string_marker", "chunk_edition"]
reconcile = texts.reconcile


def load(ctx: Context):
    if not texts.MARKUP_AVAILABLE:
        ctx.problem("markup_package_missing", "text_model.markup", None)
        return
    titles = scope_titles(ctx)
    ctx.run_units([("dh_candidates", None)], load_candidate_indexes, total=1, label="dh candidate indexes")
    ctx.options.extra["dh_candidate_titles"] = candidate_titles(ctx)
    ctx.options.extra["dh_dash_titles"] = dash_titles(ctx)
    ctx.run_units([("dh_pairs", None)], texts.load_dh_pairs, total=1, label="dh pairs")
    ctx.run_units(((f"work:{t}", t) for t in titles), texts.load_work_texts, total=len(titles), label="works")
    ctx.run_units([("citations", None)], refnodes.load_citations, total=1, label="citations")
    if not ctx.options.validate_only:
        ctx.reset_sequences(["string", "string_style", "string_footnote", "string_marker", "anchor"])
