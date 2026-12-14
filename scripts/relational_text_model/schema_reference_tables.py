r"""Regenerate the per-table blocks of docs/text-data-model/schema-reference.md section 12 from the built database.

Each `#### \`table\` (ENTITY)` block keeps its heading and the lines before its column table (migration, comment);
everything from the column table to the next heading is rewritten from the Postgres catalog. Blocks of tables that
no longer exist are removed. Read-only on the database.

Usage (from the repo root):
    TEXT_MODEL_DB_NAME=sefaria_text_model ./venv/bin/python scripts/relational_text_model/schema_reference_tables.py
"""

import os
import re
import sys

import psycopg2

DOC = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "text-data-model", "schema-reference.md")


def table_block(cur, table):
    cur.execute(
        """SELECT a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull, a.attidentity,
                  pg_get_expr(d.adbin, d.adrelid), col_description(a.attrelid, a.attnum)
           FROM pg_attribute a LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
           WHERE a.attrelid = %s::regclass AND a.attnum > 0 AND NOT a.attisdropped ORDER BY a.attnum""",
        (table,),
    )
    lines = ["| Column | Type | Null | Default | Comment |", "|---|---|---|---|---|"]
    for name, typ, notnull, ident, default, comment in cur.fetchall():
        dflt = "`identity`" if ident else (f"`{default}`" if default else "")
        lines.append(f"| `{name}` | {typ} | {'not null' if notnull else 'null'} | {dflt} | {comment or ''} |")
    lines.append("")
    cur.execute(
        """SELECT conname, contype, pg_get_constraintdef(oid) FROM pg_constraint
           WHERE conrelid = %s::regclass ORDER BY contype, conname""",
        (table,),
    )
    cons = cur.fetchall()
    order = {"p": 0, "u": 1, "f": 2, "c": 3}
    constraint_index_names = set()
    for name, ctype, definition in sorted(cons, key=lambda c: (order.get(c[1], 9), c[0] if c[1] == "c" else c[2])):
        # one line (a CASE expression comes back over several lines, which would break the list item)
        definition = " ".join(definition.replace(" DEFERRABLE INITIALLY DEFERRED", "").split())
        if ctype == "p":
            lines.append(f"* Primary key: `{definition}`")
            constraint_index_names.add(name)
        elif ctype == "u":
            lines.append(f"* Unique `{name}`: `{definition}`")
            constraint_index_names.add(name)
        elif ctype == "f":
            lines.append(f"* FK: `{definition}`")
        elif ctype == "c":
            lines.append(f"* Check `{name}`: `{definition}`")
    cur.execute(
        "SELECT indexname, indexdef FROM pg_indexes WHERE tablename = %s AND schemaname = 'public' ORDER BY indexname",
        (table,),
    )
    for name, definition in cur.fetchall():
        if name in constraint_index_names:
            continue
        using = re.sub(r"^.* USING ", "", definition)
        kind = "Unique index" if definition.startswith("CREATE UNIQUE") else "Index"
        lines.append(f"* {kind} `{name}`: `{using}`")
    cur.execute(
        """SELECT tgname, pg_get_triggerdef(t.oid) FROM pg_trigger t WHERE tgrelid = %s::regclass AND NOT tgisinternal
           ORDER BY tgname""",
        (table,),
    )
    for name, definition in cur.fetchall():
        m = re.match(r"CREATE (?:CONSTRAINT )?TRIGGER (\S+) (.*?) ON .* EXECUTE FUNCTION (.*)$", definition)
        text = f"{m.group(1)} {m.group(2)} ... EXECUTE FUNCTION {m.group(3)}" if m else definition
        lines.append(f"* Trigger `{name}`: `{text}`")
    return lines


def main():
    conn = psycopg2.connect(dbname=os.environ.get("TEXT_MODEL_DB_NAME", "sefaria_text_model"))
    cur = conn.cursor()
    with open(DOC, encoding="utf-8") as f:
        text = f.read()
    start = text.index("## 12. Tables")
    end_match = re.search(r"\n## 13\.", text[start:])
    end = start + end_match.start() if end_match else len(text)
    section = text[start:end]
    parts = re.split(r"(?m)^(#### `[^`]+` \([A-Z_]+\)\n)", section)
    out = [parts[0]]
    for i in range(1, len(parts), 2):
        heading, body = parts[i], parts[i + 1]
        table = re.match(r"#### `([^`]+)`", heading).group(1)
        cur.execute("SELECT to_regclass(%s)", (table,))
        if cur.fetchone()[0] is None:
            print(f"removed block of dropped table {table}", file=sys.stderr)
            # keep any trailing sub-section heading that followed the block
            tail = re.search(r"(?m)^### .*", body)
            out.append(body[tail.start() :] if tail else "")
            continue
        pre = body.split("| Column |")[0]
        tail = re.search(r"(?m)^### .*", body)
        trailer = "\n" + body[tail.start() :] if tail else "\n"
        out.append(heading + pre + "\n".join(table_block(cur, table)) + "\n" + trailer)
    new_section = "".join(out)
    with open(DOC, "w", encoding="utf-8") as f:
        f.write(text[:start] + new_section + text[end:])


if __name__ == "__main__":
    main()
