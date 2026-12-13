"""Survey: alt structures whose leaves name the sections (or segments) of a schema node one-to-one."""

import django

django.setup()
import json
import re
from collections import Counter, defaultdict

import psycopg2
from pymongo import MongoClient

from sefaria.model import Ref
from sefaria.model.schema import JaggedArrayNode

db = MongoClient()["sefaria"]
pg = psycopg2.connect(dbname="sefaria_text_model").cursor()


def leaves(x, path=()):
    if x.get("nodeType") == "ArrayMapNode":
        yield path, x
        return
    for i, c in enumerate(x.get("nodes") or []):
        yield from leaves(c, (*path, i))


out = []
n_structs = 0
for idx in db.index.find({"alt_structs": {"$exists": True}}, {"title": 1, "alt_structs": 1}):
    for sname, root in idx["alt_structs"].items():
        n_structs += 1
        groups = defaultdict(list)  # node full title -> [(kind, section tuple)]
        node_objs = {}
        for pos, lf in leaves(root):
            if lf.get("depth") != 0:
                continue
            try:
                r = Ref(lf["wholeRef"])
            except Exception:
                continue
            node = r.index_node
            if not isinstance(node, JaggedArrayNode):
                continue
            node_objs[node.full_title()] = node
            depth = node.depth
            if r.is_range():
                s, e = r.starting_ref(), r.ending_ref()
                if depth >= 2 and s.sections[: depth - 1] == e.sections[: depth - 1] and len(s.sections) == depth:
                    sec = tuple(s.sections[: depth - 1])
                    groups[node.full_title()].append(
                        ("range_in_section" if s.sections[-1] == 1 else "partial_range", sec)
                    )
                else:
                    groups[node.full_title()].append(("multi_section_range", None))
                continue
            if depth >= 2 and len(r.sections) == depth - 1:
                groups[node.full_title()].append(("section", tuple(r.sections)))
            elif len(r.sections) == depth:
                sec = tuple(r.sections[:-1])
                if depth == 1:
                    groups[node.full_title()].append(("segment", tuple(r.sections)))
                else:
                    groups[node.full_title()].append(("first_segment" if r.sections[-1] == 1 else "other_segment", sec))
            else:
                groups[node.full_title()].append(("other", None))
        for node_title, items in groups.items():
            if len(items) < 10:
                continue
            kinds = Counter(k for k, _ in items)
            named = [s for k, s in items if k in ("section", "first_segment", "range_in_section", "segment")]
            if len(named) < 0.8 * len(items):
                continue
            node = node_objs[node_title]
            node_ref = node.ref()
            seg_refs = node_ref.all_segment_refs()
            if node.depth == 1:
                total_units = len(seg_refs)
                unit = "segments"
            else:
                total_units = len({tuple(r.sections[:-1]) for r in seg_refs})
                unit = "sections"
            distinct = len(set(named))
            per_unit = Counter(named)
            dup = sum(1 for v in per_unit.values() if v > 1)
            if distinct < 0.8 * total_units or dup > 0.1 * distinct:
                continue
            segs = len(seg_refs) if node.depth >= 2 else None
            n_links = db.links.count_documents({"refs": {"$regex": "^" + re.escape(node_title) + r" \d"}})
            n_topic = db.topic_links.count_documents({"ref": {"$regex": "^" + re.escape(node_title) + r" \d"}})
            out.append(
                {
                    "index": idx["title"],
                    "structure": sname,
                    "node": node_title,
                    "depth": node.depth,
                    "leaves": len(items),
                    "leaf_kinds": dict(kinds),
                    "distinct_units_named": distinct,
                    "unit": unit,
                    "units_in_node": total_units,
                    "segments_in_node": segs,
                    "units_named_twice": dup,
                    "links_numeric": n_links,
                    "topic_links_numeric": n_topic,
                }
            )
# how the loader stored the leaves: single-chunk ranges
pg.execute(
    """SELECT w.title, s.name, count(*), count(*) FILTER (WHERE r.start_chunk_id = r.end_chunk_id)
       FROM reference_node r JOIN node n USING (node_id) JOIN structure s USING (structure_id) JOIN work w USING (work_id)
       WHERE r.address_number IS NULL AND r.child_address_type IS NULL GROUP BY 1, 2"""
)
stored = {(t, s): (n, single) for t, s, n, single in pg.fetchall()}
for o in out:
    o["pg_leaves"], o["pg_single_chunk_ranges"] = stored.get((o["index"], o["structure"]), (None, None))
print(json.dumps({"structures_scanned": n_structs, "matches": out}, ensure_ascii=False))
