# Text model migration: runbook

How to run the Mongo -> Postgres loaders of the relational text model (`text_model/migration/`) locally, on a
cauldron and in production. The design is [`complete-model.md`](complete-model.md); the schema and the loader
decisions are in [`schema-reference.md`](schema-reference.md) (section "Loader decisions").

## Prerequisites

- The Sefaria code at the migration commit, with its normal settings: Mongo is read through
  `sefaria.system.database.db` (whatever `MONGO_HOST`/`MONGO_*` the environment's settings give). The loaders never
  write to Mongo: every collection is wrapped in a read-only proxy (only find, find_one, count_documents, distinct,
  aggregate without `$out`/`$merge`).
- A Postgres database for the `text_model` alias, configured by environment variables (`TEXT_MODEL_DB_NAME`,
  `TEXT_MODEL_DB_USER`, `TEXT_MODEL_DB_PASSWORD`, `TEXT_MODEL_DB_HOST`, `TEXT_MODEL_DB_PORT`;
  `TEXT_MODEL_DB_ENABLED=1` where `CI_RUN` or `COOLIFY` is set). No path or host is hard-coded.
- Disk: the full local load is 8.3 GB of Postgres data (20,000 webpages kept) (see "Durations" below; production is bigger). Memory stays
  bounded: collections are streamed; one work (all its versions) is in memory at a time.
- Input files, passed by option (defaults are the repo copies):
  - Edition identity is decided by rules in code (`text_model/migration/editions.py`, owner rulings of 2026-11-26);
    `text_model/migration/data/edition_groups_reviewed.txt` lists the multi-work groups reviewed on the local dump
    (a new multi-work group on another environment is reported as `edition_group_not_reviewed` and split per work).
    `--edition-decisions-csv <file>` (optional, no default) overrides the computed key per `version_id`.

## Build the schema

```bash
dropdb --if-exists sefaria_text_model && createdb sefaria_text_model      # or the environment's equivalent
./venv/bin/python manage.py migrate text_model --database=text_model
./venv/bin/python -m pytest text_model/tests -q                             # schema, constraints, loader unit tests
```

The loaders create their bookkeeping in a separate schema, `text_model_migration` (id maps, checkpoints, problems,
runs, sample state, edition dibbur hamatchil pairs); it is created on first run and never touches the model tables.

**Migration `0025` on a loaded database** (`resource_target.resource_kind`, a copy of `external_resource.kind`): it is not
atomic. It fills the 14.3 million rows in committed batches with a VACUUM after every tenth, then builds the indexes
`CONCURRENTLY`; reads go on, writes to the text model must be stopped (code older than the column cannot insert targets
after it). Run it before the code that reads the column. After an interruption run it again. The loaders write the column
themselves, so the run order below is unchanged.

## Run order

```bash
./venv/bin/python manage.py load_text_model --domain all          # works, structures, texts, refnodes, history, links
./venv/bin/python manage.py load_text_model --domain topics       # topics, before ref_topic_links
./venv/bin/python manage.py load_text_model --domain resources --sample 20000 --drop-after-batch   # local: keep 20,000 webpages
./venv/bin/python manage.py load_text_model --domain resources                                     # cauldron, production: all webpages
./venv/bin/python manage.py load_text_model --domain ref_topic_links
./venv/bin/python manage.py load_text_model --domain links          # link types, 5.2M links, passages, address aliases (part of `all`)
./venv/bin/python manage.py load_text_model --domain word_forms     # word forms for the dictionary lookup (/api/tm/words), after structures and texts
./venv/bin/python manage.py check_text_model_links --segments 300 --ranges 50 --report <file.md>   # links: Postgres vs Mongo
./venv/bin/python manage.py check_text_model_roundtrip --titles-file <titles> --report <file.md>
TEXT_STORAGE_BACKEND=postgres ./venv/bin/python manage.py refresh_text_availability   # the availability table and the stored version states (the loader's end-of-run step does both; Decided 57, 59)
TEXT_STORAGE_BACKEND=postgres ./venv/bin/python manage.py refresh_text_availability --check   # both against their derivation; exit code 3 on a difference
TEXT_STORAGE_BACKEND=postgres ./venv/bin/python manage.py refresh_text_availability --check     # stored vs recomputed: must print 0 differences
```

**Stored version states (migration 0015, Decided 57).** `work_availability_state` holds each work's VersionState
document computed from `text_availability_node`; reads take it whole (one row). `manage.py refresh_text_availability`
refreshes the view (unless `--no-view`) and rewrites the rows (`--titles` for some works; the whole library in about
60 s locally). The end of a `texts`, `markup` or `structures` run does it after the view (a child process with
`TEXT_STORAGE_BACKEND=postgres`; a failure is printed as `STORED STATES NOT REBUILT`). A work without a row is computed
on read (slower, same content); a stale row is served until the command runs again, so run `--check` after loading by
any other means (differences are listed and recorded as `availability_state_differs` problems, exit status 3).

**Availability must be rewritten after loading text.** `text_availability_node` is a table (migration 0019; a
materialised view before): the loader rewrites it at the end of any `texts`, `markup` or `structures` run, and
`manage.py refresh_text_availability` does the same by hand (about 10 s locally). An empty or stale table serves wrong
availability silently, so run `refresh_text_availability --check` after a load: it compares every row, and every
stored version state, with its derivation. `ANALYZE placement` after a load as well:
the two read indexes of migration 0010 are chosen by the planner from fresh statistics.

**The end of every run does both** (not after `--validate-only`; `text_model.migration.end_of_run_maintenance`): a rerun
deletes and rewrites rows, so each domain lists the tables it rewrites (`REWRITTEN_TABLES` in `texts`, `markup`,
`structures`, `refnodes`), and every one of them with at least 1,000 dead rows gets `VACUUM (ANALYZE)` on a separate
autocommit connection (printed as `end of run: VACUUM (ANALYZE) <table> (<n> dead rows) in <s>`); a run with `texts`,
`markup` or `structures` then refreshes `text_availability_node` (`CONCURRENTLY` once it has been populated) and
analyzes it. The manual refresh above is needed only after loading through something else. Before this step existed,
reruns had left 0.94M dead rows in `chunk_edition`, 0.46M in `placement` and 0.30M in `string_style` (2026-11-27;
cleared with `VACUUM (ANALYZE)`, see "Durations").

### Serving reads from Postgres (step 4)

`TEXT_STORAGE_BACKEND=postgres` serves the domains listed in `TEXT_STORAGE_POSTGRES_DOMAINS` (sefaria/settings.py:
`index`, `version`, `text`, `availability`, `links`, `topics` (with the external resources: webpages, websites,
manuscripts, media, guides, passages) and `lexicon`) from the `text_model` database; word forms (the old `WordForm`
class; WORD_FORM is loaded, domain `word_forms`, but only `/api/tm/words` reads it), notes, sheets and user history stay on MongoDB, and every write of a Postgres domain raises `PostgresWriteNotImplemented`. The parity
suites compare it with the MongoDB snapshots:

```bash
SEFARIA_TEXT_BACKEND=postgres ./venv/bin/pytest sefaria/model/tests/orm_read_parity_test.py -m parity -p no:randomly -q
SEFARIA_TEXT_BACKEND=postgres ./venv/bin/pytest sefaria/tests/parity/text_api_parity_test.py -m parity -p no:randomly -q
SEFARIA_TEXT_BACKEND=postgres ./venv/bin/pytest sefaria/tests/parity/ssr_parity_test.py -m parity -p no:randomly -q
SEFARIA_TEXT_BACKEND=postgres ./venv/bin/pytest sefaria/model/tests/orm_read_parity_library_test.py -m parity_library -p no:randomly -q
./venv/bin/python scripts/relational_text_model/check_availability.py --report docs/text-data-model/reports/availability_check.md
# links: stored expandedRefs vs the stated ranges (about 40 min), then the per-work link-count expectations the library
# fingerprints use (rule links_count_decided_differences); rerun both after a links reload
./venv/bin/python scripts/relational_text_model/links_expanded_refs_census.py --csv docs/text-data-model/reports/links_expanded_refs.csv --report docs/text-data-model/reports/links_expanded_refs.md
./venv/bin/python scripts/relational_text_model/link_count_expectations.py --census docs/text-data-model/reports/links_expanded_refs.csv --out sefaria/tests/parity/expected_link_counts.json
```

**Unreleased records** (`unreleased: True` on categories, books, versions, links and history; `sefaria/model/abstract.py`)
are not stored in Postgres. The loaders leave them out of every read (`migration/base.py`, `ReadOnlyCollection`), saving
one on Postgres is refused, and `sefaria/helper/release.py` answers an error there. So Postgres serves released content
only, also where `SHOW_UNRELEASED_CONTENT` is on. A copy loaded by code older than this rule may hold unreleased
records as public ones: check MongoDB for any, and reload if there are.

### Derived data for reads: check and rebuild (complete-model.md Decided 57, 59, 62, 65)

Stored derived data is kept by the write path and rewritten at the end of a load; each has a command that compares it
with its derivation. Run them after every load, and whenever a read looks wrong. All read the loaded database and
write only with `--repair` (and the problem log); exit status 3 means a stored row differs.

```bash
TEXT_STORAGE_BACKEND=postgres ./venv/bin/python manage.py refresh_text_availability --check   # node counts, version states
./venv/bin/python manage.py check_topic_stats                                                # topic counters and pools, 3 s
./venv/bin/python manage.py check_rendered_text                  # chunk_edition_html against rendering, 5 min
./venv/bin/python manage.py check_served_offsets                 # served char offsets against their conversion, 4 min
# rewrite what differs or is missing (what the end of a texts / markup / links / ref_topic_links run does):
./venv/bin/python manage.py check_rendered_text --repair [--titles "Genesis,Berakhot"] [--shard 2/4]
./venv/bin/python manage.py check_served_offsets --repair [--titles "Genesis"]
```

- `chunk_edition_html` (the rendered string of every chunk-edition) and the served offsets
  (`link_end_detail.html_*`, `resource_target.html_*`) are only read speed: a missing row is computed on read. A
  row that _differs_ is served as it is, so `differ` in either check must be 0.
- A reload of a work deletes its rendered rows (they cascade from CHUNK_EDITION); the end of the run rewrites them. If
  that step failed (the log says `NOT REBUILT`), run the `--repair` command it names.
- `TEXT_RENDERED_CACHE=0` makes text reads render every string from its pieces (the path the stored strings are
  checked against); it replaces the former `TEXT_PLAIN_STRINGS_EXPERIMENT`.
- Timings: `scripts/relational_text_model/round2_bench.py` (`run` on each store, `report`; `--statements` prints the
  statements of a call with their median time, `--profile` a cProfile).

### Writes on Postgres (step 4, writes; complete-model.md Decided 58)

With `TEXT_STORAGE_BACKEND=postgres`, saves and deletes of `Index`, `Version`, `TextChunk`, `VersionState` and
`History` (and the tracker and schema helpers built on them) write Postgres only; MongoDB is not written. Links are written too (Decided 61), and so are topics, topic links (intra-topic and ref-topic), topic link types and
topic data sources (Decided 62), and by the topic batch jobs and bulk set deletes (Decided 64).
External resources (webpages and websites, manuscripts and their pages, media, guides, passages), lexicons and their
entries, terms, term schemes, linker terms and categories are written too (Decided 63), also by `clean_webpages`
(Decided 64); `WordForm` stays on MongoDB.

**What is not written on Postgres** (complete-model.md Decided 64; every site in
`reports/direct_mongo_and_jobs.md`): `WordForm` and `ref_data` (page rank) stay in MongoDB, with notes, sheets, user
history and linker spans; `resize_text` and `make_leaderboard` refuse (`PostgresWriteNotImplemented` /
`UnsupportedQuery`); `LinkSet()` without a limit refuses (page it, or stream `links.iter_link_documents`);
`migrate_to_complex_structure` refuses an index with alternative structures or index offsets and a mapped range wider
than the segments of one section; a `History` record is not rewritten or deleted through the model. The one-off
scripts of `scripts/` that name MongoDB collections directly (61 files) are not ported and must not be run against a
Postgres deployment. The availability table and the stored version states are rewritten for the
touched works inside every text-writing transaction. Problems a write finds are in
`text_model_migration.problem` with `domain = 'write'`.

The write-path tests run on Postgres against the loaded library and clean up by key; they keep MongoDB read-only
(`sefaria/model/tests/write_path_backends.py`: writes of collections that stay in MongoDB go to an in-memory overlay,
any other Mongo write fails the test):

```bash
SEFARIA_TEXT_BACKEND=postgres ./venv/bin/pytest -p no:randomly \
    sefaria/model/tests/wp_index_lifecycle_test.py sefaria/model/tests/wp_text_writes_test.py \
    sefaria/model/tests/wp_version_lifecycle_test.py sefaria/model/tests/wp_revert_positions_test.py \
    sefaria/model/tests/wp_editor_roundtrip_test.py sefaria/helper/tests/wp_schema_helpers_test.py \
    reader/tests/wp_write_api_test.py \
    sefaria/model/tests/wp_resources_test.py sefaria/model/tests/wp_lexicon_test.py \
    sefaria/model/tests/wp_terms_categories_test.py \
    sefaria/model/tests/wp_jobs_test.py sefaria/helper/tests/wp_topic_jobs_test.py
TEXT_STORAGE_BACKEND=postgres ./venv/bin/python manage.py refresh_text_availability        # after a deferred run
TEXT_STORAGE_BACKEND=postgres ./venv/bin/python manage.py refresh_text_availability --check
```

Do not run `sefaria/tests/modtools_test.py` on Postgres: it creates and deletes test versions on the real Genesis and
Exodus, which would write the loaded library. The write tests on Postgres expect the reviewed differences marked
`EXPECTED DIFFERENCE` in their bodies (fresh version state, "None text" stored as edit, loader rules: content deeper
than its node, a string where a node's content belongs, empty placeholders and null priority not stored; for links:
`anchorText` not stored, an update to an existing pair refused; for topics: the counters are derived, so every topic
reads them and a topic save does not write them, a link type in use is not deleted, a deleted data source leaves its
links without one; for resources, lexicon, terms and categories: the differences listed in Decided 63, among them
derived lists and counts never stale, renames that follow by key, records that need what they name, and `rid`
not required of a lexicon entry). The topic tests (`sefaria/model/tests/wp_topics_test.py`,
`sefaria/helper/tests/wp_topic_helpers_test.py`; fixture slugs start with `wpchar-`) are marked `django_db`: the
`django_topics` tables of the default database are written in the test's transaction. The job tests (`sefaria/model/tests/wp_jobs_test.py`,
`sefaria/helper/tests/wp_topic_jobs_test.py`; Decided 64) are skipped on MongoDB (there the jobs write whole
collections); a job that rewrites a whole table (every sheet link, the links of a generator, `clean_webpages`) runs
inside a unit of work the test rolls back, so nothing of it is committed to the loaded library. After them
`./venv/bin/python manage.py check_topic_stats` must report 0 differences (TOPIC_STAT and the `library` / `sheets`
pools against the links; `--repair` rewrites the rows that differ). The Django-client tests of
`reader/tests/wp_write_api_test.py` run against the loaded library too: on Postgres `text_model/pytest_real_db.py`
keeps the `text_model` alias on the real database (no test copy) and lifts Django's per-test query ban on it.

Leftover fixture rows (a killed run) are removed by key with `write_path_backends.purge_postgres_prefix()` (works,
editions, history and change-log rows whose title starts with `WPChar `; topics, topic link types and topic data
sources whose slug starts with `wpchar-`, with their links: `purge_topic_rows`; fixture websites, webpages, manuscripts,
media, guides, passages, lexicons, terms, schemes, linker terms and categories:
`sefaria/model/tests/write_path_vocab_backends.py`); never by a reload. On Postgres pytest-django
creates no test copy of the `text_model` database (`text_model/pytest_real_db.py`).

The links oracle (`sefaria/tests/parity/link_oracle.py`) reads the loader's side tables
`text_model_migration.link_source` and `text_model_migration.problem`: keep them (do not drop `link_source` after a
load) wherever the parity suites run. `text_model_migration.link_ref` is not read by anything after the load. The topics oracle
(`sefaria/tests/parity/topic_oracle.py`, which also covers resources and lexicon) reads `text_model_migration.id_map`
(lexicon entry ids -> Mongo ids): keep it too.

`SEFARIA_PARITY_RULE_LOG=<file>` collects which expected-difference rules each case used (one JSON line per case).
A mismatching case writes the value it computed next to its snapshot (`<snapshot>.actual.json`, git-ignored) for
offline analysis. The library-wide fingerprints are rule-aware: each hash is recorded with the hash of the same value
under the rule that may explain a difference (blank version fields, empty placeholders, dash-form dibbur hamatchil,
a recount of the version state from the text), and index documents are stored whole; snapshots recorded before this
format must be re-recorded on MongoDB (`SEFARIA_PARITY_MODE=record ... -m parity_library`, about 7 minutes per shard
locally with a warm MongoDB cache).
The ORM suite depends on case order (the library's table-of-contents tree is built lazily by an earlier case), so a
split run must keep `ref.links` after `ref.legacy_text` in the same process.

**After migration 0008** (alternative-structure entries as written addresses, `work.has_error_margin`, Decided 52) run
`--domain works` and `--domain refnodes` once: the migration carries existing entries over with segment-level
addresses and leaves `has_error_margin` empty until the works loader fills it.

**A `structures` run always reruns `refnodes`.** The structures loader rewrites every node subtype row of each work in
scope, `reference_node` included, and only `refnodes` (which needs chunks, so it runs after `texts`) writes those back.
`load_text_model` therefore adds `refnodes` after `structures` (after `texts` when that runs too), clears the refnodes
checkpoints so `--resume` cannot skip it, and ends with a line `summary: structures rewrote the refnodes rows; refnodes
ran after it` (or `DID NOT RUN ... run --domain refnodes`, if it was interrupted). Nothing needs to be remembered.

`refnodes` also runs the unit `lengths_check` (stored node lengths against the placements, Decided 51); its problems
feed `scripts/relational_text_model/report_lengths_vs_text.py` (`reports/lengths_vs_text.md` / `.csv`).

| Domain            | What                                                                                                                                                                                                                 | Needs                                                            |
| ----------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| `works`           | term schemes, section names, terms, term translations, categories, works, work titles, work base texts                                                                                                               | -                                                                |
| `structures`      | structures, nodes and subtype tables, node levels, dictionary nodes, lexicons, lexicon entries with their chunks and placements, linker terms, match templates, ref-context mutations, `work.default_structure_id`   | works                                                            |
| `texts`           | editions (identity rules, `reports/edition_overrides.md` / `.csv`), edition_work, `lexicon.edition_id`, per-edition dibbur hamatchil pairs, chunks, placements, chunk_edition, strings and their markup rows         | structures                                                       |
| `refnodes`        | reference_node rows (alt-structure ranges), inline citation targets (and the anchors they need)                                                                                                                      | texts                                                            |
| `history`         | legacy text history (chunk_edition_history) and change_log                                                                                                                                                           | texts                                                            |
| `markup`          | re-run of the string/markup step alone (dibbur hamatchil pairs, strings, citation targets)                                                                                                                           | texts                                                            |
| `topics`          | topics and topic links (see the topics loader's own docs)                                                                                                                                                            | works                                                            |
| `resources`       | websites, webpages (all of `webpages` and `webpages_long_urls`), manuscripts and pages, media, notes, guides: `external_resource` + subtype + `resource_target` rows                                                 | works, structures, texts (refs resolve to chunks)                |
| `ref_topic_links` | ref-topic links (+ targets, descriptions, offsets converted to plain text), parasha anchors, `work_author`, `topic_stat`                                                                                             | the above, refnodes, topics                                      |
| `links`           | link types, links and ends (5.08M links, 10.15M ends), end details, anchors, passages (+ their match templates), address aliases, `term.anchor_id`; found-in edition recovery (`reports/found_in_recovery.md`)       | works, structures, texts                                         |
| `word_forms`      | word forms (`word_form`, with the chunks of their stored refs) and the entries each names (`word_form_lookup`, `is_primary`); decisions in schema-reference.md section 13, items 38-41; read only by `/api/tm/words` | structures (lexicon entries), texts (chunks); rerun after either |

Options: `--titles "A,B"` or `--titles-file` (a subset; alternative titles resolve), `--limit N`, `--batch-size`
(rows per COPY, default 50,000), `--log-every` (seconds between progress lines), `--report-dir` (default
`docs/text-data-model/reports`; `-` for none), `--no-markup` (strings keep their HTML in `raw_html`).

Every unit (one work, one lexicon, or one global step) is its own transaction and checkpoint. Progress lines go to
stdout (`<done>/<total> works, rows, rows/s, eta`) so they can be followed in pod logs.

## Durations (local full run, 2026-11-26)

Measured on the local dump (6,606 works, 11,772 versions, 5.19M links, 1.57M webpages), MacBook, local Postgres 14,
single process, fresh database built from the migrations:

| Step                                                                                                 |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         Minutes |
| ---------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------: |
| `works`                                                                                              |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             0.1 |
| `structures`                                                                                         |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             1.6 |
| `texts` (editions, dibbur hamatchil pairs, 6,606 works)                                              |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             8.0 |
| `refnodes`                                                                                           |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             0.6 |
| `history`                                                                                            |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           < 0.1 |
| `topics`                                                                                             |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             0.2 |
| `links` (ref resolution 5.0, links 8.4, dedupe 0.3)                                                  |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            14.1 |
| `ref_topic_links`                                                                                    |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             3.0 |
| `word_forms` (2026-12-10, separate run: 370,008 forms, 163,016 distinct refs resolved)               |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             0.8 |
| `resources` with `--sample 20000 --drop-after-batch` (webpages 11.6)                                 |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            12.9 |
| total                                                                                                |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        about 41 |
| rerun `works,structures` (+ `refnodes`, added automatically) over the loaded database, 2026-11-27    |                                                                                                                                                                                                                                                                                                                   34.9 (works 0.2, structures 17.2, refnodes 17.4; 1% client CPU, so the time was spent waiting on Postgres, probably autovacuum after migration 0007; a 2-work rerun took 0.4) |
| `VACUUM FULL ANALYZE` afterwards                                                                     |                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             3.3 |
| after migration 0008 (Decided 52): rerun `works` and `refnodes` over the loaded database, 2026-11-27 | 0.9 (works 0.1; refnodes 0.8: works 0.5, citations 0.2, lengths check 0.0; 53% client CPU). The 17-minute refnodes of the run above did not recur: there every unit, of any size and in both loaders, took about 0.9 s with the client idle, a fixed per-unit wait (commit latency or a lock held by another session; every foreign key into `node`, `structure`, `work` and `chunk` is indexed, and the units write by COPY). If it recurs, sample `pg_stat_activity.wait_event` while it runs |

Database size: 8.3 GB after VACUUM FULL (8.7 GB before), with 20,000 webpages kept; production keeps all 1.57M
webpages (12.0M webpage target rows measured in the full pass, 12.19M with the other kinds; the earlier 22.8M figure was an extrapolation from a sample and was too high), so plan considerably more there. A rerun over a loaded database leaves dead rows
(every string is deleted and rewritten): run `VACUUM FULL ANALYZE` before measuring size. Loader memory: one work's
versions at a time (about 1 GB resident at most).

## Resuming after a crash or a killed pod

```bash
./venv/bin/python manage.py load_text_model --domain texts,refnodes,history --resume
```

`--resume` skips every unit whose checkpoint is `done` and retries units that are `failed` or never ran. A unit
interrupted mid-way left nothing behind (its transaction was never committed). Without `--resume` every unit in
scope is reprocessed; that is safe too: ids are stable (id map; chunk ids by node and address, string ids by chunk
and edition), rows are replaced, so a rerun gives the same result.

## Reading the problem report

Each domain writes `docs/text-data-model/reports/load_<domain>.md`: Mongo vs Postgres counts per table, counters,
units by status (with failed units and their error), and problem codes ranked by count with examples. Every row
that could not be migrated cleanly is a row in `text_model_migration.problem` (domain, unit, entity, key, code,
severity, detail):

- `error`: data the loader could not map, or mapped by dropping something (e.g. `unknown_field`, `unknown_node_type`,
  `depth_mismatch`, `alt_ref_unresolved`, `unit_failed` with the traceback).
- `warning`: coerced or reproduced with a known loss (e.g. `coerced_bool`, `fallback_<reason>` for strings kept as
  `raw_html`, `edition_field_merged`).
- `info`: expected and decided cases, listed for completeness (e.g. `orphan_version`, `alt_start_only_leaf`).

New kinds of data on another environment show up as new codes (every mapping is a closed set: an unknown field,
node type, address type, flag or value is a problem, never a silent skip):

```sql
SELECT code, severity, count(*) FROM text_model_migration.problem WHERE domain = 'texts' GROUP BY 1, 2 ORDER BY 3 DESC;
SELECT unit, key, detail FROM text_model_migration.problem WHERE code = 'unit_failed';
```

**A failed unit cannot go unnoticed.** A unit (one work, one lexicon, a global step such as `dh_pairs`) that raises is
rolled back (it wrote none of its rows: whatever an earlier load left for it stays, stale), recorded as problem
`unit_failed` (severity `error`; every kind of exception, SQL errors and constraint violations included) with its
traceback, and its checkpoint is `failed`. The other units still run (one bad record must not waste a long run). At the end
the command prints a banner listing every failed unit (to stdout and stderr), each domain's report starts with a
`FAILED UNITS ... INCOMPLETE` block, and the exit status is:

| Exit | Meaning                                                                                                             |
| ---: | ------------------------------------------------------------------------------------------------------------------- |
|    0 | every unit ran (data problems are in `text_model_migration.problem`)                                                |
|    1 | the framework itself failed (the run is marked `framework_error`)                                                   |
|    3 | at least one unit failed (run status `units_failed`), or, with `--strict`, an `error`-severity problem was recorded |

Fix the cause, then `--resume`: done units are skipped, failed ones retried. `SELECT * FROM text_model_migration.checkpoint
WHERE status = 'failed'` lists what is still failed. A loader that handles a failure itself and goes on (the per-work
handler of `works`, `work_transform_failed`) also records `unit_failed` and counts.

## Checking without writing: `--validate-only`

`--validate-only` runs every transform and check, inserts the rows, forces the deferred constraints
(`SET CONSTRAINTS ALL IMMEDIATE`) and rolls the unit back: only the problem log and `validated` checkpoints are
written. Upstream domains must already be loaded (foreign keys need them).

## Huge collections: `--sample N --drop-after-batch`

For loaders of very large collections (webpages: 1.57M documents, about 12M target rows in a full pass locally) when disk is short:
every batch is transformed and inserted (so CHECKs, foreign keys and triggers see every row and every problem is
flagged), verified with `SET CONSTRAINTS ALL IMMEDIATE`, and then every row beyond the first N of the stream is
deleted again before the batch commits; counts (`seen`, `kept`, `dropped`) are kept per stream in
`text_model_migration.sample_state`, across resumed runs. A loader uses it as:

```python
with ctx.conn.cursor() as cur:
    ctx.sampler.verify_and_trim(cur, "webpage", batch_keys, delete_fn)  # delete_fn(cur, keys_to_drop)
```

Without `--sample` the call only verifies and counts.

## Rebuilding from scratch

```bash
dropdb sefaria_text_model && createdb sefaria_text_model
./venv/bin/python manage.py migrate text_model --database=text_model
./venv/bin/python manage.py load_text_model --domain all
```

`--truncate` empties a domain and everything downstream of it (DELETE, in one transaction) and clears their
checkpoints and problems; it never cascades into other loaders' tables: if, for example, links still point at
chunks, the truncate fails instead. `--reset-ids` with `--truncate` also forgets the domain's id maps. Dropping the
database is the simplest full rebuild.

## Links (`links`)

```bash
./venv/bin/python manage.py load_text_model --domain links                       # everything, about 16 min locally
./venv/bin/python manage.py load_text_model --domain links --titles "Pirkei Avot"  # links with an end in the works
./venv/bin/python manage.py load_text_model --domain links --validate-only --titles "Siddur Ashkenaz"
./venv/bin/python manage.py load_text_model --domain links --resume               # after a crash (same options)
```

Needs `works, structures, texts` (chunks and placements). `--batch-size` is the number of Mongo links (and of distinct
refs) per unit, default 50,000. Steps and why they are shaped so are in `schema-reference.md`, "Links loader decisions".

- **Time** (local, MacBook, 2026-11-25): resolving the 3.0M distinct refs 4.7 to 5.8 min (10,000 refs/s); loading the
  5.19M links 9.7 to 10.7 min (about 8,700 to 12,900 links/s); duplicate removal 0.3 min; small sets (passages, aliases,
  terms) 0.2 min; total 16 min (27 min once while another loader was running at load average 18). Peak memory 1.4 GB
  (id-map and placement caches). Database growth: `link` 529 MB, `link_end` 1,094 MB, `link_end_detail` 5 MB, `anchor`
  +62 MB; side tables `text_model_migration.link_ref` (the ref cache, 804 MB, unlogged; `DROP TABLE` it after the load) and
  `link_source` (401 MB, link id -> Mongo `_id`).
- **The link-uniqueness trigger** is switched off while the links load and on again at the end (`finally`). After a
  `kill -9` it stays off: `ALTER TABLE link_end ENABLE TRIGGER link_end_unique_targets;` (a resumed or any new run does it
  too). `SELECT * FROM text_model_duplicate_links()` must be empty after a load (the `dedupe` unit makes it so).
- **Reruns:** a run without `--resume` redoes everything in its scope (a full run empties the link tables with TRUNCATE;
  a subset run deletes the links with an end in the subset's works and loads them again; ids are new, nothing stores
  link ids). `--resume` continues after the last done unit of `refs:<n>` and `links:<n>` of a run with the same `--titles`.
- **Problems:** `link_end_unresolved` (a link with an end that resolves to no chunk or anchor: not loaded) is the one that
  needs a decision; the load report lists reasons and examples. `auto_coerced`, `self_link`, `duplicate_link_dropped`,
  `char_offsets_*`, `*_edition_not_found` are described in the decisions list. Ends whose char offsets could not be
  converted (`char_offsets_<status>`, `char_level_text_missing`) are written with `link_end_detail.offsets_not_converted`
  true and keep MongoDB's offsets (Decided 57; migration 0016 marked an existing load from the problem log).
- **Check:** `check_text_model_links` compares a random sample of refs with what `LinkSet(Ref(...))` returns from Mongo and
  lists differences by kind (read-only on both sides). Expected rule `char_offsets_converted_to_plain_text`: Mongo's `startChar`/`endChar` count HTML characters, Postgres
  counts `plain_text` characters, so one or both offsets may be smaller (10,280 of the 25,811 links with `charLevelData`
  differ this way); the checker counts them apart (`char_offsets_differ`) and reports `detail_mismatch` only for a real
  difference (other edition or unit, an offset that grew, a missing end). Results are in `reports/load_links.md`.
- **Anchors are shared** with `refnodes`, `resources` and `ref_topic_links`; every anchor writer takes the advisory lock
  `text_model_anchor_writer`, so the links loader can run at the same time as the resources loader in another process.

## External resources and ref-topic links (`resources`, `ref_topic_links`)

Both run after `works, structures, texts, refnodes` (refs resolve to chunks; run `topics` before `ref_topic_links`).
They share anchors with the links loader (which can run at the same time in another process): every anchor is created
under `pg_advisory_xact_lock(hashtext('text_model_anchor_writer'))`, as `refs.AnchorWriter` does.

Options specific to them: `--batch-docs N` (Mongo documents per unit; 4,000 / 3,000), `--only a,b` (resources:
`websites,manuscripts,manuscript_pages,media,guides,notes,webpages`; ref_topic_links:
`parasha_anchors,work_author,links,topic_stat`), `--max-db-gb N` (stop cleanly after the unit that passes the size),
`--vacuum-every N` (sample mode: VACUUM the churned tables every N webpage units; default 40), `--titles` (only
resources whose ref starts with one of the titles; Mongo-side prefilter) and `--limit N` (first N documents per
collection), `--validate-only` (everything runs, constraints are forced, nothing stays).

Webpages: 1.57 million documents (`webpages` + `webpages_long_urls`), 12 million refs locally. `--sample N
--drop-after-batch` (without `--sample`, N = 20,000) transforms, inserts and checks every batch against all constraints
and triggers, then deletes every webpage beyond the first N of the stream (`webpages` in `_id` order, then
`webpages_long_urls`), their targets, and the anchors that only they needed. The per-unit counters and the exact problem
counts (stored in the unit checkpoints) cover the full pass and are summed in the report ("Full pass vs kept sample").
A non-resumed sample run first empties the webpage set. Without `--sample` everything is kept (cauldron and
production). Duplicate URLs (`md5(url)` is unique: 1,209 documents locally) keep the newest `lastUpdated` and flag the
others (`webpage_duplicate_url`).

Resume: `--resume` skips the units that are done and starts the webpage, note and link streams after the last completed
unit (units are named after the last `_id` of their batch). Reruns replace rows by natural key (`md5(url)`,
`public_id`, the id maps) so they are safe; `--truncate` empties the domain (DELETE, never CASCADE).

Durations (local, 2026-11-25): resources without webpages 0.7 min; ref_topic_links 4.2 min; webpages: see
`reports/load_resources.md` (full pass with ref resolution).
