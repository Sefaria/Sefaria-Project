"""`text_availability_node` becomes a table the write path maintains per node (complete-model.md Decided 59;
schema-reference.md section 9, "Availability").

It was a materialised view (migration 0009). A materialised view can only be refreshed whole: about 13 s on the local
library, paid inside every text write. The table holds the same rows under the same name and columns, so every reader
is unchanged; a write rewrites only the rows of the nodes of the works it touched
(text_model.repository.availability.rebuild_node_rows), a load rewrites all of them at the end of the run, and
`manage.py refresh_text_availability --check` compares the table with its derivation (stored, and checked against its
derivation, like the other derived data).

A row goes with its node (ON DELETE CASCADE). The reverse migration puts the materialised view back, populated.
"""

from django.db import migrations

DERIVATION_SQL = """
SELECT node_id,
       array_agg(address_numbers ORDER BY address_numbers) AS addresses,
       array_agg(ltr_editions ORDER BY address_numbers) AS ltr_editions,
       array_agg(rtl_editions ORDER BY address_numbers) AS rtl_editions
FROM (
    SELECT p.node_id, p.address_numbers,
           count(*) FILTER (WHERE e.direction = 'ltr')::integer AS ltr_editions,
           count(*) FILTER (WHERE e.direction = 'rtl')::integer AS rtl_editions
    FROM placement p
    JOIN jagged_array_node j ON j.node_id = p.node_id
    JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
    JOIN edition e ON e.edition_id = ce.edition_id
    GROUP BY p.node_id, p.address_numbers
) segments
GROUP BY node_id
"""

FORWARD_SQL = f"""
DROP MATERIALIZED VIEW text_availability_node;
CREATE TABLE text_availability_node (
    node_id integer PRIMARY KEY REFERENCES node (node_id) ON DELETE CASCADE,
    addresses integer[] NOT NULL,
    ltr_editions integer[] NOT NULL,
    rtl_editions integer[] NOT NULL
);
INSERT INTO text_availability_node (node_id, addresses, ltr_editions, rtl_editions) {DERIVATION_SQL};
COMMENT ON TABLE text_availability_node IS
    'Derived (complete-model.md section 7, Decided 59): per jagged-array node, its placed addresses and the number of '
    'editions of each direction with text there. Rewritten per node by every write that moves text; checked against '
    'its derivation by refresh_text_availability --check.';
"""

REVERSE_SQL = f"""
DROP TABLE text_availability_node;
CREATE MATERIALIZED VIEW text_availability_node AS {DERIVATION_SQL};
CREATE UNIQUE INDEX text_availability_node_node_id ON text_availability_node (node_id);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0018_resource_target_unresolved_index"),
    ]

    operations = [migrations.RunSQL(FORWARD_SQL, REVERSE_SQL)]
