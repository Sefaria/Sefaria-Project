"""Every table and column drawn in complete-model.md exists in the text_model database with the drawn name, a matching
type, the drawn primary key, and a unique index or foreign key wherever the diagram marks UK or FK."""

import pytest

from text_model.tests.doc_model import PRIMARY_KEY_EXCEPTIONS, parse_doc

DOC_ENTITIES, DOC_BLOCK_COUNT = parse_doc()

# Doc type -> accepted (information_schema data_type, udt_name) pairs.
TYPE_FAMILIES = {
    "int": {("integer", "int4"), ("bigint", "int8")},
    "bigint": {("bigint", "int8")},
    "string": {("text", "text"), ("character varying", "varchar")},
    "text": {("text", "text"), ("character varying", "varchar")},
    "bool": {("boolean", "bool")},
    "numeric": {("numeric", "numeric")},
    "jsonb": {("jsonb", "jsonb")},
    "int_array": {("ARRAY", "_int4")},
    "string_array": {("ARRAY", "_text")},
    "int8range": {("int8range", "int8range")},
    "timestamp": {("timestamp with time zone", "timestamptz")},
    "date": {("date", "date")},
}


def _entities(classes_excluded=()):
    return sorted((e for e in DOC_ENTITIES.values() if not (e.classes & set(classes_excluded))), key=lambda e: e.name)


def _skip_if_later(entity, applied_migrations):
    if "later" in entity.classes and "0005_later_phase" not in applied_migrations:
        pytest.skip("later-phase migration 0005 is not applied")


@pytest.fixture(scope="module")
def catalog(text_model_connection, applied_migrations):
    """Columns, primary keys, unique indexes and foreign keys of the public schema."""
    with text_model_connection.cursor() as cur:
        cur.execute(
            """
            SELECT table_name, column_name, data_type, udt_name
            FROM information_schema.columns
            WHERE table_schema = current_schema()
            """
        )
        columns = {(t, c): (dt, udt) for t, c, dt, udt in cur.fetchall()}
        cur.execute(
            """
            SELECT c.conrelid::regclass::text, array_agg(a.attname ORDER BY k.ord)
            FROM pg_constraint c
            CROSS JOIN LATERAL unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord)
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
            WHERE c.contype = 'p' AND c.connamespace = current_schema()::regnamespace
            GROUP BY c.oid, c.conrelid
            """
        )
        primary_keys = {table: tuple(cols) for table, cols in cur.fetchall()}
        cur.execute(
            """
            SELECT i.indrelid::regclass::text, pg_get_indexdef(i.indexrelid)
            FROM pg_index i
            JOIN pg_class t ON t.oid = i.indrelid
            WHERE i.indisunique AND t.relnamespace = current_schema()::regnamespace
            """
        )
        unique_indexes = {}
        for table, definition in cur.fetchall():
            unique_indexes.setdefault(table, []).append(definition)
        cur.execute(
            """
            SELECT c.conrelid::regclass::text, a.attname
            FROM pg_constraint c
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
            WHERE c.contype = 'f' AND c.connamespace = current_schema()::regnamespace
            """
        )
        foreign_keys = set(cur.fetchall())
    text_model_connection.rollback()
    return {"columns": columns, "primary_keys": primary_keys, "unique": unique_indexes, "foreign_keys": foreign_keys}


def test_doc_has_the_expected_diagrams():
    assert DOC_BLOCK_COUNT == 11
    assert len(DOC_ENTITIES) == 71  # TOPIC_EXTERNAL_LINK and TOPIC_LINK_TYPE_SCOPE became jsonb columns (2026-11-26)
    for entity in DOC_ENTITIES.values():
        assert entity.columns, f"{entity.name} is drawn without attributes anywhere"


@pytest.mark.parametrize("entity", _entities(), ids=lambda e: e.name)
def test_table_and_columns_exist(entity, catalog, applied_migrations):
    _skip_if_later(entity, applied_migrations)
    missing, wrong_type = [], []
    for doc_column in entity.columns.values():
        column = entity.column_name(doc_column.name)
        actual = catalog["columns"].get((entity.table, column))
        if actual is None:
            missing.append(column)
        elif actual not in TYPE_FAMILIES[doc_column.type]:
            wrong_type.append(f"{column}: doc {doc_column.type}, database {actual[0]}")
    assert not missing, f"{entity.table} lacks columns {missing}"
    assert not wrong_type, f"{entity.table} column types differ: {wrong_type}"


@pytest.mark.parametrize("entity", _entities(), ids=lambda e: e.name)
def test_primary_key(entity, catalog, applied_migrations):
    _skip_if_later(entity, applied_migrations)
    actual = catalog["primary_keys"].get(entity.table)
    assert actual, f"{entity.table} has no primary key"
    expected = PRIMARY_KEY_EXCEPTIONS.get(entity.name) or tuple(entity.column_name(c) for c in entity.primary_key)
    if expected:
        assert set(actual) == set(expected), f"{entity.table}: primary key {actual}, doc {expected}"


@pytest.mark.parametrize("entity", _entities(), ids=lambda e: e.name)
def test_unique_and_foreign_keys(entity, catalog, applied_migrations):
    _skip_if_later(entity, applied_migrations)
    for doc_column in entity.columns.values():
        column = entity.column_name(doc_column.name)
        if "UK" in doc_column.keys:
            definitions = catalog["unique"].get(entity.table, [])
            assert any(f"({column})" in d or f"md5({column})" in d for d in definitions), (
                f"{entity.table}.{column} is drawn UK but has no unique index of its own: {definitions}"
            )
        if "FK" in doc_column.keys:
            assert (entity.table, column) in catalog["foreign_keys"], f"{entity.table}.{column} is drawn FK"


def test_no_text_model_table_in_default_database_router():
    from text_model.router import TextModelRouter

    router = TextModelRouter()
    assert router.allow_migrate("default", "text_model") is False
    assert router.allow_migrate("text_model", "text_model") is True
    assert router.allow_migrate("text_model", "django_topics") is True
    assert router.allow_migrate("text_model", "auth") is False
    assert router.allow_migrate("default", "django_topics") is None
