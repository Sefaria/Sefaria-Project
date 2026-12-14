"""Check the stored rendering of text against its derivation (complete-model.md Decided 65): `chunk_edition_html`
holds, per chunk-edition, the HTML string that rendering its STRING rows and their markup gives (with the dibbur
hamatchil pair in force for the edition and the work). Text reads serve it; every text write rewrites the rows of
the cells it changes (`text_model/repository/write_text.py`).

    ./venv/bin/python manage.py check_rendered_text                       # read-only; the whole library
    ./venv/bin/python manage.py check_rendered_text --titles "Genesis,Berakhot"
    ./venv/bin/python manage.py check_rendered_text --shard 2/4           # the second quarter of the works
    ./venv/bin/python manage.py check_rendered_text --repair              # rewrites the rows that differ or are missing

Every chunk-edition of every work (or of `--titles`) is rendered from its pieces and compared with its row. A row
that differs is `rendered_text_differs`; a chunk-edition without a row is `rendered_text_missing` (reads render it
on the fly, so it costs speed, not content). Both are printed per work and recorded in `text_model_migration.problem`
(domain `text`, severity `error` / `warning`; the rows of an earlier check of the same works are replaced). Exit
status 3 when a row differs (after `--repair`: when any is left), 0 otherwise.

The whole library is 5.1 million chunk-editions: about 25 minutes in one process, so `--shard i/n` splits the works
(by work id modulo n) for n processes side by side.
"""

import json
import sys
import time

from django.core.management.base import BaseCommand, CommandError

CODES = {"differs": ("rendered_text_differs", "error"), "missing": ("rendered_text_missing", "warning")}


class Command(BaseCommand):
    help = "Compare chunk_edition_html (the stored rendering of each chunk-edition) with what rendering gives."

    def add_arguments(self, parser):
        parser.add_argument("--titles", default=None, help="comma-separated work titles (default: every work)")
        parser.add_argument("--shard", default=None, help="i/n: only the works whose id modulo n is i - 1")
        parser.add_argument("--repair", action="store_true", help="rewrite the rows that differ or are missing")
        parser.add_argument("--limit", type=int, default=20, help="works printed (default 20)")

    def handle(self, *args, **opts):
        from text_model.repository import library_docs, text_plain
        from text_model.repository.write_unit import connect

        reader = library_docs.Reader()
        if opts["titles"]:
            titles = [t.strip() for t in opts["titles"].split(",") if t.strip()]
            works = reader.fetch("SELECT work_id, title FROM work WHERE title = ANY(%s) ORDER BY work_id", (titles,))
        else:
            works = reader.fetch("SELECT work_id, title FROM work ORDER BY work_id")
        if opts["shard"]:
            try:
                i, n = (int(x) for x in opts["shard"].split("/"))
            except ValueError as error:
                raise CommandError("--shard takes i/n, for example 2/4") from error
            if not 1 <= i <= n:
                raise CommandError("--shard i/n needs 1 <= i <= n")
            works = [w for w in works if w[0] % n == i - 1]
        conn = connect()
        totals = {"chunk_editions": 0, "differs": 0, "missing": 0, "repaired": 0}
        found = []  # (title, {"differs": n, "missing": n, "examples": [...]})
        started = time.time()
        try:
            for n_done, (work_id, title) in enumerate(works, 1):
                count, diffs = text_plain.differences(reader, work_id)
                totals["chunk_editions"] += count
                if diffs:
                    kinds = {"differs": 0, "missing": 0}
                    for _c, _e, stored, _rendered in diffs:
                        kinds["missing" if stored is None else "differs"] += 1
                    totals["differs"] += kinds["differs"]
                    totals["missing"] += kinds["missing"]
                    examples = [
                        {"chunk_id": c, "edition_id": e, "stored": s if s is None else s[:200], "rendered": r[:200]}
                        for c, e, s, r in diffs[:3]
                    ]
                    found.append((title, {**kinds, "examples": examples}))
                    if opts["repair"]:
                        with conn.cursor() as cur:
                            text_plain.store(cur, [(c, e, r) for c, e, _s, r in diffs])
                        conn.commit()
                        totals["repaired"] += len(diffs)
                if n_done % 500 == 0:
                    self.stdout.write(f"{n_done:,}/{len(works):,} works, {time.time() - started:.0f}s, {totals}")
            left = found
            if opts["repair"] and found:
                left = []
                by_title = dict(works_by_title(works))
                for title, _what in found:
                    _count, diffs = text_plain.differences(reader, by_title[title])
                    if diffs:
                        kinds = {"differs": sum(1 for d in diffs if d[2] is not None)}
                        kinds["missing"] = len(diffs) - kinds["differs"]
                        left.append((title, {**kinds, "examples": []}))
            self._record(conn, [t for _id, t in works], left)
        finally:
            conn.close()
        for title, what in found[: opts["limit"]]:
            self.stdout.write(f"{title}: {what['differs']:,} differ, {what['missing']:,} missing")
        differs = sum(w["differs"] for _t, w in left)
        missing = sum(w["missing"] for _t, w in left)
        self.stdout.write(
            f"checked {totals['chunk_editions']:,} chunk-editions of {len(works):,} works in "
            f"{time.time() - started:.0f}s: {totals['differs']:,} differ, {totals['missing']:,} missing"
            + (
                f"; rewrote {totals['repaired']:,}; left: {differs:,} differ, {missing:,} missing"
                if opts["repair"]
                else ""
            )
        )
        if differs:
            sys.exit(3)

    def _record(self, conn, titles, found):
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM text_model_migration.problem WHERE domain = 'text' AND code = ANY(%s) AND key = ANY(%s)",
                ([code for code, _severity in CODES.values()], titles),
            )
            for title, what in found:
                for kind, (code, severity) in CODES.items():
                    if what[kind]:
                        cur.execute(
                            "INSERT INTO text_model_migration.problem (domain, unit, entity, key, code, severity, "
                            "detail) VALUES ('text', 'rendered_check', 'work', %s, %s, %s, %s)",
                            (
                                title,
                                code,
                                severity,
                                json.dumps({"count": what[kind], "examples": what["examples"]}, ensure_ascii=False),
                            ),
                        )
        conn.commit()


def works_by_title(works):
    return [(title, work_id) for work_id, title in works]
