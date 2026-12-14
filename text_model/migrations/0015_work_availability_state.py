"""The stored version state of each work (domain `availability`; complete-model.md Decided 57, measurements in
docs/text-data-model/reports/read_performance_round1.md).

`work_availability_state`: per work, the `content` and `first_section_ref` of its VersionState document as
VersionState's own code computes them from `text_availability_node` (derived data: the view is the definition, this
is its document form, so a read is one row instead of rebuilding the document: 6-60 ms per work on every request).
Written by `manage.py refresh_text_availability` after the view is refreshed (the end of every `texts`, `markup` or
`structures` load runs it); `--check` recomputes and flags every row that differs (`availability_state_differs`).
A work without a row is computed from the view on read, so a missing refresh degrades speed, not content; a stale row
is what the check finds. `content` is `json` (text): a whole document is what every reader takes, and reading `json`
is faster than producing text from `jsonb`.
"""

from django.db import migrations

CREATE_SQL = """
CREATE TABLE work_availability_state (
    work_id integer PRIMARY KEY REFERENCES work (work_id) ON DELETE CASCADE,
    content json NOT NULL,
    first_section_ref text,
    computed_at timestamptz NOT NULL
);
COMMENT ON TABLE work_availability_state IS
    'Derived (Decided 57): the VersionState content and first_section_ref of each work, computed from '
    'text_availability_node by VersionState''s own code. Rewritten by manage.py refresh_text_availability after the view '
    'is refreshed; checked against a recomputation by its --check.';
"""

DROP_SQL = "DROP TABLE IF EXISTS work_availability_state;"


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0014_lexicon_entry_headword_index"),
    ]

    operations = [migrations.RunSQL(CREATE_SQL, DROP_SQL)]
