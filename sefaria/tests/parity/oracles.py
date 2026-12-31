"""
Recompute oracles for the parity suites: decided differences that a field rule cannot recognise in the output (they
change which version is chosen, which segments exist, how a string renders, and they reach into hashed and compacted
values), proved by recomputing the failing case on Postgres with the decided behaviour switched back to MongoDB's.

A case that still differs after the field rules is recomputed with one oracle on, then with each pair, then with all
three; the first set that reproduces the snapshot exactly (after the same rules) is the set of rules that explain the
difference (logged like any rule, see expected_rules.log_rule_use). If no set reproduces it, the difference stands. Each oracle is test-only: it pushes
an override onto a hook of the Postgres repository that is empty in the application.

* `version_order_tie`: versions tying on priority in MongoDB's order (by their Mongo id, EDITION_WORK.public_id)
  instead of the decided order (complete-model.md 4.1 "Version order").
* `availability_stale_stored_state`: the version state read from MongoDB's stored `vstate` documents instead of
  computed from the text (complete-model.md section 7). Accepted because MongoDB's stored state is out of date with its
  own text, or counts empty placeholders and whitespace-only strings as positions; which of the two, per work, is in
  reports/availability_check.md (scripts/relational_text_model/check_availability.py).
* `expected_dash_dh_rendered_bold`: a dash-form dibbur hamatchil split in bucket D rendered as MongoDB stored it
  (`text - body`) instead of bold (owner ruling E, complete-model.md Decided 50; the round-trip check's named rule).
* `topics_decided_differences`: the same for the topics domain (topic_oracle.py lists the rules and their reasons).
* `links_decided_differences`: the decided differences of the links domain switched back link by link and field by
  field, each only where the Postgres value is exactly what the decision makes of MongoDB's (link_oracle.py lists the
  rules and their reasons; the counts per rule are logged with the case).
"""

from __future__ import annotations

import contextlib
import itertools

from sefaria.tests.parity.expected_rules import log_rule_use


@contextlib.contextmanager
def _tie_order():
    from text_model.repository.versions import mongo_tie_order

    with mongo_tie_order():
        yield


class _StoredState:
    """MongoDB's stored version state (read-only)."""

    @staticmethod
    def documents(query, projection):
        from sefaria.system.database import db

        return list(db.vstate.find(query or {}, projection))

    @staticmethod
    def toc_lookup():
        from sefaria.system.database import db

        out = {}
        for vs in db.vstate.find({}, {"title": 1, "first_section_ref": 1, "flags": 1}):
            if "title" in vs:
                out[vs["title"]] = {
                    "first_section_ref": vs.get("first_section_ref"),
                    "heComplete": bool(vs.get("flags", {}).get("heComplete", False)),
                    "enComplete": bool(vs.get("flags", {}).get("enComplete", False)),
                }
        return out


@contextlib.contextmanager
def _stored_state():
    from text_model.repository import availability

    availability.STATE_OVERRIDE.append(_StoredState())
    try:
        yield
    finally:
        availability.STATE_OVERRIDE.pop()


@contextlib.contextmanager
def _dash_as_stored():
    from text_model.migration.dh_candidates import source_html
    from text_model.repository import text_content

    text_content.RENDER_OVERRIDE.append(lambda parsed, rules: source_html(parsed, rules)[0])
    try:
        yield
    finally:
        text_content.RENDER_OVERRIDE.pop()


@contextlib.contextmanager
def _link_forms():
    from sefaria.tests.parity.link_oracle import mongo_forms

    with mongo_forms():
        yield


# the decided differences and data losses of the topics domain (sefaria/tests/parity/topic_oracle.py)
@contextlib.contextmanager
def _topic_forms():
    from sefaria.tests.parity.topic_oracle import mongo_forms

    with mongo_forms():
        yield


ORACLES = {
    # first: a topic case that fails is explained (or not) by this one alone, and its recomputes are the slowest
    "topics_decided_differences": _topic_forms,
    "version_order_tie": _tie_order,
    "availability_stale_stored_state": _stored_state,
    "expected_dash_dh_rendered_bold": _dash_as_stored,
    # the decided differences of the links domain, field by field (sefaria/tests/parity/link_oracle.py)
    "links_decided_differences": _link_forms,
}


@contextlib.contextmanager
def _active(names):
    with contextlib.ExitStack() as stack:
        for name in names:
            stack.enter_context(ORACLES[name]())
        yield


def explain(recompute, matches) -> list[str] | None:
    """The oracles that explain a difference, or None. `recompute()` computes the case again (from scratch: caches
    that depend on storage cleared); `matches(value)` applies the field rules and says whether it equals the
    snapshot."""
    from sefaria.model.text import Ref

    def run(names):
        Ref.clear_cache()
        with _active(names):
            return matches(recompute())

    names = list(ORACLES)
    # the smallest set first: an oracle can also undo a correct value (the dash-form oracle cannot tell a split dash
    # form from a bold dibbur hamatchil with a dash separator: both are stored alike), so they are not all switched on
    for size in range(1, len(names) + 1):
        for combo in itertools.combinations(names, size):
            if run(list(combo)):
                return list(combo)
    return None


def explain_and_log(suite, case, subject, recompute, matches, counts=None) -> bool:
    """explain(); when it succeeds, log the oracles used with the rule `counts` of the first comparison."""
    used = explain(recompute, matches)
    if used is None:
        return False
    logged = {**(counts or {}), **dict.fromkeys(used, 1)}
    if "links_decided_differences" in used:
        from sefaria.tests.parity.link_oracle import last_counts

        logged.update(last_counts())  # how many values each links rule accepted
    if "topics_decided_differences" in used:
        from sefaria.tests.parity.topic_oracle import last_counts as topic_counts

        logged.update(topic_counts())
    log_rule_use(suite, case, subject, logged)
    return True
