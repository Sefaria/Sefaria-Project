# Plain-string read experiment: how much of the Postgres read gap is the string model?

Question (project owner): text reads through the existing classes are slower on Postgres than on MongoDB. In the new
model a segment string is stored as pieces (plain text, styles, footnotes, markers, a separate dibbur hamatchil) and
rendered back to HTML on every read. **How much of the gap is that?** Method: store the strings exactly as MongoDB
has them (one ready HTML string per segment per edition, no rendering) next to the model, keep everything else
(works, nodes, chunks, placements, editions) relational, and measure the same reads three ways.

Measured 2026-11-27, 17:03-18:12 local time, on the MacBook (10 cores, local Postgres 14 and MongoDB). Other agents
were working on the same machine: 1-minute load 4-6.5 in rounds 1-2, 2.4-3.3 in rounds 3-5, never fully idle. The
driver waited up to 2 minutes for load < 3.5 with no active Postgres session before each process and recorded the
load before and after. Medians below pool 5 rounds (5 processes per mode) of 15 warm calls each, 75 samples per cell.
"Verified" means it was run; "inferred" is marked as such.

## Bottom line

- **Rendering and the piece tables explain most of the gap on text reads, but not all of it, and not the endpoint
  gap.** With plain strings, `TextChunk` reads drop to 0.5-1.0 ms for a section (Mongo 0.3-0.5 ms) and whole books
  drop by 3-10x (Genesis 21.6 → 6.4 ms, Berakhot in English 98 → 10 ms; Mongo 1.3 and 2.9 ms).
- **What remains at `TextChunk` level** is a fixed per-read cost of about 0.5 ms (2 statements: version documents
  plus cells, Python dict/array assembly), and for whole books, the placement scan plus shaping 1,500-2,700 rows into
  a jagged array (3-7 ms), where Mongo returns one ready document.
- **At endpoint level the strings are a minority of the gap.** v3 `Genesis.1` (Reader Next): Mongo 21 ms, Postgres 66
  ms, plain 54 ms. v3 `Berakhot.2a` (Mobile): 6.0 / 21.2 / 19.0 ms. The largest remaining item is **`VersionState`**
  (availability), rebuilt from `text_availability_node` on every request: 5.5-13.5 ms per document on Postgres
  against 0.5-0.85 ms on Mongo, which reads one stored document. A request builds one or two of them.
- **A plan problem found on the way**: on a large node (Mishnah Berurah, 17k placements) the planner misestimates the
  address range and starts a parallel worker: +2 ms on a 0.2 ms read. `max_parallel_workers_per_gather = 0` on the
  face's connection removes it (0.18 ms).
- **Storage.** The side table for the whole library is 2.90 GiB (heap 2.47 GiB, TOAST 0.30 GiB, primary key
  0.13 GiB). STRING plus the markup tables occupy 9.8 GiB on disk now (bloated by reloads; about 4.5 GiB live,
  estimated). MongoDB's `texts` is 3.36 GiB of BSON, 1.61 GiB on disk (compressed).

## What was built

All of it is separable: migrating `text_model` back to 0010 drops the table, and the flag is off by default.
(Migration `0012`, added later by another agent, now depends on 0011. Removing the experiment means making 0012
depend on 0010 first.)

| File                                                                         | What                                                                                                                                                          |
| ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `text_model/models/experiment.py`, `text_model/models/__init__.py` (+1 line) | model `ChunkEditionHtml` → table `chunk_edition_html(chunk_id, edition_id, html)`                                                                             |
| `text_model/migrations/0011_chunk_edition_html_experiment.py`                | creates it; composite FK to `chunk_edition (chunk_id, edition_id) ON DELETE CASCADE`                                                                          |
| `text_model/repository/text_plain.py`                                        | read path: face level (`node_html`, `structure_html`) and repository level (`section_*`, `structure_*`, see below)                                            |
| `text_model/repository/versions.py` (+6 lines)                               | the face hook: `SliceLoader._load` and `version_chapter` call `text_plain` instead of `node_cells` + `render_node_rows` when the flag is on                   |
| `sefaria/settings.py` (+3 lines)                                             | `TEXT_PLAIN_STRINGS_EXPERIMENT` from the environment variable of that name, default off                                                                       |
| `scripts/relational_text_model/plain_string_fill.py`                         | `fill` (MongoDB → side table) and `verify`                                                                                                                    |
| `scripts/relational_text_model/plain_string_bench.py`                        | `run --mode mongo                                                                                                                                             | pg  | pg_plain [--no-parallel]`and`report` |
| `text_model/tests/text_plain_test.py`                                        | flag off by default; the face switches only with the flag; the side table answers Genesis 1 the same as the pieces (3 ways); rows go with their chunk-edition |

**Key choice: `(chunk_id, edition_id)`, the key of CHUNK_EDITION.** Every text read starts from PLACEMENT, either a
node's address range (`placement_node_address`) or a structure in reading order (`placement_structure_ordinal`), and
gets chunk ids from it. The editions are the request's. The read is therefore one index range scan on placement and
one primary-key probe per (placement, edition) into the side table: the same probe it makes into `chunk_edition`
today, so the side table replaces that join instead of adding one. Verified by `EXPLAIN`: nested loop, range scan on
`placement_node_address`, `chunk_edition_html_pkey` probe. A key on `(node_id, address, edition_id)` would avoid the
placement join but duplicate placement's addressing and break when an edition's chunk moves. Measured, the probe is
not the cost (a chapter in one edition: 0.20 ms in total).

**The face hook** is the only place text enters the old classes on Postgres: `TextsCollection._project_rows` hands
each version document a lazy `chapter` built by `SliceLoader` (a ref's sections) or `version_chapter` (a whole
version). Both took `{(node_id, edition_id): [(address, html)]}` from `render_node_rows`; with the flag on they take
the same dict from one statement on the side table. `TextChunk`, `Version.chapter`, `TextRequestAdapter`, the v1
`TextFamily` all read through it. One place is not switched: `TextRequestAdapter._format_text` still applies
`text_content.apply_linker_spans` on Postgres (dash-form re-basing). On MongoDB strings its guard makes it fall back to
MongoDB's own method (inferred from its code). The flag-on parity run below passed with it in place.

**Fill (verified).** Whole library: 6,606 works, **5,124,078 rows = every row of `chunk_edition`** (0 chunk-editions
without a row, 0 MongoDB strings without a chunk-edition), 570 s in one process at `nice 10`, with a 0.2 s pause per
50,000 rows. It reads MongoDB through the loaders' read-only proxy and reuses the loader's own mapping by importing it
(`walk_schema`, `content_at`, `walk_ja`, `offset_for`, `SECTION_STRING_PAD`, the loader's id map for node ids,
`edition_work.public_id` for the edition, versions in `_id` order with the last one winning, as the loader does).
2,936 whitespace-only strings were skipped, as the loader skips them. During the run, another agent reloaded nine works
and the cascade dropped their rows. Those works were refilled. Keter Malkhut needed the loader's new rule for a string
that sits where a section belongs (address padded with 0 to the node's depth), which was then added to the fill. The
final count is again 5,124,078 of 5,124,078.

**Verification (verified, after the last refill):** for each benchmark work every string the loader keeps from
MongoDB was looked up the way the read path finds it (placement by node and address → side table by edition) and
compared byte for byte (UTF-8):

| Work                                         | MongoDB strings kept | rows found | identical | missing | different | chunk-editions without a row |
| -------------------------------------------- | -------------------: | ---------: | --------: | ------: | --------: | ---------------------------: |
| Genesis                                      |               47,972 |     47,972 |    47,972 |       0 |         0 |                            0 |
| Berakhot                                     |               16,896 |     16,896 |    16,896 |       0 |         0 |                            0 |
| Rashi on Genesis                             |               12,399 |     12,399 |    12,399 |       0 |         0 |                            0 |
| Zohar                                        |               62,724 |     62,724 |    62,724 |       0 |         0 |                            0 |
| Shulchan Arukh, Orach Chayim                 |               13,419 |     13,419 |    13,419 |       0 |         0 |                            0 |
| Mishnah Berurah                              |               18,452 |     18,452 |    18,452 |       0 |         0 |                            0 |
| Tosafot on Berakhot                          |                  701 |        701 |       701 |       0 |         0 |                            0 |
| Kaf HaChayim on Shulchan Arukh, Orach Chayim |               30,020 |     30,020 |    30,020 |       0 |         0 |                            0 |

**Same output (verified).** In every benchmark process the result of each case was hashed:

- `TextChunk.text` hashes are **identical in all three modes**, MongoDB included, for all 9 cases.
- Endpoint responses are identical between Postgres and plain Postgres. Both differ from MongoDB by the parity suites'
  known expected differences.
- Repository-level results are identical across pieces+render, pieces+render in 1 statement, and plain.

**With the flag off nothing changes (verified):**

- `text_api_parity_test`: 519 passed on Postgres; 518 passed and 1 failed on MongoDB. The failure is
  `links:/api/links/Pesach Haggadah, Kadesh 1?with_text=1` (links domain, MongoDB backend: no code of this experiment
  runs there). It passed when rerun alone.
- `orm_read_parity_test`: 1,192 passed on Postgres and on MongoDB.
- With the flag on, `text_api_parity_test` on Postgres also passes: 519 of 519.

## Measurements

Modes: **Mongo** (`TEXT_STORAGE_BACKEND=mongo`), **PG** (Postgres, strings rendered from their pieces), **PG
plain** (Postgres, `TEXT_PLAIN_STRINGS_EXPERIMENT=1`), and "plain, no parallel" (also `SET
max_parallel_workers_per_gather = 0` on the face's connection). One process per mode; the store is selected by
`TEXT_STORAGE_BACKEND` before `django.setup()`. The Postgres columns ran Postgres statements and no MongoDB text
commands (verified by the counters).

How each column was measured:

- "cold" is the first call of the case in a fresh process: process caches empty, database caches not flushed. After
  one unrelated warm-up read (Exodus 3), so that global lazy state (table of contents, terms) is not charged to the
  first case.
- Statements and rows are those of one warm call. For Postgres, rows include the version documents, which are read
  once per work. For MongoDB the counters show commands and documents.
- Database time: Postgres is `Reader.fetch` plus Django's connections, wall time including psycopg2 decoding. MongoDB
  is the driver's command duration, which does not include BSON decoding.
- Endpoints are called with Django's test client (full middleware stack, no HTTP server).

### TextChunk level: `TextChunk(Ref, direction, vtitle).text` (merged: `merge_versions=True`)

Warm median ms (min-max over 75 calls) · cold median · statements · rows

| Case                                         | Mongo                         | PG pieces+render                    | PG plain                                       | PG plain, no parallel |
| -------------------------------------------- | ----------------------------- | ----------------------------------- | ---------------------------------------------- | --------------------- |
| verse (Genesis 1:1)                          | 0.38 (0.28-6.3) · 1.2 · 1 · 1 | 1.60 (1.36-3.1) · 11.4 · 6 · 153    | 0.96 (0.82-1.2) · 3.7 · 2 · 87                 | 0.99                  |
| chapter, primary (Genesis 1)                 | 0.30 (0.27-2.2) · 0.4 · 1 · 1 | 1.55 (1.19-3.6) · 1.8 · 6 · 153     | 0.94 (0.83-1.2) · 1.2 · 2 · 87                 | 0.90                  |
| chapter, merged (Genesis 1, 12 rtl versions) | 0.80 (0.60-26) · 2.4 · 1 · 12 | 7.22 (4.0-18) · 4.9 · 6 · 655       | 1.85 (1.64-6.4) · 2.1 · 2 · 337                | 1.97                  |
| Berakhot 2a                                  | 0.33 (0.28-4.8) · 0.5 · 1 · 1 | 1.00 (0.74-3.3) · 1.1 · 6 · 44      | 0.57 (0.47-0.9) · 0.9 · 2 · 26                 | 0.59                  |
| Rashi on Genesis 1                           | 0.46 (0.31-15) · 1.0 · 1 · 1  | 1.48 (1.26-5.6) · 1.7 · 6 · 127     | 0.74 (0.67-1.8) · 0.9 · 2 · 70                 | 0.80                  |
| Mishnah Berurah 1                            | 0.36 (0.25-2.4) · 1.0 · 1 · 1 | 0.98 (0.84-3.6) · 1.4 · 6 · 52      | 2.65 (2.31-4.8) · 3.3 · 2 · 32 (parallel plan) | **0.62**              |
| Zohar, Lech Lecha 1                          | 1.67 (0.88-3.5) · 9.1 · 1 · 1 | 0.73 (0.57-2.0) · 0.9 · 6 · 22      | 0.47 (0.44-0.7) · 0.7 · 2 · 18                 | 0.48                  |
| whole Genesis, one edition                   | 1.30 (1.07-4.3) · 1.8 · 1 · 1 | 21.6 (19.7-350) · 22.4 · 13 · 4,003 | 6.36 (5.0-11.6) · 9.1 · 2 · 1,589              | 7.11                  |
| whole Berakhot, English, one edition         | 2.90 (2.0-24) · 4.0 · 1 · 1   | 98.3 (80-404) · 354 · 12 · 28,088   | 9.95 (8.9-19.4) · 13.5 · 2 · 2,752             | 10.04                 |

### Endpoint level (Django test client)

Warm median ms (min-max) · cold median · statements (+ MongoDB commands) · rows/documents

| Endpoint                                                                                    | Mongo                             | PG pieces+render                       | PG plain                             | PG plain, no parallel |
| ------------------------------------------------------------------------------------------- | --------------------------------- | -------------------------------------- | ------------------------------------ | --------------------- |
| `/api/texts/Genesis.1?context=1&commentary=0&stripItags=1` (v1, Mobile)                     | 15.9 (9.3-48) · 38.7 · 7m · 104   | 31.3 (28.5-100) · 117 · 31 · 3,311     | 21.1 (16.3-50) · 23.8 · 16 · 1,792   | 18.7                  |
| `/api/v3/texts/Genesis.1` (Reader Next)                                                     | 21.2 (17.9-307) · 26.1 · 71m · 58 | 65.7 (51-365) · 65.6 · 30+62m · 3,261  | 54.0 (39-73) · 54.6 · 19+62m · 1,742 | 44.5                  |
| `/api/v3/texts/Rashi_on_Genesis.1` (Reader Next)                                            | 28.3 (22.7-65) · 43.0 · 118m · 56 | 75.7 (64-100) · 90.2 · 21+110m · 1,212 | 72.7 (59-404) · 98.3 · 17+110m · 564 | 67.8                  |
| `/api/v3/texts/Berakhot.2a?version=translation&return_format=strip_only_footnotes` (Mobile) | 6.0 (4.4-29) · 16.5 · 5m · 13     | 21.2 (19.4-35) · 29.5 · 19 · 546       | 19.0 (17.2-31) · 32.5 · 11 · 167     | 22.3                  |

Reader Next parameters: `version=primary&version=translation&fill_in_missing_segments=1&return_format=wrap_all_entities`.
The 62-118 MongoDB commands in the Reader Next rows are `MarkedUpTextChunk` loads (one per segment and version, for
`wrap_all_entities`). They are on MongoDB in every mode and are part of every column.

### Repository level: the store alone (no model classes)

Mongo: `db.texts.find(query, Ref.part_projection())` materialised by pymongo (what a `Version` load sends). Postgres:
the `text_plain` functions, which return `{(node, edition): [(address, html)]}`; edition rules and targets are
resolved outside the timing. Postgres numbers are from the PG processes; the PG plain processes measured the same
within noise.

Warm median ms · statements · rows

| Case                          |    Mongo find | pieces+render (face today) | pieces+render, 1 statement |                        plain | plain, aggregated in SQL |
| ----------------------------- | ------------: | -------------------------: | -------------------------: | ---------------------------: | -----------------------: |
| verse                         |  0.50 · 1 · 1 |               0.97 · 6 · 4 |               0.49 · 2 · 2 |                 0.12 · 1 · 1 |                          |
| chapter, primary              |  0.26 · 1 · 1 |              0.86 · 6 · 98 |              0.73 · 2 · 32 |                0.20 · 1 · 31 |             0.21 · 1 · 1 |
| chapter, merged (12 editions) | 0.45 · 1 · 12 |             3.44 · 6 · 611 |             2.56 · 2 · 293 |               0.83 · 1 · 281 |            0.97 · 1 · 11 |
| Berakhot 2a                   |          0.32 |                       0.83 |                       0.53 |                         0.14 |                     0.15 |
| Rashi on Genesis 1            |          0.35 |                       1.07 |                       0.92 |                         0.27 |                          |
| Mishnah Berurah 1             |          0.34 |                       0.68 |                       0.56 | 2.37 (no parallel: **0.18**) | 2.22 (no parallel: 0.27) |
| Zohar section                 |          0.24 |                       0.41 |                       0.36 |                         0.10 |                     0.12 |
| whole Genesis                 |  0.87 · 1 · 1 |         18.98 · 13 · 3,948 |                            |             3.47 · 1 · 1,533 |                          |
| whole Berakhot, English       |  2.68 · 1 · 1 |         93.7 · 12 · 28,077 |                            |             6.93 · 1 · 2,740 |                          |

Whole Berakhot in English, pieces, one warm run split by statement (verified):

| Part                                   | Time                                            |
| -------------------------------------- | ----------------------------------------------- |
| cells                                  | 4.4 ms, 2,740 rows                              |
| strings                                | 6.5 ms                                          |
| `string_style` (3 batches)             | 21.6 ms, 22,596 rows                            |
| `string_marker` and `string_footnote`  | 4.6 and 3.8 ms, 0 rows (6 batched index probes) |
| SQL total                              | about 41 ms                                     |
| rendering and piece assembly in Python | about 37 ms                                     |
| **total**                              | **77.7 ms**                                     |

### Python breakdown (cProfile; inflates Python time)

TextChunk level, profiled ms:

| Case             | Mode  | total | PG SQL | render | piece assembly | array assembly | rest (classes) |
| ---------------- | ----- | ----: | -----: | -----: | -------------: | -------------: | -------------: |
| chapter, primary | PG    |   2.2 |    0.9 |    0.1 |            0.1 |            0.1 |            1.0 |
| chapter, primary | plain |   1.9 |    0.6 |      0 |              0 |            0.1 |            1.2 |
| chapter, merged  | PG    |  18.4 |   15.0 |    0.4 |            0.9 |            0.5 |            1.7 |
| chapter, merged  | plain |   7.9 |    4.7 |      0 |              0 |            1.0 |            2.2 |
| whole Genesis    | PG    |  28.7 |   15.3 |    2.9 |            3.9 |            2.8 |            3.8 |
| whole Genesis    | plain |  15.4 |    8.5 |      0 |              0 |            3.3 |            3.6 |
| whole Berakhot   | PG    |   499 |    105 |     92 |            304 |            4.9 |           (-7) |
| whole Berakhot   | plain |  21.6 |   12.0 |      0 |              0 |            5.6 |            4.1 |

Endpoint level, profiled ms:

| Endpoint        | Mode  | total | PG SQL | Mongo | render | piece assembly | array assembly | rest |
| --------------- | ----- | ----: | -----: | ----: | -----: | -------------: | -------------: | ---: |
| v1 Genesis.1    | PG    |    97 |     52 |     0 |    1.9 |            5.2 |           10.6 | 27.5 |
| v1 Genesis.1    | plain |    52 |     27 |     0 |      0 |              0 |            7.0 | 18.0 |
| v3 Genesis.1 RN | PG    |   141 |     61 |  18.5 |    1.4 |            3.9 |           11.3 | 45.2 |
| v3 Genesis.1 RN | plain |   106 |     28 |  24.1 |      0 |              0 |           11.3 | 42.3 |
| v3 Berakhot.2a  | PG    |  55.5 |   15.4 |     0 |    1.2 |            0.5 |            4.9 | 33.6 |
| v3 Berakhot.2a  | plain |  51.3 |   11.6 |     0 |      0 |              0 |            4.8 | 34.9 |

The categories:

- "Array assembly" is `build_jagged` + `raw_indices` + grouping.
- "Rest" is everything else: the model classes, `Ref`, `VersionState`, JSON, the middleware.
- The whole-Berakhot pieces row is distorted by the profiler: 22,596 style rows become dataclass instances and every
  call is instrumented. The unprofiled split is in the per-statement table above.

**Where the endpoint "rest" goes (profiled, then timed without the profiler).** In plain mode `postgres_state_content`
(`sefaria/model/version_state.py`), which rebuilds a `VersionState` document from `text_availability_node`, is about
85% of the v3 `Berakhot.2a` request. Its parts are `count_array`, `JaggedArray.__add__` / `depth_sum`, and 28k
`raw_indices` calls. MongoDB loads the stored document. Timed directly (median of 15):

|                                                  | Mongo |    PG | PG plain |
| ------------------------------------------------ | ----: | ----: | -------: |
| `VersionState("Genesis")`                        |  0.49 |  5.53 |     5.48 |
| `VersionState("Berakhot")`                       |  0.55 | 10.35 |     9.82 |
| `VersionState("Rashi on Genesis")`               |  0.85 | 13.55 |    13.48 |
| `TextRequestAdapter` Genesis 1, Reader Next      |  18.7 |  53.7 |     43.5 |
| `TextRequestAdapter` Genesis 1, `default` format |   6.6 |  27.9 |     16.3 |
| `TextRequestAdapter` Berakhot 2a, Mobile         |   4.1 |  17.3 |     15.5 |
| `Ref("Genesis 1").all_segment_refs()`            |  0.45 |  2.13 |          |

## Reading the table

**How much of the gap is rendering?** Gap means Postgres minus MongoDB, at the same level.

- **Single sections through `TextChunk`:** about half. A chapter goes from 1.55 to 0.94 ms against Mongo's 0.30. Most
  of what disappears is 4 statements: the strings, then styles, markers and footnotes. The Python rendering itself is
  0.1 ms there.
- **Merged chapter (12 editions):** about 85%: 7.2 → 1.9 ms against 0.8.
- **Whole books:** 75-90%: Genesis 21.6 → 6.4 against 1.3; Berakhot 98 → 10 against 2.9. Here both the markup tables
  (22k style rows for Berakhot) and the rendering itself are large.
- **Endpoints:** 15-35% of the gap. v1 `Genesis.1`: 10 of the 15 ms gap. v3 `Genesis.1` Reader Next: 12 of 45. v3
  `Rashi.1`: 3 of 47. v3 `Berakhot.2a`: 2 of 15.

**What explains the rest?**

1. **`VersionState` rebuilt on every request** (availability domain): 5-13 ms per document against under 1 ms. It is
   the largest single item in the endpoint gap, with or without plain strings. It is not a text-read problem. The
   options are to store the computed document per work, or to compute only what the request needs (verified
   numbers; the fix is not tried here because no caches were to be added).
2. **Fixed per-read overhead of the face:** 2 statements where MongoDB sends 1 command. Version documents for every
   version of the work are rebuilt from `edition_work` + `edition` + `work`: 56 rows for Genesis, on every
   `VersionSet`. Then come PgDoc / SliceLoader objects and dict grouping. About 0.5-0.6 ms per `TextChunk` read
   (plain `TextChunk` 0.9 ms against a 0.2 ms repository read).
3. **Array assembly** for whole books: 1,500-2,700 rows grouped, address-converted and nested by `build_jagged` take
   3-5 ms (profiled). MongoDB returns the nested array already built.
4. **A parallel plan on small reads of big nodes** (Mishnah Berurah, Kaf HaChayim). The planner estimates about 1,200
   placements for a section range in a 17k-placement node and launches a parallel worker: +2 ms. `SET
max_parallel_workers_per_gather = 0` for the face's connection fixes it (MB 1: 2.37 → 0.18 ms, repository level)
   and changes nothing measurable elsewhere. Better statistics on `placement.address_numbers`, or a per-node range
   estimate, would be the other way.
5. **Statement-level improvements tried on the pieces path:**
   - 1 statement (cells + string + styles/markers/footnotes as `json_agg` in correlated subqueries) instead of 6:
     chapter 0.86 → 0.73 ms, merged chapter 3.44 → 2.56, verse 0.97 → 0.49, Rashi 1.07 → 0.92. That is a
     0.1-0.9 ms gain, still 3-4x the plain read.
   - Server-side aggregation in address order (`array_agg ... ORDER BY ordinal`, one row per edition) does not help
     the plain path: 0.20 vs 0.21 ms for a chapter, 0.83 vs 0.97 for 12 editions. Row count is not the cost at these
     sizes.
   - Fetching only the requested editions is already what the face does.
6. **Cold reads:** first-in-process calls are dominated by process-level lazy state, in both stores, not by the
   database. Plain removes the worst Postgres cold cases: whole Berakhot 354 → 13.5 ms cold, v1 `Genesis.1` 117 →
   24 ms.

**The floor for a read that bypasses the old classes** (repository level, plain, warm):

- A segment or a section in one edition: 0.10-0.27 ms, faster than MongoDB's `find` with `$slice` (0.24-0.50 ms)
  because only the requested segments travel.
- 12 editions of a chapter: 0.83 ms against 0.45.
- A whole book: 3.5 ms (Genesis) and 6.9 ms (Berakhot) against 0.9 and 2.7. There Postgres ships 1,500-2,700 rows
  and MongoDB one document.

With pieces and rendering, the same floor is 0.4-1.1 ms for a section and 19-94 ms for a whole book.

## Storage

|                                                                              |                                Size | Notes                                                                                                                                                                                                                                                                                                                             |
| ---------------------------------------------------------------------------- | ----------------------------------: | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `chunk_edition_html`, whole library (5,124,078 rows)                         |                        **2.90 GiB** | heap 2.47 GiB + TOAST 0.30 GiB + primary key 0.13 GiB. Verified; freshly loaded, no dead rows. No extrapolation needed: it is the full library                                                                                                                                                                                    |
| `string` + `string_style` + `string_marker` + `string_footnote`, on disk now |                            9.76 GiB | string 8.24 GiB (heap 7.52, index 0.31), style 1.00 GiB, marker 0.18, footnote 0.12. Verified. `string` is bloated by repeated reloads: 6.47M live rows in 7.5 GiB of heap                                                                                                                                                        |
| the same, live data (estimated)                                              |                            ~4.5 GiB | average row size from a 1-5% `TABLESAMPLE` (`pg_column_size(t.*)` + 28 B per tuple), times live rows: string 3.05 GiB, style 0.57, marker 0.08, footnote 0.04 = 3.75 GiB of rows, plus 0.79 GiB of indexes as they are now. The same estimate on `chunk_edition_html` gives 2.96 GB against 2.96 GB actual heap + TOAST. Inferred |
| `chunk_edition` (needed by both)                                             |                            0.79 GiB | the side table could replace it on the read path, not shrink it                                                                                                                                                                                                                                                                   |
| MongoDB `texts`                                                              | 3.36 GiB BSON, **1.61 GiB on disk** | 11,772 documents; WiredTiger block compression; indexes 1.3 MB. Verified (`collStats`)                                                                                                                                                                                                                                            |

Plain HTML in Postgres is about 1.8x MongoDB's compressed footprint. Most segments are shorter than the 2 KB TOAST
threshold and are stored uncompressed. It is about 0.65x the live size of the piece tables: rows of `string` carry
nearly as many bytes as the HTML (average 478 against 549 B), and the markup adds 0.7 GiB with its indexes.

## Conclusions

- **Verified:** storing the segment string whole removes the rendering and the four piece-table statements. That cuts
  Postgres text reads by 40-90% depending on size, and brings section reads through `TextChunk` to within about
  0.3-0.6 ms of MongoDB. At the repository level it is equal to or faster than MongoDB, except for whole books.
- **Verified:** it does not close the endpoint gap. After it, v3 endpoints are still 2.5-3x MongoDB. The largest
  identifiable cause is `VersionState` rebuilt per request (availability), then the face's per-read version-document
  rebuild and array assembly.
- **Verified:** the pieces path can be made about 20-50% faster for sections by reading pieces in one statement. It
  stays 3-4x the plain read, and whole books stay expensive because of the volume of style rows and the rendering.
- **Inferred:** to approach MongoDB on endpoints, the targets in order of payoff are:
  1. Availability: a stored or narrower VersionState.
  2. The string representation: plain HTML for reads, pieces kept for whatever needs them, or a rendered column kept
     in sync.
  3. Statement count and planner settings: 1 statement for cells and strings; no parallel plans on the face
     connection.
  4. The Python shaping in the face.

## Reproducing

```bash
./venv/bin/python manage.py migrate text_model 0011 --database=text_model
./venv/bin/python scripts/relational_text_model/plain_string_fill.py fill                 # about 10 min, whole library
./venv/bin/python scripts/relational_text_model/plain_string_fill.py verify --titles-benchmark
./venv/bin/python scripts/relational_text_model/plain_string_bench.py run --mode mongo    --out m.json
./venv/bin/python scripts/relational_text_model/plain_string_bench.py run --mode pg       --out p.json
./venv/bin/python scripts/relational_text_model/plain_string_bench.py run --mode pg_plain --out q.json [--no-parallel]
./venv/bin/python scripts/relational_text_model/plain_string_bench.py report m.json p.json q.json
TEXT_PLAIN_STRINGS_EXPERIMENT=1 SEFARIA_TEXT_BACKEND=postgres ./venv/bin/pytest sefaria/tests/parity/text_api_parity_test.py -m parity -p no:randomly -q
```

Each bench process takes about 20 s. A work reloaded by the texts loader loses its side rows (the FK cascades): rerun
`fill --titles "<work>"`. Removing the experiment: `migrate text_model 0010` (after making 0012 depend on 0010).
Then delete the files above, the 6 lines in `versions.py`, the 3 in `settings.py` and the 1 in `models/__init__.py`.
