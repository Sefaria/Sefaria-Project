"""Reads the entity-relationship diagrams of docs/text-data-model/complete-model.md, so the schema tests stay tied to
the approved design rather than to a copy of it."""

import re
from dataclasses import dataclass, field
from pathlib import Path

DOC_PATH = Path(__file__).resolve().parents[2] / "docs" / "text-data-model" / "complete-model.md"

# Doc entities that are existing django_topics tables, and their real table names.
EXISTING_TABLES = {
    "TOPIC": "django_topics_topic",
    "TOPIC_POOL": "django_topics_topicpool",
    "TOPIC_POOL_MEMBER": "django_topics_topic_pools",
    "TOPIC_OF_THE_DAY": "django_topics_topicoftheday",
    "SEASONAL_TOPIC": "django_topics_seasonaltopic",
}
# Doc columns of existing tables that keep their existing names (Decided item 44).
COLUMN_ALIASES = {
    ("TOPIC_POOL", "pool_id"): "id",
    ("TOPIC_POOL_MEMBER", "pool_id"): "topicpool_id",
}
# Doc primary keys that differ from the existing table's key (the existing surrogate key is kept).
PRIMARY_KEY_EXCEPTIONS = {"TOPIC_POOL_MEMBER": ("id",)}

_ENTITY_START = re.compile(r"^\s*([A-Z][A-Z0-9_]*)\s*\{\s*$")
_ATTRIBUTE = re.compile(r'^\s*(\w+)\s+(\w+)(?:\s+((?:PK|FK|UK)(?:\s*,\s*(?:PK|FK|UK))*))?(?:\s+"([^"]*)")?\s*$')
_RELATIONSHIP = re.compile(r"^\s*([A-Z][A-Z0-9_]*)\s+\S+--\S+\s+([A-Z][A-Z0-9_]*)\s*:")
_CLASS = re.compile(r"^\s*class\s+([A-Z0-9_,]+)\s+(\w+)\s*$")


@dataclass
class DocColumn:
    name: str
    type: str
    keys: frozenset
    comment: str


@dataclass
class DocEntity:
    name: str
    columns: dict = field(default_factory=dict)
    classes: set = field(default_factory=set)

    @property
    def table(self) -> str:
        return EXISTING_TABLES.get(self.name, self.name.lower())

    def column_name(self, doc_column: str) -> str:
        return COLUMN_ALIASES.get((self.name, doc_column), doc_column)

    @property
    def primary_key(self) -> tuple:
        return tuple(c.name for c in self.columns.values() if "PK" in c.keys)


def mermaid_blocks(text: str) -> list[str]:
    return re.findall(r"```mermaid\n(.*?)```", text, flags=re.S)


def parse_doc(path: Path = DOC_PATH) -> tuple[dict, int]:
    """Return ({entity name: DocEntity}, number of Mermaid blocks). Attributes are the union over all diagrams."""
    text = path.read_text(encoding="utf-8")
    blocks = mermaid_blocks(text)
    entities: dict[str, DocEntity] = {}

    def entity(name):
        return entities.setdefault(name, DocEntity(name))

    for block in blocks:
        current = None
        for line in block.splitlines():
            if current is not None:
                if line.strip() == "}":
                    current = None
                    continue
                match = _ATTRIBUTE.match(line)
                if not match:
                    msg = f"unparsed attribute line in {current.name}: {line!r}"
                    raise ValueError(msg)
                col_type, col_name, keys, comment = match.groups()
                keys = frozenset(k.strip() for k in (keys or "").split(",") if k.strip())
                existing = current.columns.get(col_name)
                if existing:
                    keys = keys | existing.keys
                    comment = comment or existing.comment
                current.columns[col_name] = DocColumn(col_name, col_type, keys, comment or "")
                continue
            if match := _ENTITY_START.match(line):
                current = entity(match.group(1))
            elif match := _RELATIONSHIP.match(line):
                entity(match.group(1))
                entity(match.group(2))
            elif match := _CLASS.match(line):
                for name in match.group(1).split(","):
                    entity(name).classes.add(match.group(2))
    return entities, len(blocks)
