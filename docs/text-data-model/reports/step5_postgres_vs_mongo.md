# Step 5: times of Postgres against MongoDB

Measured 2026-12-05 on the code of step 4 as verified (all parity and write-path suites passing). The old classes
(`Ref`, `TextChunk`, `Version`, `Link`, `Topic`, ...) and the existing endpoints run unchanged; only the store under
them differs. This measures **the old model served from Postgres**, not what new APIs written directly on the
relational model would cost.

## Summary

- **Reads are slower on Postgres in most cases: 1.7× MongoDB on the geometric mean of 53 reads.** Postgres is faster
  in 8, within 10% in 9 and slower in 36, of which 21 are more than twice as slow.
- **Where Postgres loses:** text reads at the model layer (2–7×, but both stores answer in 0.4–15 ms), and link
  reads (2–8×, the largest absolute gap: `/api/links/Genesis.1` takes 1.0 s against 0.46 s).
- **Where Postgres wins:** reads that MongoDB serves with many commands. Links with their text
  (`/api/links/Berakhot.2a?with_text=1`: 0.43 s against 1.1 s), a page with commentary (0.44 s against 1.1 s) and
  version lists (2–2.5× faster).
- **Where there is no difference:** index records, table of contents, name completion, shape, counts, version
  states, navigation. These are served from the in-memory library on both stores.
- **A write costs 70–120 ms in Postgres; the rest of a save is the same on both stores.** Every text or index save
  takes 4.2 s here, of which 4.1–4.2 s is the rebuild of the table of contents that the existing code triggers.
  On MongoDB the write itself is 4–40 ms; see the second table under Writes.
- **Postgres holds the moved data in more space.** The text tables take 13.5 GB against 1.6 GB for MongoDB's
  compressed `texts` (3.4 GB uncompressed); 3.0 GB of that is the stored rendering added for read speed.

## How it was measured

- **Machine:** a 16 GB laptop, restarted before the run, nothing else started. Postgres 14 with 4 GB of shared
  buffers; MongoDB local with its defaults. Both hold the same library (6,607 works).
- **Reads:** `scripts/relational_text_model/step5_bench.py reads`, one process per store, three rounds per store
  alternating. Per case: one first call, then 21 warm calls (5 when a call takes over a second). The tables give the
  median of the three rounds' medians, and the best single call of all rounds.
- **Writes:** `step5_bench.py writes`, Postgres only, on a fixture work of 50 chapters of 30 verses with two
  versions, removed at the end (no rows left).
- **Caveats.** Swap grew from 0 to 5 GB during the 80-minute run, so later rounds ran under some memory pressure.
  Several cases are bimodal on both stores (a call takes either _t_ or about 2*t*), which is why the best call is
  shown next to the median. One process, one request at a time: nothing here measures concurrent load. The local
  settings have no shared cache (Django's dummy cache) and no Varnish, which production has.

## Reads

Milliseconds. Ratio is Postgres divided by MongoDB: under 1 means Postgres is faster.

### Text, model layer

| Read                                        | MongoDB | Postgres | Ratio | MongoDB, best | Postgres, best | Ratio, best |
| ------------------------------------------- | ------: | -------: | ----: | ------------: | -------------: | ----------: |
| TextChunk verse                             |    0.42 |     1.39 | 3.27× |          0.34 |           0.85 |       2.46× |
| TextChunk chapter, primary                  |    0.40 |     0.82 | 2.06× |          0.32 |           0.73 |       2.30× |
| TextChunk chapter, merged (12 rtl versions) |    0.89 |     6.06 | 6.80× |          0.68 |           1.87 |       2.74× |
| TextChunk Berakhot 2a                       |    0.46 |     1.66 | 3.59× |          0.38 |           0.75 |       1.98× |
| TextChunk Rashi on Genesis 1                |    0.50 |     2.73 | 5.47× |          0.42 |           1.06 |       2.55× |
| TextChunk Mishnah Berurah 1                 |    0.42 |     2.62 | 6.21× |          0.34 |           0.90 |       2.62× |
| TextChunk Zohar section                     |    1.28 |     1.48 | 1.16× |          1.14 |           0.62 |       0.55× |
| TextChunk whole Genesis                     |    1.34 |     8.79 | 6.53× |          1.14 |           7.64 |       6.70× |
| TextChunk whole Berakhot, one edition       |    2.56 |     15.0 | 5.87× |          2.03 |           12.7 |       6.23× |

### Endpoints and other reads

| Read                                   | MongoDB | Postgres | Ratio | MongoDB, best | Postgres, best | Ratio, best |
| -------------------------------------- | ------: | -------: | ----: | ------------: | -------------: | ----------: |
| v1 Genesis.1 (Mobile)                  |    17.4 |     26.3 | 1.51× |          9.17 |           14.3 |       1.56× |
| v3 Genesis.1 (Reader Next)             |    18.4 |     61.4 | 3.33× |          16.8 |           39.1 |       2.33× |
| v3 Rashi_on_Genesis.1 (Reader Next)    |    22.5 |     35.9 | 1.60× |          21.8 |           30.2 |       1.39× |
| v3 Berakhot.2a (Mobile)                |    4.82 |     6.59 | 1.37× |          4.22 |           5.95 |       1.41× |
| versions Genesis                       |    36.2 |     14.4 | 0.40× |          30.3 |           10.7 |       0.35× |
| versions Berakhot                      |    16.6 |     8.68 | 0.52× |          14.8 |           6.93 |       0.47× |
| LinkSet Genesis 1:1                    |    31.8 |      126 | 3.96× |          30.2 |            113 |       3.76× |
| LinkSet Genesis 1                      |     300 |      843 | 2.80× |           287 |            406 |       1.41× |
| LinkSet Berakhot 2a                    |    9.62 |     75.1 | 7.80× |          7.32 |           60.0 |       8.20× |
| /api/links/Genesis.1                   |     464 |    1,013 | 2.18× |           457 |            540 |       1.18× |
| /api/related/Genesis.1                 |     486 |    1,096 | 2.26× |           463 |            586 |       1.27× |
| /api/links/Berakhot.2a                 |    32.2 |     99.2 | 3.08× |          24.3 |           82.7 |       3.41× |
| /api/related/Berakhot.2a               |    36.4 |      124 | 3.41× |          27.3 |            106 |       3.89× |
| /api/links/Berakhot.2a with_text=1     |   1,145 |      433 | 0.38× |           565 |            409 |       0.72× |
| /api/topics/moses mobile               |     207 |      313 | 1.51× |           191 |            303 |       1.59× |
| get_topic moses with_links with_refs   |     162 |      271 | 1.67× |           147 |            256 |       1.74× |
| /api/topics/shabbat mobile             |    46.0 |      101 | 2.19× |          38.2 |           86.7 |       2.27× |
| get_topic shabbat with_links with_refs |    37.2 |     87.1 | 2.34× |          30.9 |           77.3 |       2.50× |
| get_topics_for_ref Genesis 1           |    19.5 |     22.4 | 1.15× |          15.3 |           20.9 |       1.36× |

### Availability and navigation

| Read                                    | MongoDB | Postgres | Ratio | MongoDB, best | Postgres, best | Ratio, best |
| --------------------------------------- | ------: | -------: | ----: | ------------: | -------------: | ----------: |
| VersionState Genesis                    |    0.41 |     0.36 | 0.89× |          0.30 |           0.31 |       1.05× |
| VersionState Berakhot                   |    0.60 |     0.50 | 0.84× |          0.42 |           0.45 |       1.07× |
| VersionState Rashi on Genesis           |    1.07 |     1.10 | 1.02× |          0.85 |           1.01 |       1.19× |
| VersionState Mishnah Berurah            |    1.97 |     3.26 | 1.66× |          1.51 |           3.07 |       2.03× |
| next+prev Genesis 1                     |    0.76 |     0.90 | 1.19× |          0.50 |           0.84 |       1.67× |
| next+prev Genesis 1, one VersionState   |    0.42 |     0.45 | 1.07× |          0.29 |           0.40 |       1.41× |
| next+prev Berakhot 2a, one VersionState |    0.42 |     0.60 | 1.42× |          0.37 |           0.58 |       1.59× |

### More endpoints

| Read                                             | MongoDB | Postgres | Ratio | MongoDB, best | Postgres, best | Ratio, best |
| ------------------------------------------------ | ------: | -------: | ----: | ------------: | -------------: | ----------: |
| index record Genesis (/api/v2/index)             |    1.39 |     1.15 | 0.83× |          1.09 |           1.08 |       0.99× |
| raw index record Genesis (/api/v2/raw/index)     |    0.60 |     0.52 | 0.88× |          0.48 |           0.48 |       0.99× |
| index record Rashi on Genesis                    |    2.07 |     2.31 | 1.12× |          1.51 |           2.16 |       1.43× |
| table of contents (/api/index)                   |    42.3 |     40.7 | 0.96× |          40.3 |           38.9 |       0.97× |
| shape Genesis (/api/shape)                       |    0.98 |     1.07 | 1.09× |          0.75 |           0.87 |       1.16× |
| counts Genesis (/api/counts)                     |    1.20 |     1.27 | 1.06× |          1.06 |           1.16 |       1.08× |
| preview Genesis (/api/preview)                   |    26.3 |      179 | 6.82× |          24.2 |            172 |       7.09× |
| name completion 'Rashi' (/api/name)              |    0.92 |     0.94 | 1.02× |          0.84 |           0.86 |       1.02× |
| name completion 'Genesis 1:1' (/api/name)        |    1.41 |     1.45 | 1.03× |          1.37 |           1.39 |       1.02× |
| bulk text, 3 refs (/api/bulktext)                |    24.4 |     37.3 | 1.53× |          6.41 |           22.6 |       3.52× |
| link summary Genesis.1 (/api/link-summary)       |     301 |      431 | 1.43× |           282 |            384 |       1.36× |
| topics of a ref (/api/ref-topic-links)           |    0.56 |     0.54 | 0.96× |          0.51 |           0.49 |       0.97× |
| dictionary lookup (/api/words)                   |    4.84 |     11.3 | 2.33× |          4.46 |           6.67 |       1.50× |
| v1 Berakhot.2a with commentary                   |   1,110 |      438 | 0.39× |           416 |            420 |       1.01× |
| v3 Mishnah_Berakhot.1 all versions               |    4.14 |     7.29 | 1.76× |          2.84 |           4.57 |       1.61× |
| v3 Shulchan Arukh OC 1                           |    16.5 |     20.8 | 1.26× |          5.82 |           14.3 |       2.46× |
| category topic page (/api/topics/torah-portions) |    15.9 |     37.1 | 2.33× |          11.8 |           31.9 |       2.70× |
| topic list (/api/topics)                         |   1,604 |    1,722 | 1.07× |         1,454 |          1,700 |       1.17× |
| Notes on the rows:                               |

- **Text at the model layer.** A section is 2 statements on Postgres against 1 command on MongoDB, which holds a
  whole version as one document already in memory. A whole book is 9–15 ms against 1.3–2.6 ms.
- **`v3` text endpoint.** Both stores issue 60–120 MongoDB reads per request for the linker's spans
  (`marked_up_text_chunks`, one per segment and version), which stay in MongoDB by decision (27). The Postgres
  figure is those reads plus its own.
- **Links.** The cost is per link: two index probes and the objects built from them. This is the item performance
  round 2 left unchanged.
- **`preview`** (179 ms against 26 ms) reads the text of a whole book, the whole-book case above through an
  endpoint.
- **First calls** are in the result files (`cold_ms`); they follow the same pattern and are not tabulated here.

## Start of a process and shared caches

|                                                                             | MongoDB | Postgres |
| --------------------------------------------------------------------------- | ------: | -------: |
| Django setup and the library, s                                             |    2.59 |     3.56 |
| Table of contents tree, s                                                   |    2.46 |     2.73 |
| Memory after start, MB                                                      |     778 |      710 |
| Memory at the end of the read run, MB                                       |   1,147 |    1,137 |
| Rebuild of all shared caches (`library.init_shared_cache(rebuild=True)`), s |     4.1 |      6.4 |
| of which table of contents with authors, s                                  |     1.5 |      2.7 |
| of which topic table of contents, s                                         |     1.0 |      1.6 |
| of which topic mapping, s                                                   |     0.9 |      0.4 |
| `library.rebuild_toc()`, s                                                  |     4.5 |      4.6 |

The two server-rendered pages in the benchmark (`/Genesis.1`, `/Genesis`) took 4.5–4.7 s on MongoDB and 13 s on
Postgres. With no shared cache, every page request here runs the full rebuild of the shared caches, so these rows
measure that rebuild and not a page; they are left out of the read tables and the summary. Inside a request the
rebuild takes 13 s on Postgres against 6.4 s when called directly; that difference is not explained. In production
the rebuild runs when the shared cache is empty, not on every request.

## Writes (Postgres only)

Milliseconds; median of the runs. "Rebuilds" is the time inside the library's cache rebuilds that the save
triggers (table of contents and topic table of contents), which is existing behaviour and the same calls on both
stores.

| Write                                                    | Runs |  Total | Rebuilds | The write itself |
| -------------------------------------------------------- | ---: | -----: | -------: | ---------------: |
| Create a work (`Index.save`, new)                        |    1 |  8,196 |    5,464 |            2,732 |
| Save a chapter of 30 verses, new version (`modify_text`) |   50 |  4,344 |    4,238 |           87–388 |
| Save a chapter of 30 verses, second version              |   50 |  4,318 |    4,212 |          101–124 |
| Edit one verse                                           |   20 |  4,233 |    4,163 |            68–75 |
| Rewrite a chapter, 3 verses changed                      |   10 |  4,247 |    4,171 |            73–80 |
| Add a link to Genesis (`tracker.add`)                    |   20 |     68 |        0 |           64–105 |
| Delete a link (`tracker.delete`)                         |   20 |    1.6 |        0 |          1.6–3.0 |
| Save the work's record, one attribute changed            |    5 |  4,214 |    4,131 |            82–87 |
| Rename the work (50 chapters, 2 versions)                |    1 | 32,274 |    4,833 |           27,441 |
| Delete one version                                       |    1 |    232 |        0 |              232 |
| Delete the work                                          |    1 |  8,923 |    4,276 |            4,647 |

- A rename takes 27 s outside the rebuilds. It was not profiled; a rename rewrites every stored ref of the work and
  runs the title-change cascade.
- The 1.6 ms link delete is far below the 68 ms link add and was not examined further.

### The same writes on MongoDB (2026-12-07)

Measured later with permission to write fixture titles to MongoDB, MongoDB first and then Postgres again in the same
session (the machine had 5.8 GB of swap in use, so compare the two columns with each other, not with the table
above). "Itself" is the time outside the cache rebuilds. After the run no fixture record was left and the document
count of every MongoDB collection was unchanged.

| Write                                         | MongoDB total | MongoDB itself | Postgres total | Postgres itself |
| --------------------------------------------- | ------------: | -------------: | -------------: | --------------: |
| Create a work                                 |        10,279 |          5,599 |          8,682 |           3,176 |
| Save a chapter of 30 verses, new version      |         2,810 |             39 |          4,531 |             106 |
| Save a chapter of 30 verses, second version   |         2,760 |             32 |          4,562 |             113 |
| Edit one verse                                |         2,728 |            3.7 |          4,666 |              79 |
| Rewrite a chapter, 3 verses changed           |         2,737 |            5.9 |          4,788 |              83 |
| Add a link to Genesis                         |            13 |             13 |             80 |              80 |
| Delete a link                                 |           0.5 |            0.5 |            1.7 |             1.7 |
| Save the work's record, one attribute changed |         2,804 |            2.2 |          4,596 |              93 |
| Rename the work (50 chapters, 2 versions)     |        33,906 |         30,858 |         30,920 |          26,295 |
| Delete one version                            |           8.0 |            8.0 |            238 |             238 |
| Delete the work                               |        26,571 |         23,040 |         10,231 |           5,437 |

- **The write itself is 3–20× slower on Postgres for small edits** (80–110 ms against 4–40 ms): a Postgres save
  runs the loader's per-document functions in one transaction and keeps the derived tables, where MongoDB replaces
  one document.
- **The cache rebuild after a save is 2.7 s on MongoDB and 4.5 s on Postgres**, and it dominates both.
- **Rename and delete of a work are as fast or faster on Postgres** (a delete: 5 s against 23 s, where MongoDB scans
  the links for the title).

## Size on disk

|                |                                             MongoDB |                                                                                                                     Postgres |
| -------------- | --------------------------------------------------: | ---------------------------------------------------------------------------------------------------------------------------: |
| Whole database | 9.2 GB data + 5.7 GB indexes (25.9 GB uncompressed) |                                                                                                                      18.7 GB |
| Text           |               `texts`: 1.6 GB (3.4 GB uncompressed) | 13.5 GB: `string` 8.2, stored rendering 3.0, `string_style` 1.0, `chunk_edition` 0.8, markers and footnotes 0.3, `chunk` 0.2 |
| Links          |                    `links`: 0.4 GB + 1.1 GB indexes |                                                                        2.0 GB: `link_end` 1.1, `link` 0.5, `link_source` 0.4 |
| Structure      |                           `index` + `vstate`: 35 MB |                                                                                       `placement` 1.1 GB and the node tables |

The whole-database figures are not comparable: MongoDB's includes collections that were not moved (`django_cache`
3.2 GB, `linker_output` 1.7 GB, `marked_up_text_chunks` 0.3 GB) and `webpages` (6.0 GB with indexes), which Postgres
holds in about 0.3 GB.

## What performance round 2 changed (step 4)

Measured by the round itself on 2026-12-04 (`scripts/relational_text_model/round2_bench.py`), before the restart;
milliseconds, Postgres before and after the round, MongoDB for reference.

| Read                                    | Postgres before | Postgres after | MongoDB |
| --------------------------------------- | --------------: | -------------: | ------: |
| `TextChunk` chapter                     |            1.30 |           0.81 |    0.32 |
| `TextChunk` whole Berakhot, one edition |             112 |           14.4 |     4.7 |
| `/api/texts/Genesis.1`                  |              84 |           15.5 |    22.4 |
| `/api/v3/texts/Genesis.1`               |              90 |             70 |    18.8 |
| `LinkSet(Genesis 1)`                    |             798 |            709 |     302 |
| `/api/related/Genesis.1`                |           1,094 |            921 |     489 |
| `/api/links/Berakhot.2a?with_text=1`    |             584 |            425 |     932 |
| `/api/topics/moses` (mobile parameters) |           3,093 |            321 |     648 |
| `TocTree()`                             |           2,196 |            144 |     151 |

What it did is Decided 65 in `complete-model.md`: the rendered string of every chunk-edition is stored, character
offsets are stored as served, and several reads use fewer statements. Link reads, the `v3` text endpoint and the
table of contents with authors were left as they are.

## What this says about the experiment

- **Correctness holds and the speed is within a small multiple.** The old model can run on Postgres; as a face
  over a store shaped for something else it is slower on reads, most visibly on links.
- **The comparison flatters MongoDB's shape for these reads.** The old classes ask for what MongoDB stores as one
  document (a whole version, a link document). Postgres wins where the old code has to assemble an answer from many
  MongoDB reads, which is what a new API on the relational model would be designed around.
- **Not measured:** concurrent load, a production-sized Postgres with tuned memory, the read-through caches of
  production, MongoDB writes, and any new API written directly on the model.

Raw results: `step5/` beside the worktree backups (`m1–3.json`, `p1–3.json`, `w.json`, `sizes.json`).
