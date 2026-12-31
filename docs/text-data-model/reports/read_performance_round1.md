# Read performance, round 1: removing the avoidable costs of the Postgres face

Goal: remove costs that come from the temporary face rather than from the stores or the model, so that a later
MongoDB-vs-Postgres comparison measures the stores and the model. Eight work items; each measured before and after,
and each change's effect measured separately (an A/B inside one process: the change off and on, alternating, 11
warm calls each, so the machine's drift falls on both sides).

**Conditions (read before the numbers).** MacBook, 10 cores, 16 GB, local Postgres 14 (default `shared_buffers`
128 MB, `work_mem` 4 MB, `random_page_cost` 4) and MongoDB. Measured 2026-11-27 22:27 to 2026-11-28 09:00 (IST).
The machine was never quiet: another agent ran its parity suites throughout, 1-minute load 3.3-3.7 for the baseline
(22:27-22:46), 4-7 for the A/B runs, and 6-18 for the final runs (04:00-08:20). Absolute numbers of the final runs
are therefore inflated, MongoDB's included (MongoDB's own whole-Genesis link reads are 1.3-3.7x their baseline in the
same window); the A/B percentages are the reliable measure of each change. "Verified" below means run; "inferred"
is marked.

Scripts: `scripts/relational_text_model/plain_string_bench.py` (extended: levels `state` and `links`, the version
list endpoint, `buffers` subcommand for cold / warm / prewarmed with `EXPLAIN (ANALYZE, BUFFERS)` counts),
`scripts/relational_text_model/rendered_vs_stored_html.py` (item 4b). The A/B and profiling drivers were throwaway.

## Item 1: availability per request

**Before (verified).** `VersionState(title)` rebuilt the whole state document from `text_availability_node` on every
read: Genesis 5.8 ms, Berakhot 10.2, Rashi on Genesis 14.5, Mishnah Berurah 59.7 (MongoDB 0.3-2.0). Breakdown for
Genesis (Berakhot, Rashi, Mishnah Berurah): view statement 0.95-1.4 ms (1.9, 1.5, 11.0), per-segment arrays
(`NodeCounts`) 1.6 (3.2, 3.0, 13.8), VersionState's own aggregation the rest.

**Options measured (verified):**

| Option                                                   |                                                      Genesis |    Berakhot | Rashi on Genesis |         Mishnah Berurah |
| -------------------------------------------------------- | -----------------------------------------------------------: | ----------: | ---------------: | ----------------------: |
| rebuild from the view (before)                           |                                                       6.1 ms |        11.0 |             14.2 |                    58.4 |
| read only one leaf's `_all.availableTexts` from the view |                                                          2.6 |         4.0 |              4.3 | (0.2, small first leaf) |
| stored document, `jsonb`, read + decode                  |                                                         0.68 |        1.05 |             2.68 |                    7.24 |
| stored document, `json` text read; + `json.loads`        |                                                  0.46 + 0.18 | 0.75 + 0.33 |      1.36 + 0.61 |             2.68 + 2.12 |
| per-process cache hit                                    | ~0 (but a miss costs the full rebuild, per worker, per work) |             |                  |                         |

Narrow reads do not help much: the view row's arrays are decoded whole. A per-process cache leaves every worker cold
for the long tail of 6,606 works and needs cross-process invalidation; it would also make the comparison measure a
cache, not a store. **Chosen: store the state document per work as derived data**, `json` (reading `json` text is
faster than producing text from `jsonb`; every reader takes the whole document).

**Changed.** Migration `0015_work_availability_state` (table `work_availability_state(work_id, content json,
first_section_ref, computed_at)`); `availability.state_documents` reads it in the same statement as the work rows;
a work without a row is computed from the view as before (`COMPUTED_ON_READ` counts it); `STATE_SOURCE = "computed"`
restores the old path. `manage.py refresh_text_availability` refreshes the view (unless `--no-view`) and rewrites
the rows (whole library 59 s, 6,606 rows, **10 MB** on disk); `--check` recomputes every work and compares
(`availability_state_differs` problems, exit 3): **0 differences** (verified). `end_of_run_maintenance` runs it after
the view refresh of a `texts`/`markup`/`structures` load (child process with `TEXT_STORAGE_BACKEND=postgres`, since
the states are computed over the Postgres face's Index).

**Effect (A/B, verified; load 5-7):** state reads −93 to −95% (Genesis 8.6 → 0.6 ms, Berakhot 17.0 → 0.9, Rashi 23.7
→ 1.7, Mishnah Berurah 99 → 5.6); next+prev Genesis 1 −81%, with one VersionState −93%; endpoints: v1 `Genesis.1`
−16% (pieces) / −31% (plain), v3 `Genesis.1` RN −29% / −39%, v3 `Rashi_on_Genesis.1` RN −43% / −46%, v3
`Berakhot.2a` Mobile −66% / −74%. Statements per state read 2 → 1.

**What the write path must do:** after any change to `chunk_edition` rows, placements, an edition's `direction` or a
work's structure, recompute the view rows of the nodes concerned (or refresh the view) and then rewrite the stored
row of every work concerned, in the same unit of work (6-60 ms per work). `--check` is the consistency check.

## Item 2: fixed cost per `TextChunk` read

**Before (verified).** Every version query built the documents of every version of the work (56 for Genesis) and then
filtered in Python. **Changed:** `mongo_face.TextsCollection` passes the query's pinned `versionTitle`, `direction`
and legacy `language` to `versions.version_rows`, which narrows the SQL; the whole query is still applied in Python.
The cells statement already fetches only the requested editions. **Effect (A/B, verified):** pieces: verse/chapter
−23/−24%, Zohar −12%, Berakhot −9%, merged chapter −7%, whole books ±1%; plain strings: verse −41%, chapter −37%,
merged −17%, whole Genesis −7%. Rows per single-version read 153 → 98 (plain 87 → 32). Endpoints unchanged (they read
all versions). Remaining fixed cost: 2 statements (version row, cells); plain-string section reads are now 0.4-0.65
ms against MongoDB's 0.44-0.61 (final run).

## Item 3: parallel plans

**Changed:** the face's connection sets `max_parallel_workers_per_gather=0` (`library_docs.FACE_SESSION_OPTIONS`).
**Effect (A/B, verified):** Mishnah Berurah 1 (plain) 2.86 → 0.65 ms (−77%); every other text read and endpoint
within ±4%. Link reads: before item 5 the setting made `LinkSet(Genesis 1:1)` +66% and `(Genesis 1)` +29% slower
(their large statements used parallel scans); after item 5 the same A/B gives +1%, −5%, −9%, +2% (Genesis 1:1,
Genesis 1, Berakhot 2a, Genesis). `/api/links Genesis 1:1 with_text=1` measured +42% once at load 13 (inconclusive;
not repeated in a quiet window). Kept.

## Item 4: rendering cost (report and prototype only)

**(a) Cheaper rendering, repository level (verified; output byte-identical for every method; load ~6):**

| Read                    | strings / with markup / style rows |        A today | B 1 statement (json_agg) | C joined, lean, no id lists | D C + has-markup probe | E plain column |
| ----------------------- | ---------------------------------- | -------------: | -----------------------: | --------------------------: | ---------------------: | -------------: |
| Genesis 1, one edition  | 31 / 12 / 35                       | 1.10 ms · 6 st |                 0.81 · 2 |                    1.92 · 5 |               1.56 · 5 |       0.40 · 1 |
| Genesis 1, 12 editions  | 281 / 13 / 37                      |       4.25 · 6 |                 2.94 · 2 |                    3.72 · 5 |               5.57 · 5 |       1.00 · 1 |
| Berakhot 2a, English    | 14 / 14 / 161                      |       1.02 · 6 |                 1.00 · 2 |                    1.29 · 5 |               1.99 · 5 |       0.15 · 1 |
| Rashi on Genesis 1      | 165 / 45 / 84                      |       2.64 · 6 |                 2.27 · 2 |                    2.86 · 5 |               3.48 · 5 |       0.51 · 1 |
| whole Genesis           | 1,533 / 194 / 866                  |      23.7 · 13 |                 18.5 · 6 |                    19.7 · 9 |               32.6 · 9 |        3.4 · 1 |
| whole Berakhot, English | 2,740 / 2,740 / 22,596             |       102 · 12 |                  108 · 2 |                      95 · 5 |                 99 · 5 |        7.7 · 1 |

- There is no cheap per-string "has markup" signal in the existing columns (`string` has only `plain_text`,
  `dibbur_hamatchil`, `raw_html`). Computing one with `EXISTS` probes in the cells statement (D) costs more than it
  saves. Adding a stored flag means updating ~1.5M rows of the 7.7 GB (bloated) `string` table: not done (disk).
- The renderer already short-circuits strings without markup; the cost is reading markup rows (22,596 for one
  tractate in English) and building them in Python.
- **Floor of pure rendering:** one statement with server-side aggregation (B) is 1.1-2.9x the plain column for
  lightly marked sections and 5-14x for heavily marked text (whole Berakhot English: 95-108 ms vs 7.7). Rendering
  cannot approach the plain column for marked-up text.

**(b) Turning `chunk_edition_html` into the rendered-output cache (not done).** Library-wide comparison of every
chunk-edition (verified, 54 min, `rendered_vs_stored_html.py`): **5,124,078 rows; 4,955,064 identical to the
rendered output; 169,014 differ, all of one kind: dash-form dibbur hamatchil** (Decided 50 ruling E: rendered bold,
stored as MongoDB's `dh - body`), in 88 works (Mishnah Berurah 18,007, Rashi on Shabbat 8,652, Rashi on Chullin 7,375,
Rashbam on Bava Batra 6,163, ...; equals the loader's `dash_dh_splits` counter). No `raw_html`, multi-string or other
differences. To make it the cache: (1) rewrite those 169,014 rows with the rendered string (an UPDATE of ~100 MB of new
tuples, then VACUUM; fits the disk, about 6 GB free); (2) on every text write, re-render the chunk-edition's string in
the same transaction (and on a change of an edition's dibbur hamatchil rules, every string of that edition-work);
(3) the consistency check is this script (or a sampled version of it) flagging any row that differs from the
rendering; (4) the read path switches from `text_plain.enabled()` to always (or per a setting); the 0011 migration and
`ChunkEditionHtml` model stay; `text_content.apply_linker_spans` must then rebase spans as it does for rendered strings.
Inferred: reads then behave as the `pg_plain` column everywhere.

## Item 5: link reads

**Profile before (verified, `LinkSet(Genesis 1)`, 11,829 links, 23 statements):** headwords of dictionary ends
(`_ALL_HEADWORDS_SQL` read every entry of the dictionaries: 490,000 buffer hits, 120,331 rows, 150-1,200 ms), link rows
(~500 ms; whole Genesis: hashes the whole `chunk` table and spills to disk), node names (recursive CTE planned as a
hash join over the whole `node` table at each level: 140-230 ms), `plain_to_html` for char offsets (83 conversions,
640 ms of Python: a backward search per position), chunk directions 40-300 ms. `get_links(with_text)`: one
`TextChunk` per linked section and language (Genesis 1: 48,652 statements).

**Changed (all output-identical; verified by direct comparison and the parity suites):**

- `addresses._NODES_SQL`: LATERAL primary-key probes per level; node rows cached per process (`_NODE_ROWS`, same
  policy as `work_layout`: library metadata the face does not write).
- `addresses._HEADWORDS_SQL`: per (node, position) probes on `placement (node_id, address_numbers)` (OFFSET 0 so
  it is not flattened into a merge of every entry); the read-everything variant is gone. 1.2 s → 4-90 ms.
- `links.plain_to_html`: one linear scan for positions outside markup (`outside_markup_positions`, tested equal to
  `offsets.inside_markup`), and a regex instead of a per-character loop: Genesis 1's 83 conversions 640 → ~130 ms.
- `LINK_ROWS_SQL` no longer joins `chunk`; the chunk ends' works are read (1 statement) only for links with a found-in
  edition or char offsets.
- Face session `work_mem = 64MB` (the server default 4 MB spills the sorts and hashes of chapter- and book-size link
  reads): `LinkSet(Genesis 1)` 2.1-3.7 → 1.1-1.4 s, `LinkSet(Genesis)` 22 → 16 s (verified, alternating, load 6-7).
- `get_links` with text on Postgres reads in bulk (`versions.prefetched_sections`): one statement for the cells of
  every linked section in every edition of its work, and only the strings a merge of each direction takes, at the
  positions the links name (`_render_merge_choices`); the rest of each section keeps its shape with a `NOT_READ`
  placeholder that only a merged read of exactly one direction's editions can take. Identical output for Genesis
  1:1, Genesis 2:5, Berakhot 2a, Berakhot 2a:5, Rashi on Genesis 1:1:2, Pesach Haggadah Kadesh 1, Kabbalat Shabbat 1.
  Statements: Genesis 1:1 11,408 → 674; Berakhot 2a 2,391 → 117; Genesis 1 48,652 → 828.

**Effect (warm, final run at load 6-9 unless noted):** `LinkSet(Genesis 1:1)` 1,066 → 231 ms (a quieter profile:
219 ms); `(Berakhot 2a)` 266 → 75; `(Genesis 1)` 1,426 → 2,554 in the loaded final run but 982 ms in a quieter
profile and 1.1-1.4 s alternating with the old `work_mem`; `(Genesis)` 24.1 → 21.1 s (16 s with `work_mem` in the
alternating test). with_text: Genesis 1:1 8.0 → 4.7 s, Berakhot 2a 1.7 → 0.9 s, Genesis 1 39.0 → 12.5 s.
**What dominates now:** the link rows statement and buffer reads (item 8: a warm `LinkSet(Genesis 1)` still reads
30,000 blocks from outside shared buffers), then Python `Link` construction. The parallel-plan setting no longer
matters for link reads (item 3).

**Not mine, found on the way (verified):** `/api/related` regressed after the round started because the `topics` and
`lexicon` domains (another agent) now read resources from Postgres: for `Berakhot 2a`, 17 `resource_target`
statements take 860 of 1,545 ms; `/api/related/Genesis` issues 16,793 statements. Reported to the caller.

## Item 6: unconverted character offsets

**Before.** 2,230 ends kept MongoDB's HTML offsets in a column of plain-text offsets with no marker; the read path
converted them again (wrong); parity rule `char_offsets_not_converted_at_load` hid it. **Changed:**
`link_end_detail.offsets_not_converted boolean NOT NULL DEFAULT false` (model + migration `0016`), filled by a targeted
update from the problem log (`problem.key` = MongoDB id → `link_source` → `link_end` by `detail.end`): **2,230 rows
marked** (inside_markup 2,004, out_of_range 87, in_dibbur_hamatchil 35, text_missing 104; every logged end matched
exactly one detail row). The loader sets it in `convert_char_offsets` on every unconverted branch. `links.py` serves
those offsets as stored. The oracle rule is removed (exact agreement). Decided 57.

## Item 7: `anchor (ordinal_range)` GiST

Every ordinal-range predicate in the code base (links read path, topics read path, links checker) also names the
structure; the loaders look anchors up by id, node or chunks. `EXPLAIN ANALYZE` with and without it (dropped inside
a rolled-back transaction): identical plans on `anchor_structure_ordinal_gist` (Berakhot 2a anchors 20 rows, Genesis 1
88 rows, the `ENDS_STARTING_IN` span join). Dropped by migration `0017` (13 MB; one less GiST to maintain on anchor
writes).

## Item 8: buffer cache

`pg_prewarm` was available without a configuration change (`CREATE EXTENSION pg_prewarm` in the database; only
`pg_prewarm()` calls, no `shared_preload_libraries`). "Cold" = shared buffers evicted by prewarming 128 MB of the
unused `text_model_migration.link_ref` (the OS page cache is not flushed, so "reads" come from it, not from disk);
"warm" = second call; "prewarmed" = relations read into the OS cache (`'read'`) and the small ones (< 32 MB) into
shared buffers. Buffers from `EXPLAIN (ANALYZE, BUFFERS)` of every statement of the call (verified, final code):

| Read                                 | cold ms · hit / read       | warm ms · hit / read       | prewarmed ms · hit / read  |
| ------------------------------------ | -------------------------- | -------------------------- | -------------------------- |
| TextChunk Genesis 1, one edition     | 1.8 · 680 / 67             | 1.3 · 747 / 0              | 4.6 · 747 / 0              |
| TextChunk Genesis 1, 12 editions     | 4.8 · 3,774 / 227          | 4.2 · 4,001 / 0            | 5.6 · 4,001 / 0            |
| TextChunk Berakhot 2a                | 1.6 · 265 / 24             | 0.8 · 289 / 0              | 1.4 · 289 / 0              |
| whole Genesis                        | 112 · 24,760 / 1,690       | 20 · 26,450 / 0            | 24 · 26,450 / 0            |
| whole Berakhot, English              | 83 · 43,955 / 1,127        | 121 · 45,082 / 0           | 113 · 45,082 / 0           |
| VersionState Genesis                 | 0.6 · 4 / 2                | 0.4 · 6 / 0                | 0.7 · 6 / 0                |
| v3 Genesis.1 Reader Next             | 46 · 18,247 / 940          | 43 · 19,187 / 0            | 70 · 19,187 / 0            |
| v3 Berakhot.2a Mobile                | 7.9 · 1,838 / 6            | 7.1 · 1,844 / 0            | 9.2 · 1,844 / 0            |
| LinkSet Genesis 1:1                  | 629 · 40,881 / 12,336      | 138 · 47,275 / 5,942       | 907 · 42,508 / 10,709      |
| LinkSet Genesis 1                    | 3,606 · 143,714 / 33,057   | 867 · 146,254 / 30,517     | 1,899 · 146,151 / 30,620   |
| LinkSet Berakhot 2a                  | 126 · 29,019 / 4,547       | 71 · 33,566 / 0            | 82 · 33,566 / 0            |
| LinkSet Genesis (whole)              | 17,141 · 156,584 / 259,080 | 18,049 · 153,010 / 262,654 | 15,958 · 138,926 / 276,738 |
| `/api/links/Genesis 1:1?with_text=1` | 4,938 · 560,638 / 28,225   | 2,383 · 562,654 / 26,209   | 5,006 · 561,265 / 27,598   |

Text and state reads fit in 128 MB: warm calls read nothing from outside shared buffers, so for them memory is not
the cost. Link reads of a chapter do not fit: a warm `LinkSet(Genesis 1)` still reads 30,517 blocks (240 MB) from the
OS cache per call, and prewarming does not help (the working set, `link` + `link_end` + their indexes ≈ 1.3 GB, is
10x shared buffers; prewarming evicts as much as it loads). The ms columns are noisy (load 5-18).
**Recommendation (owner's decision):** `shared_buffers = 4GB` (25% of 16 GB; holds link + link_end + anchor +
placement and their indexes), `effective_cache_size = 10GB`, `work_mem = 32-64MB` (or keep the face's session setting),
`random_page_cost = 1.1` (SSD; would also let the planner use the `string_id` indexes of the small markup tables
instead of the batching workaround). MongoDB's WiredTiger cache defaults to ~7.5 GB on this machine, so the current
comparison gives MongoDB ~60x the cache Postgres has. Inferred: with 4 GB, warm link reads stop reading from the OS
cache (each such block costs ~10-20 µs here, 30k blocks ≈ 0.3-0.6 s of `LinkSet(Genesis 1)`).

## Consolidated table

Warm median ms (cold ms) · statements (+ MongoDB commands). MongoDB and Postgres-now are the final runs (04:00-08:20,
load 6-18, two processes × 15 calls for text, one process × 3 calls for links); "Postgres before" is the baseline
(22:27-22:46, load 3.3-3.7). Plain = `TEXT_PLAIN_STRINGS_EXPERIMENT=1`.

| Read                                                           | MongoDB                   | Postgres before            | Postgres now                                        | Postgres now, plain       |
| -------------------------------------------------------------- | ------------------------- | -------------------------- | --------------------------------------------------- | ------------------------- |
| TextChunk verse                                                | 0.52 (2.3) · 1m           | 4.58 (12.3) · 6            | 1.17 (9.4) · 6                                      | 0.60 (5.7) · 2            |
| chapter, one edition                                           | 0.44 · 1m                 | 4.67 · 6                   | 1.11 · 6                                            | 0.61 · 2                  |
| chapter, merged (12 editions)                                  | 0.96 · 1m                 | 14.74 · 6                  | 4.04 · 6                                            | 1.45 · 2                  |
| daf (Berakhot 2a)                                              | 0.44 · 1m                 | 2.18 · 6                   | 0.84 · 6                                            | 0.43 · 2                  |
| commentary section (Rashi on Genesis 1)                        | 0.51 · 1m                 | 1.88 · 6                   | 1.34 · 6                                            | 0.65 · 2                  |
| Mishnah Berurah 1                                              | 0.61 · 1m                 | 1.36 · 6                   | 0.83 · 6                                            | 0.49 · 2 (was 3.19)       |
| whole Genesis                                                  | 1.34 · 1m                 | 23.17 · 13                 | 21.18 · 13                                          | 5.30 · 2                  |
| whole Berakhot, English                                        | 2.97 · 1m                 | 117.96 · 12                | 81.90 · 12                                          | 10.55 · 2                 |
| v1 `/api/texts/Genesis.1` (Mobile)                             | 15.3 · 7m                 | 70.4 · 31                  | 25.8 · 28                                           | 13.1 · 13                 |
| v3 `Genesis.1` Reader Next                                     | 23.4 · 71m                | 94.6 · 30+62m              | 44.1 · 24+62m                                       | 27.9 · 13+62m             |
| v3 `Rashi_on_Genesis.1` Reader Next                            | 29.4 · 118m               | 90.0 · 21+110m             | 43.9 · 16+110m                                      | 36.4 · 12+110m            |
| v3 `Berakhot.2a` Mobile                                        | 6.42 · 5m                 | 31.5 · 19                  | 6.43 · 17                                           | 5.13 · 9                  |
| next+prev Genesis 1 (no state passed)                          | 0.93 · 2m                 | 5.82 · 4                   | 0.76 · 2                                            | 0.79 · 2                  |
| next+prev Genesis 1 (one VersionState)                         | 0.39 · 1m                 | 6.38 · 2                   | 0.36 · 1                                            | 0.43 · 1                  |
| VersionState Genesis / Berakhot / Rashi / Mishnah Berurah      | 0.30 / 0.40 / 0.97 / 1.71 | 5.8 / 10.2 / 14.5 / 59.7   | 0.38 / 0.52 / 0.94 / 2.89                           | 0.36 / 0.49 / 0.97 / 2.99 |
| `/api/texts/versions/Genesis`                                  | 44.1 · 55m                | 69.5 · 3                   | 71.2 · 3                                            | 70.8 · 3                  |
| LinkSet Genesis 1:1                                            | 36 (809) · 2m             | 1,066 (3,046) · 20         | 231 (2,998) · 20                                    |                           |
| LinkSet Genesis 1                                              | 304 · 2m                  | 1,426 · 23                 | 2,554 · 23 (982 in a quieter profile)               |                           |
| LinkSet Berakhot 2a                                            | 10 · 2m                   | 266 · 10                   | 75 · 10                                             |                           |
| LinkSet Genesis (whole)                                        | 8,513 · 6m                | 24,138 · 23                | 21,078 · 23                                         |                           |
| `/api/links` Genesis 1:1 / Genesis 1 / Berakhot 2a / Genesis   | 79 / 821 / 23 / 22,202    | 482 / 1,832 / 275 / 34,891 | 385 / 3,153 / 98 / 31,504                           |                           |
| `/api/related` (same refs)                                     | 89 / 473 / 32 / 22,801    | 761 / 1,874 / 365 / 37,445 | 356 / 4,211 / 871 / 95,400 (resources, item 5 note) |                           |
| `/api/link-summary` (same refs)                                | 45 / 296 / 23 / 10,711    | 456 / 1,357 / 270 / 31,792 | 145 / 978 / 77 / 25,191                             |                           |
| `/api/links?with_text=1` Genesis 1:1 / Berakhot 2a / Genesis 1 | 4,710 / 623 / 43,063      | 8,041 / 1,678 / 38,953     | 4,700 / 902 / 12,469                                |                           |
| statements of those three                                      | 2,511m / 550m / 11,133m   | 11,413 / 2,399 / 48,652    | 679 / 122 / 828                                     |                           |

What dominates now: section and endpoint text reads — the pieces (markup statements and rendering) and, for whole
books, the placement scan and array shaping (plain strings bring them to MongoDB's level for sections, 4x for whole
books); state reads — nothing (at MongoDB's level); link reads — the link rows statement and buffer reads beyond 128 MB
(item 8), then Python object construction; `/api/related` — resource reads of the topics domain;
`/api/texts/versions/Genesis` — the first-text-per-edition statement (`_FIRST_TEXTS_SQL`, 60 ms: the planner sorts
every placement of the structure per edition; a "first 64 placements, then the rest" rewrite measured 4.6 ms for 52
of 56 editions — not applied this round).

## Suites

Run on the final code, 2026-11-28 05:44-09:55 (verified):

| Suite                  | Postgres                                         | MongoDB      |
| ---------------------- | ------------------------------------------------ | ------------ |
| `orm_read_parity_test` | 1,190 passed, 2 failed                           | 1,192 passed |
| `text_api_parity_test` | 519 passed                                       | 519 passed   |
| `ssr_parity_test`      | 15 passed                                        | 15 passed    |
| `text_model/tests`     | 693 passed (includes `read_performance_test.py`) |              |

The 2 Postgres failures are `index.version_texts` of the dictionaries `Klein Dictionary` and `BDB`
(`walk_thru_contents` hash). They are not from this round: they fail identically with every round-1 read change
switched off in the same process (stored states, narrowed version statement, the old node-naming and headword
code); the `lexicon` domain was moved to Postgres by the topics/lexicon agent during the round
(`TEXT_STORAGE_POSTGRES_DOMAINS` now ends with `topics`, `lexicon`), and dictionary versions are what it serves.
The HTTP suite passes with exact agreement on char offsets (rule `char_offsets_not_converted_at_load` removed) and on
every `/api/links?with_text=1` case (bulk read). `orm_read_parity_library_test` (`-m parity_library`) was not run in
this round.

## Files

`text_model/repository/{availability,versions,mongo_face,library_docs,links,addresses}.py`,
`sefaria/client/wrapper.py`, `text_model/management/commands/refresh_text_availability.py`,
`text_model/migration/{__init__,links}.py`, `text_model/models/links.py`, migrations `0015`-`0017`,
`sefaria/tests/parity/link_oracle.py`, `text_model/tests/read_performance_test.py`,
`scripts/relational_text_model/{plain_string_bench,rendered_vs_stored_html}.py`; docs: complete-model.md Decided 57,
schema-reference.md section 9, migration-runbook.md.
