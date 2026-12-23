"""`resource_target.resource_kind`: a copy of `external_resource.kind`, so that the targets of one kind at a ref are read
from an index alone (schema-reference.md section 9).

A much cited verse has thousands of web page targets and a few of any other kind. The kind was known only after joining
each target to its resource, so every lookup of topics, manuscripts, media or guides read all of them.

* Indexes: `(chunk_id, resource_kind)` and `(anchor_id, resource_kind)` replace the foreign-key indexes on `chunk_id` and
  `anchor_id`, whose column they start with; partial, as each column is null in the rows whose target is the other.
  `(resource_kind, unresolved_ref text_pattern_ops)` replaces `resource_target_unres_pattern` (0024).
  `external_resource_kind` (0024) goes: it only served the join by kind, which no statement makes any more.
* The copy cannot differ from the resource's kind: deferred constraint triggers check it from both sides, as for the
  subtype tables and the linker terms (0003).

Not atomic: 14.3 million rows are filled in committed batches with a VACUUM between them (new row versions reuse the space
of the old ones), and indexes are built CONCURRENTLY, so reads go on throughout. Every step can be repeated: after a
failure, run the migration again.
"""

import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q

BATCH = 100_000  # ids per committed UPDATE
VACUUM_EVERY = 10  # batches

FILL = """
UPDATE resource_target rt SET resource_kind = er.kind FROM external_resource er
WHERE er.external_resource_id = rt.external_resource_id AND rt.resource_kind IS NULL
  AND rt.resource_target_id >= %s AND rt.resource_target_id < %s
"""


def fill(apps, schema_editor):
    with schema_editor.connection.cursor() as cur:
        cur.execute("SELECT min(resource_target_id), max(resource_target_id) FROM resource_target")
        first, last = cur.fetchone()
        if first is None:
            return
        for n, start in enumerate(range(first, last + 1, BATCH), 1):
            cur.execute(FILL, (start, start + BATCH))
            if n % VACUUM_EVERY == 0:
                cur.execute("VACUUM resource_target")
        cur.execute("VACUUM ANALYZE resource_target")


# SET NOT NULL finds the validated CHECK and does not scan the table under its exclusive lock.
SET_NOT_NULL = [
    "ALTER TABLE resource_target DROP CONSTRAINT IF EXISTS resource_target_resource_kind_filled",
    "ALTER TABLE resource_target ADD CONSTRAINT resource_target_resource_kind_filled "
    "CHECK (resource_kind IS NOT NULL) NOT VALID",
    "ALTER TABLE resource_target VALIDATE CONSTRAINT resource_target_resource_kind_filled",
    "ALTER TABLE resource_target ALTER COLUMN resource_kind SET NOT NULL",
    "ALTER TABLE resource_target DROP CONSTRAINT resource_target_resource_kind_filled",
]

TRIGGERS = """
CREATE OR REPLACE FUNCTION text_model_check_target_kind() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    actual text;
BEGIN
    SELECT kind INTO actual FROM external_resource WHERE external_resource_id = NEW.external_resource_id;
    IF FOUND AND actual IS DISTINCT FROM NEW.resource_kind THEN  -- a missing resource is reported by the foreign key
        RAISE EXCEPTION 'resource_target.resource_kind is % but external_resource % is of kind %',
            NEW.resource_kind, NEW.external_resource_id, actual USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END
$$;
CREATE OR REPLACE FUNCTION text_model_check_resource_kind_in_use() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM resource_target
               WHERE external_resource_id = NEW.external_resource_id AND resource_kind <> NEW.kind) THEN
        RAISE EXCEPTION 'external_resource % changed to kind % but has targets of another resource_kind',
            NEW.external_resource_id, NEW.kind USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END
$$;
DROP TRIGGER IF EXISTS resource_target_kind_check ON resource_target;
CREATE CONSTRAINT TRIGGER resource_target_kind_check
    AFTER INSERT OR UPDATE OF external_resource_id, resource_kind ON resource_target
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION text_model_check_target_kind();
DROP TRIGGER IF EXISTS external_resource_kind_in_use_check ON external_resource;
CREATE CONSTRAINT TRIGGER external_resource_kind_in_use_check
    AFTER UPDATE OF kind ON external_resource
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION text_model_check_resource_kind_in_use();
"""
DROP_TRIGGERS = """
DROP TRIGGER IF EXISTS external_resource_kind_in_use_check ON external_resource;
DROP TRIGGER IF EXISTS resource_target_kind_check ON resource_target;
DROP FUNCTION IF EXISTS text_model_check_resource_kind_in_use();
DROP FUNCTION IF EXISTS text_model_check_target_kind();
"""

NEW_INDEXES = {
    "resource_target_chunk_kind": "resource_target (chunk_id, resource_kind) WHERE chunk_id IS NOT NULL",
    "resource_target_anchor_kind": "resource_target (anchor_id, resource_kind) WHERE anchor_id IS NOT NULL",
    "resource_target_kind_unres": "resource_target (resource_kind, unresolved_ref text_pattern_ops) "
    "WHERE unresolved_ref IS NOT NULL",
}
OLD_INDEXES = {
    "resource_target_chunk_id_2efa897f": "resource_target (chunk_id)",
    "resource_target_anchor_id_4744dbbc": "resource_target (anchor_id)",
    "resource_target_unres_pattern": "resource_target (unresolved_ref text_pattern_ops) "
    "WHERE unresolved_ref IS NOT NULL",
    "external_resource_kind": "external_resource (kind, external_resource_id)",
}


def _drop(indexes):
    return [f"DROP INDEX CONCURRENTLY IF EXISTS {name}" for name in indexes]


def _create(indexes):
    # dropped first: a build that failed leaves an invalid index of the name
    return [
        statement
        for name, definition in indexes.items()
        for statement in (*_drop([name]), f"CREATE INDEX CONCURRENTLY {name} ON {definition}")
    ]


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("text_model", "0024_unresolved_target_pattern_and_kind_indexes"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql=[
                        "ALTER TABLE resource_target ADD COLUMN IF NOT EXISTS resource_kind text",
                        "COMMENT ON COLUMN resource_target.resource_kind IS "
                        "'copy of external_resource.kind, for the indexes; equal to it (deferred triggers)'",
                    ],
                    reverse_sql="ALTER TABLE resource_target DROP COLUMN IF EXISTS resource_kind",
                ),
                migrations.RunPython(fill, migrations.RunPython.noop),
                migrations.RunSQL(sql=SET_NOT_NULL, reverse_sql=migrations.RunSQL.noop),
                migrations.RunSQL(sql=TRIGGERS, reverse_sql=DROP_TRIGGERS),
                migrations.RunSQL(sql=_create(NEW_INDEXES), reverse_sql=_drop(NEW_INDEXES)),
                migrations.RunSQL(sql=_drop(OLD_INDEXES), reverse_sql=_create(OLD_INDEXES)),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="resourcetarget",
                    name="resource_kind",
                    field=models.TextField(
                        db_comment="copy of external_resource.kind, for the indexes; equal to it (deferred triggers)"
                    ),
                    preserve_default=False,
                ),
                migrations.AlterField(
                    model_name="resourcetarget",
                    name="chunk",
                    field=models.ForeignKey(
                        db_comment="exactly one of chunk, anchor, sheet or unresolved_ref",
                        db_index=False,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="resource_targets",
                        to="text_model.chunk",
                    ),
                ),
                migrations.AlterField(
                    model_name="resourcetarget",
                    name="anchor",
                    field=models.ForeignKey(
                        db_comment="exactly one of chunk, anchor, sheet or unresolved_ref",
                        db_index=False,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="resource_targets",
                        to="text_model.anchor",
                    ),
                ),
                migrations.RemoveIndex(model_name="externalresource", name="external_resource_kind"),
                migrations.RemoveIndex(model_name="resourcetarget", name="resource_target_unres_pattern"),
                migrations.AddIndex(
                    model_name="resourcetarget",
                    index=models.Index(
                        fields=["chunk", "resource_kind"],
                        name="resource_target_chunk_kind",
                        condition=Q(chunk__isnull=False),
                    ),
                ),
                migrations.AddIndex(
                    model_name="resourcetarget",
                    index=models.Index(
                        fields=["anchor", "resource_kind"],
                        name="resource_target_anchor_kind",
                        condition=Q(anchor__isnull=False),
                    ),
                ),
                migrations.AddIndex(
                    model_name="resourcetarget",
                    index=models.Index(
                        fields=["resource_kind", "unresolved_ref"],
                        name="resource_target_kind_unres",
                        opclasses=["text_ops", "text_pattern_ops"],
                        condition=Q(unresolved_ref__isnull=False),
                    ),
                ),
            ],
        ),
    ]
