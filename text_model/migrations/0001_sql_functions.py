"""SQL functions the text model's defaults and triggers use. No tables.

* text_model_new_object_id(): default for public_id columns (complete-model.md "Public ids", Decided item 22).
* text_model_check_subtype_kind(): deferred trigger body checking that a subtype row matches its base row's kind
  (NODE subtypes and NODE_LEVEL, EXTERNAL_RESOURCE subtypes, PERSON_TOPIC).
* text_model_check_match_template_terms() / text_model_check_linker_term_unused(): MATCH_TEMPLATE.term_slugs
  "checked by trigger against LINKER_TERM" (section 3), from both sides.

The link-uniqueness functions are SQL-language functions over LINK_END, so they are created with the tables (0003).
"""

from django.db import migrations

NEW_OBJECT_ID = r"""
CREATE OR REPLACE FUNCTION text_model_new_object_id() RETURNS text
LANGUAGE sql VOLATILE AS $$
    -- 24 hex characters shaped like a Mongo ObjectId: 8 hex of epoch seconds, then 16 random hex.
    -- Sorts by creation time (to the second), like the migrated ObjectIds.
    SELECT lpad(to_hex(floor(extract(epoch FROM clock_timestamp()))::bigint), 8, '0')
        || substr(md5(random()::text || clock_timestamp()::text), 1, 16)
$$;
"""

CHECK_SUBTYPE_KIND = r"""
CREATE OR REPLACE FUNCTION text_model_check_subtype_kind() RETURNS trigger
LANGUAGE plpgsql AS $$
-- TG_ARGV: [0] base table, [1] key column (same name in both tables), [2] kind column of the base table,
--          [3] allowed kinds as a text[] literal, e.g. '{jagged_array,derived}'.
DECLARE
    base_table text := TG_ARGV[0];
    key_column text := TG_ARGV[1];
    kind_column text := TG_ARGV[2];
    allowed text[] := TG_ARGV[3]::text[];
    key_value bigint;
    actual text;
    found_rows integer;
BEGIN
    EXECUTE format('SELECT ($1).%I::bigint', key_column) USING NEW INTO key_value;
    EXECUTE format('SELECT %I::text FROM %I WHERE %I = $1', kind_column, base_table, key_column)
        USING key_value INTO actual;
    GET DIAGNOSTICS found_rows = ROW_COUNT;
    IF found_rows = 0 THEN
        RETURN NULL;  -- the missing base row is reported by the foreign key
    END IF;
    IF actual IS NULL OR NOT (actual = ANY (allowed)) THEN
        RAISE EXCEPTION '%.% = % is a % row, but %.% is % (expected one of %)',
            TG_TABLE_NAME, key_column, key_value, TG_TABLE_NAME, base_table, kind_column,
            coalesce(actual, 'null'), allowed
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END
$$;
"""

MATCH_TEMPLATE_TERMS = r"""
CREATE OR REPLACE FUNCTION text_model_check_match_template_terms() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    missing text;
BEGIN
    SELECT s INTO missing
    FROM unnest(NEW.term_slugs) AS s
    WHERE s IS NULL OR NOT EXISTS (SELECT 1 FROM linker_term t WHERE t.slug = s)
    LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION 'match_template % term_slugs: % is not a linker_term slug',
            NEW.match_template_id, coalesce(missing, 'null')
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NULL;
END
$$;

CREATE OR REPLACE FUNCTION text_model_check_linker_term_unused() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    user_id integer;
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.slug = OLD.slug THEN
        RETURN NULL;
    END IF;
    IF EXISTS (SELECT 1 FROM linker_term WHERE slug = OLD.slug) THEN
        RETURN NULL;  -- re-inserted in the same transaction
    END IF;
    SELECT match_template_id INTO user_id FROM match_template WHERE OLD.slug = ANY (term_slugs) LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION 'linker_term % is still used by match_template %', OLD.slug, user_id
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NULL;
END
$$;
"""

DROP_ALL = """
DROP FUNCTION IF EXISTS text_model_check_linker_term_unused();
DROP FUNCTION IF EXISTS text_model_check_match_template_terms();
DROP FUNCTION IF EXISTS text_model_check_subtype_kind();
DROP FUNCTION IF EXISTS text_model_new_object_id();
"""


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.RunSQL(
            sql=[NEW_OBJECT_ID, CHECK_SUBTYPE_KIND, MATCH_TEMPLATE_TERMS],
            reverse_sql=DROP_ALL,
        ),
    ]
