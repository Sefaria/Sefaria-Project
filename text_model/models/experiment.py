"""Tables outside the model of complete-model.md, kept for read speed.

`chunk_edition_html` holds, for a CHUNK_EDITION, the HTML string that rendering its STRING rows and their markup
gives (with the dibbur hamatchil pair in force for the edition and the work): derived data, stored and checked
against its derivation (complete-model.md Decided 65). Text reads serve it (`text_model/repository/text_plain.py`,
setting `TEXT_RENDERED_CACHE`); every text write rewrites the rows of the cells it changes; `manage.py
check_rendered_text` compares every row with its rendering and `--repair` rewrites the rows that differ. It began as
an experiment holding MongoDB's strings (docs/text-data-model/reports/plain_string_read_experiment.md), which is why
the module and migration 0011 are named so.
"""

from django.db import models


class ChunkEditionHtml(models.Model):
    # Keyed like CHUNK_EDITION (chunk_id, edition_id): every text read starts from PLACEMENT rows (a node's address
    # range, or a structure in reading order), which give chunk ids; the edition ids are the request's. The read
    # probes chunk_edition by that key and this table by the same key. The composite foreign key to chunk_edition
    # (migration 0011; ON UPDATE CASCADE since 0021) drops a row with its chunk-edition and moves it when its
    # chunk-edition moves to another edition, so no loader or write fails on it.
    pk = models.CompositePrimaryKey("chunk_id", "edition_id")
    chunk_id = models.IntegerField()
    edition_id = models.IntegerField()
    html = models.TextField(db_comment="the rendered HTML of the chunk-edition (derived: Decided 65)")

    class Meta:
        db_table = "chunk_edition_html"
        db_table_comment = "derived: the rendered HTML string of each chunk-edition (Decided 65); check_rendered_text"
