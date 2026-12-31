"""Char offsets the links loader could not convert are marked (complete-model.md Decided 57).

`link_end_detail.offsets_not_converted`: true when `start_offset` / `end_offset` are MongoDB's offsets into the
segment's HTML, kept as stored, instead of offsets into STRING.plain_text (Decided 46). The loader keeps the original
offsets when it cannot convert them (inside markup, past the end of the string, inside the dibbur hamatchil, the
chunk has no text in the named edition) and logs each in `text_model_migration.problem`; without a marker the read
path converted them a second time. The owner's ruling for the same case on topic links: keep the original data, marked,
so nothing is lost and it can be fixed later.

Existing rows are marked from the problem log (a targeted update; no links reload): each problem's key is the link's
MongoDB id (`text_model_migration.link_source`) and its detail names the end. Skipped where the loader's bookkeeping
schema does not exist (a database built before any links load).
"""

from django.db import migrations, models

MARK_FROM_PROBLEM_LOG = """
DO $$
BEGIN
    IF to_regclass('text_model_migration.problem') IS NOT NULL
       AND to_regclass('text_model_migration.link_source') IS NOT NULL THEN
        UPDATE link_end_detail d SET offsets_not_converted = true
        FROM text_model_migration.problem p
        JOIN text_model_migration.link_source s ON s.mongo_id = p.key
        JOIN link_end e ON e.link_id = s.link_id
        WHERE p.domain = 'links'
          AND p.code IN ('char_offsets_inside_markup', 'char_offsets_out_of_range', 'char_offsets_in_dibbur_hamatchil',
                         'char_offsets_in_footnote', 'char_offsets_mismatch', 'char_offsets_multi_string',
                         'char_offsets_bad_offsets', 'char_level_text_missing')
          AND e.position = (p.detail::json ->> 'end')::int
          AND d.link_end_id = e.link_end_id
          AND d.offset_unit = 'char';
    END IF;
END $$;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("text_model", "0015_work_availability_state"),
    ]

    operations = [
        migrations.AddField(
            model_name="linkenddetail",
            name="offsets_not_converted",
            field=models.BooleanField(
                default=False,
                db_default=False,
                db_comment="true: start/end_offset are MongoDB's HTML offsets, kept as stored because the loader "
                "could not convert them to plain-text offsets (problem log char_offsets_*, char_level_text_missing; "
                "Decided 57)",
            ),
        ),
        migrations.RunSQL(MARK_FROM_PROBLEM_LOG, migrations.RunSQL.noop),
    ]
