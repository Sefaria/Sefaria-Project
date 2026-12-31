"""Text availability, materialised (step 4, domain `availability`; complete-model.md section 7 and Decided 53).

`text_availability_node`: one row per jagged-array node with text, holding, in address order, every placed address of
the node and how many editions of each direction (ltr / rtl, the legacy en / he buckets) have a chunk-edition there.
It is what `VersionState` needs (per-segment counts per bucket), read with one row per node instead of aggregating
placements x chunk-editions on every read; schema-reference.md, "Availability", has the measurements behind the choice.

Created WITH NO DATA: reading it before `REFRESH MATERIALIZED VIEW text_availability_node` raises ("has not been
populated"), so a database whose text was loaded after this migration can never serve empty availability silently.
Run the refresh after every load of the `texts` domain (migration-runbook.md). The unique index allows
`REFRESH ... CONCURRENTLY`, which the write slice will run after text writes (or replace by a per-node recompute).
"""

from django.db import migrations

CREATE_SQL = """
CREATE MATERIALIZED VIEW text_availability_node AS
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
WITH NO DATA;
CREATE UNIQUE INDEX text_availability_node_node_id ON text_availability_node (node_id);
COMMENT ON MATERIALIZED VIEW text_availability_node IS
    'Derived (complete-model.md section 7): per jagged-array node, its placed addresses and the number of editions of '
    'each direction with text there. REFRESH after loading or writing text.';
"""

DROP_SQL = "DROP MATERIALIZED VIEW IF EXISTS text_availability_node;"


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0008_alt_entry_addresses_error_margin"),
    ]

    operations = [migrations.RunSQL(CREATE_SQL, DROP_SQL)]
