"""Reads of the book endpoints of `/api/tm/` (text_model/api/book.py; contract: docs/text-data-model/new-apis.md).

Rows only, never a Mongo-shaped state or link document:

* `sections_with_text`: for every jagged-array node of a work, the array positions that have text in some version
  (1 statement on `text_availability_node`, the stored per-node availability, Decided 57). It is what the old index
  answer's `content_counts` are computed from (through a whole `VersionState` document);
* `related_topics`: the topics most linked to the text of a work, counted in SQL (1 statement). The old answer builds
  every ref-topic link document of the book to count them.
"""

from __future__ import annotations

import re

from text_model.repository import text_content

_WORK_ID_SQL = "SELECT work_id FROM work WHERE title = %s"


def work_id_of(reader, title: str) -> int | None:
    """The work's id: 1 statement."""
    found = reader.fetch(_WORK_ID_SQL, (title,))
    return found[0][0] if found else None


_ADDRESSES_SQL = "SELECT node_id, addresses FROM text_availability_node WHERE node_id = ANY(%s)"


def sections_with_text(reader, work_id: int, only_path=None) -> dict:
    """{schema key path of a jagged-array node: sorted array positions (0-based tuples, one number per level of the
    node) that have text in at least one version}: 1 statement (the work's layout is kept per process). `only_path`
    limits the read to the node of that key path.

    A string stored where a section belongs (Decided 54: an address padded with 0) is not a segment and is left out.
    """
    layout = text_content.work_layout(reader, work_id)
    nodes = {node.node_id: node for node in layout.jagged_nodes() if only_path is None or node.path == only_path}
    out = {}
    if not nodes:
        return out
    for node_id, addresses in reader.fetch(_ADDRESSES_SQL, (list(nodes),)):
        node = nodes[node_id]
        if node.offsets:
            positions = [text_content.raw_indices(address, node.offsets) for address in addresses]
        else:
            positions = [tuple(number - 1 for number in address) for address in addresses]
        # the stored addresses are in order; a 0 (which pads a string placed above the segments) becomes -1 or is cut
        depth = node.depth
        out[node.path] = sorted(p for p in positions if p and len(p) == depth and min(p) >= 0)
    return out


# The ref-topic links whose target lies in the work: on one of its chunks, on an anchor (a range, a section or a
# node) of its canonical structure, or a ref of the work kept as written. Links that mark words inside a segment (the linker's mentions: `matched_text`) are
# not counted, as `Ref.topiclinkset()` leaves them out. A link counts its `user_votes`, 1 when it has none.
# The chunks and anchors are given as arrays so that `resource_target` is read through its indexes on them: joined, the
# planner chose a sequential scan of the 570,000 targets for a large work (the Zohar: 98 ms, 20 ms this way).
_RELATED_TOPICS_SQL = """
WITH hit AS (
    SELECT rt.external_resource_id FROM resource_target rt
    WHERE rt.chunk_id = ANY(ARRAY(SELECT chunk_id FROM chunk WHERE work_id = %(work)s))
      AND rt.resource_kind = 'ref_topic_link' AND rt.matched_text IS NULL
  UNION
    SELECT rt.external_resource_id FROM resource_target rt
    WHERE rt.anchor_id = ANY(ARRAY(SELECT anchor_id FROM anchor WHERE structure_id = %(structure)s))
      AND rt.resource_kind = 'ref_topic_link' AND rt.matched_text IS NULL
  UNION
    -- a target with no text when it was loaded is kept as the ref was written (1,203 links in the library)
    SELECT rt.external_resource_id FROM resource_target rt
    WHERE rt.resource_kind = 'ref_topic_link' AND rt.unresolved_ref LIKE %(prefix)s AND rt.unresolved_ref ~ %(pattern)s AND rt.matched_text IS NULL
), top AS (
    SELECT t.topic_id, t.slug, sum(coalesce(l.user_votes, 1)) AS votes, count(*) AS links
    FROM hit JOIN ref_topic_link l ON l.external_resource_id = hit.external_resource_id
    JOIN django_topics_topic t ON t.topic_id = l.topic_id
    WHERE t.slug NOT LIKE 'parashat-%%'
    GROUP BY t.topic_id, t.slug
    ORDER BY votes DESC, links DESC, t.slug
    LIMIT %(n)s
)
SELECT top.slug, top.votes, en.title_text, en.disambiguation, he.title_text, he.disambiguation
FROM top
LEFT JOIN LATERAL (SELECT title_text, disambiguation FROM topic_title tt
                   WHERE tt.topic_id = top.topic_id AND tt.language = 'en' AND tt.is_primary LIMIT 1) en ON TRUE
LEFT JOIN LATERAL (SELECT title_text, disambiguation FROM topic_title tt
                   WHERE tt.topic_id = top.topic_id AND tt.language = 'he' AND tt.is_primary LIMIT 1) he ON TRUE
ORDER BY top.votes DESC, top.links DESC, top.slug
"""


def related_topics(reader, work_id: int, title: str, n: int = 18) -> list:
    """The `n` topics with the most votes over the ref-topic links of the work's text, as
    [(slug, votes, English title, Hebrew title)]: 1 statement. A title a topic lacks is "". Equal votes: more links first, then by slug."""
    layout = text_content.work_layout(reader, work_id)
    params = {
        "work": work_id,
        "structure": layout.structure_id,
        "n": n,
        # a ref of this work: its title, then nothing, a node (", ...") or an address (" 3:4")
        "prefix": title.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%",
        "pattern": "^" + re.escape(title) + r"(,| [0-9]|$)",
    }
    rows = reader.fetch(_RELATED_TOPICS_SQL, params)

    def shown(text, disambiguation):
        # a topic's primary title as `Topic.get_primary_title` gives it: with its disambiguation in brackets
        return f"{text} ({disambiguation})" if text and disambiguation else text or ""

    return [(slug, float(votes), shown(en, en_d), shown(he, he_d)) for slug, votes, en, en_d, he, he_d in rows]
