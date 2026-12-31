"""Walk the Mongo schema of an index (the default structure) into a flat list of nodes, in tree (pre-)order.

Shared by the structures domain (which writes the NODE rows) and the texts domain (which places chunks under the
jagged-array nodes), so both agree on node keys, kinds and order without reading Postgres.

A node's id-map key is `<index title>|<path>`, where path is the `key`s from the root joined by `/` (a later sibling
with a duplicate key gets `#<n>` appended and is reported).
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Closed sets: node fields the loader knows, per kind. Anything else is reported as `unknown_field`.
COMMON_NODE_FIELDS = {
    "nodeType",
    "titles",
    "sharedTitle",
    "key",
    "default",
    "match_templates",
    "numeric_equivalent",
    "referenceable",
    "ref_resolver_context_mutations",
    "nodes",
}
JAGGED_ARRAY_FIELDS = COMMON_NODE_FIELDS | {
    "depth",
    "addressTypes",
    "sectionNames",
    "lengths",
    "checkFirst",
    "referenceableSections",
    "isSegmentLevelDiburHamatchil",
    "diburHamatchilRegexes",
    "toc_zoom",
    "index_offsets_by_depth",
}
DICTIONARY_FIELDS = COMMON_NODE_FIELDS | {"lexiconName", "firstWord", "lastWord", "headwordMap"}
SCHEMA_FIELDS = COMMON_NODE_FIELDS

KNOWN_ADDRESS_TYPES = {
    "Integer",
    "Talmud",
    "Folio",
    "Perek",
    "Pasuk",
    "Mishnah",
    "Volume",
    "Siman",
    "Halakhah",
    "Seif",
    "SeifKatan",
    "Section",
    "Aliyah",
    "Year",
    "Amud",
    "Dictionary",
}


@dataclass
class SchemaNodeInfo:
    path: str  # id-map path (keys joined by '/', duplicate-suffixed)
    key: str | None  # node_key as stored (duplicate-suffixed)
    content_key: str | None  # the key under which the version content lives (raw key)
    kind: str  # schema | jagged_array | dictionary
    raw: dict
    parent_path: str | None
    position: int  # among siblings
    order: int  # pre-order index in the structure (root = 0)
    depth_in_tree: int
    content_path: tuple = ()  # keys from the root's children down to this node (for reading version content)
    children: list = field(default_factory=list)
    duplicate_of: str | None = None


def node_kind(raw: dict) -> str | None:
    nt = raw.get("nodeType")
    if nt == "JaggedArrayNode":
        return "jagged_array"
    if nt == "DictionaryNode":
        return "dictionary"
    if nt == "SchemaNode" or (nt is None and "nodes" in raw):
        return "schema"
    return None


def walk_schema(title: str, schema: dict, problem=None) -> list[SchemaNodeInfo]:
    """Flatten `schema` (pre-order). `problem(code, key, detail)` receives unsupported shapes."""
    out: list[SchemaNodeInfo] = []

    def report(code, key, detail):
        if problem:
            problem(code, key, detail)

    def visit(raw, parent: SchemaNodeInfo | None, position, used_keys, depth_in_tree):
        kind = node_kind(raw)
        raw_key = raw.get("key")
        if kind is None:
            report(
                "unknown_node_type",
                f"{title}|{parent.path if parent else ''}",
                {"nodeType": raw.get("nodeType"), "key": raw_key},
            )
            return
        key = raw_key
        dup = None
        if key is not None and key in used_keys:
            n = 2
            while f"{key}#{n}" in used_keys:
                n += 1
            dup = key
            key = f"{key}#{n}"
            report("duplicate_sibling_key", f"{title}|{parent.path if parent else ''}", {"key": raw_key, "as": key})
        if key is not None:
            used_keys.add(key)
        if key is None and kind != "dictionary":  # a DictionaryNode has no key in Sefaria
            report("node_without_key", f"{title}|{parent.path if parent else ''}", {"position": position})
        if key is None:
            key = f"#pos{position}"
        path = key if parent is None else f"{parent.path}/{key}"
        content_path = () if parent is None else (*parent.content_path, raw_key)
        info = SchemaNodeInfo(
            path=path,
            key=key,
            content_key=raw_key,
            kind=kind,
            raw=raw,
            parent_path=parent.path if parent else None,
            position=position,
            order=len(out),
            depth_in_tree=depth_in_tree,
            content_path=content_path,
            duplicate_of=dup,
        )
        out.append(info)
        if parent is not None:
            parent.children.append(info)
        child_keys: set[str] = set()
        for i, child in enumerate(raw.get("nodes", []) or []):
            visit(child, info, i, child_keys, depth_in_tree + 1)

    visit(schema, None, 0, set(), 0)
    return out


def node_map_key(title: str, path: str) -> str:
    return f"{title}|{path}"


def alt_node_map_key(title: str, struct_name: str, positions: tuple) -> str:
    return f"{title}|@{struct_name}|{'/'.join(str(p) for p in positions)}"


def structure_map_key(title: str, name: str | None) -> str:
    return f"{title}|{'' if name is None else name}"
