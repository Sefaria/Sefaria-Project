# Load report: resources

Generated 2026-11-26 04:16:09 by `load_text_model` (run 2).
Scope: full library. Mode: load, sample 20000.
Duration: 12.9 min. Database size after the domain: 8964 MB.

## Reconciliation

| Table                                  |     Mongo | Postgres | Note                                                                  |
| -------------------------------------- | --------: | -------: | --------------------------------------------------------------------- |
| website                                |       113 |      113 |                                                                       |
| webpage                                | 1,569,802 |   20,000 | kept sample of 20,000; the full pass is in 'Full pass vs kept sample' |
| manuscript                             |        44 |       44 |                                                                       |
| manuscript_page                        |    24,082 |   24,082 |                                                                       |
| media                                  |       378 |      378 |                                                                       |
| resource_target (media)                |     5,846 |    5,846 |                                                                       |
| note                                   |   114,791 |  114,791 |                                                                       |
| guide                                  |       106 |      106 |                                                                       |
| external_resource kind webpage         |           |   20,000 |                                                                       |
| resource_target of webpage             |           |  126,356 |                                                                       |
| external_resource kind manuscript_page |           |   24,082 |                                                                       |
| resource_target of manuscript_page     |           |   47,238 |                                                                       |
| external_resource kind media           |           |      378 |                                                                       |
| resource_target of media               |           |    5,846 |                                                                       |
| external_resource kind note            |           |  114,791 |                                                                       |
| resource_target of note                |           |  114,791 |                                                                       |
| external_resource kind guide           |           |      106 |                                                                       |
| resource_target of guide               |           |      897 |                                                                       |
| anchor (all, shared)                   |           |  185,352 |                                                                       |

## Counters (this run)

| Counter                |      Value |
| ---------------------- | ---------: |
| rows:anchor            |    408,970 |
| rows:external_resource |  1,707,950 |
| rows:guide             |        106 |
| rows:manuscript_page   |     24,082 |
| rows:media             |        378 |
| rows:note              |    114,791 |
| rows:resource_target   | 12,190,355 |
| rows:webpage           |  1,568,593 |

## Units

| Status | Units |    Rows | Seconds |
| ------ | ----: | ------: | ------: |
| done   |   434 | 1708107 |   687.2 |

## Problems by code

8,735 problem rows. Full list: `SELECT * FROM text_model_migration.problem WHERE domain = 'resources' AND code = '<code>'`.

| Code                                    | Severity |  Rows | Units | Examples                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| --------------------------------------- | -------- | ----: | ----: | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `webpage_ref_range_has_no_text`         | warning  | 1,500 |    24 | 5d167f526b8c7c00192a631e: {"ref": "Numbers 16:37-41", "position": 1, "reason": "range_has_no_text"}<br>5d172bc46b8c7c00192a6583: {"ref": "Midrash Mishlei 31:29-30", "position": 1, "reason": "range_has_no_text"}<br>5d1752e09adf2f00714c4269: {"ref": "Tosefta Shabbat 15:16-17", "position": 3, "reason": "range_has_no_text"}                                                                                                                             |
| `webpage_ref_segment_has_no_text`       | warning  | 1,500 |     7 | 5d166a9b944a650018139879: {"ref": "Shulchan Arukh, Choshen Mishpat 2:74", "position": 3, "reason": "segment_has_no_text"}<br>5d1675479adf2f00714c3f2c: {"ref": "Bereishit Rabbah 22:16", "position": 2, "reason": "segment_has_no_text"}<br>5d168511a3bc67001c887531: {"ref": "Mishnah Sanhedrin 6:7", "position": 9, "reason": "segment_has_no_text"}                                                                                                        |
| `webpage_without_website`               | info     | 1,500 |    53 | 6024c06865dc6c1b48e0e908<br>6024ea5cf04f63e0baf5e9a7<br>602b44f13dd5905d942c89cb                                                                                                                                                                                                                                                                                                                                                                              |
| `webpage_ref_does_not_parse`            | warning  | 1,409 |   114 | 5d1661dfe6b98e0019739e31: {"ref": "Jerusalem Talmud Horayot 3a:3", "position": 14, "reason": "ref_does_not_parse: PartialRefInputError"}<br>5d16e6099adf2f00714c41a9: {"ref": "Jerusalem Talmud Berakhot 6b", "position": 8, "reason": "ref_does_not_parse: PartialRefInputError"}<br>5d16e6099adf2f00714c41a9: {"ref": "Jerusalem Talmud Berakhot 6a", "position": 10, "reason": "ref_does_not_parse: PartialRefInputError"}                                 |
| `webpage_duplicate_url`                 | error    | 1,209 |   148 | 6959240e37dece1400bc3b9c: {"url": "https://jewishencyclopedia.com/articles/9588-lambert-mayer", "kept": "6959240ee0f01f5244f07371", "refs": 573}<br>695949c34875d0ec22cf2aff: {"url": "https://toravoda.org.il/tag/%D7%A4%D7%A8%D7%A9%D7%AA-%D7%AA%D7%96%D7%A8%D7%99%D7%A2/", "kept": "695949c327238e58383308b6", "refs": 2}<br>69597da7e9009c86056a6a42: {"url": "https://mevoot.michlala.edu/mavo.php?id=1", "kept": "69597a4c4e3e7e320e74f621", "refs": 4} |
| `webpage_without_last_updated`          | info     |   704 |     1 | 605dda261c362b55e8ccf15c<br>605df8c6a321014046c75a93<br>605e10d8dd596d2f9c2ce095                                                                                                                                                                                                                                                                                                                                                                              |
| `note_id_is_string`                     | info     |   269 |     1 | 54468840fbfba229a0d1bb1a<br>54468a01fbfba229a0d1bb1c<br>5449639efbfba2668109de9b                                                                                                                                                                                                                                                                                                                                                                              |
| `note_public_id_collision`              | error    |   180 |     1 | 54468840fbfba229a0d1bb1a: {"string_id": "54468840fbfba229a0d1bb1a", "new_public_id": "684583a07b9b11354657fb38"}<br>54468a01fbfba229a0d1bb1c: {"string_id": "54468a01fbfba229a0d1bb1c", "new_public_id": "e6498b53c00c98ff4d98b872"}<br>5449639efbfba2668109de9b: {"string_id": "5449639efbfba2668109de9b", "new_public_id": "ef57b9c0295602e1fe04954c"}                                                                                                      |
| `note_ref_segment_has_no_text`          | warning  |   170 |    25 | 7dd2a2a7715a0dce4b362121: {"ref": "Rashi on Chullin 122b:52:1", "position": 0, "reason": "segment_has_no_text"}<br>5b30146ca8cd8bf1b5affb50: {"ref": "Rashi on Keritot 12a:48:7", "position": 0, "reason": "segment_has_no_text"}<br>53afa0e6fbfba251110fc0d3: {"ref": "Psalms 145:22", "position": 0, "reason": "segment_has_no_text"}                                                                                                                       |
| `note_ref_does_not_parse`               | warning  |   129 |    10 | db744c53dd537ccf5a659b15: {"ref": "Ein Yaakov (Glick Edition) 2:23:4", "position": 0, "reason": "ref_does_not_parse: PartialRefInputError"}<br>2da77eb66f5bf48322ecb648: {"ref": "Pesach Haggadah 2:2", "position": 0, "reason": "ref_does_not_parse: PartialRefInputError"}<br>b2d465294cab1b9545e7749d: {"ref": "Pesach Haggadah 13:10", "position": 0, "reason": "ref_does_not_parse: PartialRefInputError"}                                               |
| `website_num_webpages_derived`          | info     |    99 |     1 | 60e56b141f6815174c7bda5c: {"value": 6090}<br>60e56b141f6815174c7bda5e: {"value": 1572}<br>60e56b141f6815174c7bda5f: {"value": 952}                                                                                                                                                                                                                                                                                                                            |
| `manuscript_page_ref_range_has_no_text` | warning  |    49 |     2 | 5fc4b91706eb3715c7e82caa: {"ref": "Nazir 33b", "position": 0, "reason": "range_has_no_text"}<br>5ff47be60d798f4778a77d33: {"ref": "Tamid 13a", "position": 0, "reason": "range_has_no_text"}<br>5ff47be80d798f4778a77e50: {"ref": "Tamid 3b", "position": 0, "reason": "range_has_no_text"}                                                                                                                                                                   |
| `note_ref_not_string`                   | error    |     6 |     1 | 50b520a5edbab46deaf512c0: {"ref": "False"}<br>50b90d27edbab47d456f38df: {"ref": "False"}<br>512125d5edbab45cfa9056cd: {"ref": "False"}                                                                                                                                                                                                                                                                                                                        |
| `note_ref_range_has_no_text`            | warning  |     6 |     4 | 556ebb15fbfba23cde1b0b5a: {"ref": "Likutei Moharan 2:11", "position": 0, "reason": "range_has_no_text"}<br>576c86e6d6e4a9632084ee46: {"ref": "Likutei Moharan 1:7", "position": 0, "reason": "range_has_no_text"}<br>5978c800d6e4a97619288e7e: {"ref": "Likutei Moharan 1:10", "position": 0, "reason": "range_has_no_text"}                                                                                                                                  |
| `webpage_ref_node_has_no_text`          | warning  |     3 |     3 | 64789b21d2a5131e32d42377: {"ref": "Teshuvot Maharit, II, Even HaEzer", "position": 18, "reason": "node_has_no_text"}<br>6a87e36d1d96208f806fc449: {"ref": "Teshuvot Maharit, II, Even HaEzer", "position": 1, "reason": "node_has_no_text"}<br>6a995ce73551b5524e404708: {"ref": "Teshuvot Maharit, II, Even HaEzer", "position": 19, "reason": "node_has_no_text"}                                                                                           |
| `manuscript_page_without_refs`          | info     |     2 |     1 | 5fbf9504be423ce3c086fb77<br>5fbf9504be423ce3c086fbf2                                                                                                                                                                                                                                                                                                                                                                                                          |

## Full pass vs kept sample

| Stream  | Rows processed (full pass) | Kept in the database | Dropped after verification |
| ------- | -------------------------: | -------------------: | -------------------------: |
| webpage |                  1,568,593 |               20,000 |                  1,548,593 |

Counters summed over all units of the full pass (exact; not affected by dropping rows):

| Counter                               |      Total |
| ------------------------------------- | ---------: |
| anchors_created_then_removed          |    396,943 |
| documents (all streams, not webpages) |  1,709,316 |
| duplicate_skipped                     |      1,209 |
| loaded                                |     24,082 |
| targets                               | 12,190,355 |
| targets_anchor                        |  5,640,505 |
| targets_chunk                         |  6,267,320 |
| targets_sheet                         |      1,531 |
| targets_unresolved                    |    280,999 |
| webpages_dropped                      |  1,548,593 |
| webpages_inserted                     |  1,568,593 |
| webpages_kept                         |     20,000 |

| Unit stream        | Seconds in units |
| ------------------ | ---------------: |
| guides             |                0 |
| manuscript_pages   |               28 |
| manuscripts        |                0 |
| media              |                0 |
| notes              |               18 |
| webpages           |              637 |
| webpages_long_urls |                3 |
| websites           |                0 |

## Exact problem counts of the full pass

Stored rows in `text_model_migration.problem` are capped at 1500 per code and run; these counts are exact.

| Code                                    | Exact count | Rows stored |
| --------------------------------------- | ----------: | ----------: |
| `webpage_ref_segment_has_no_text`       |     205,673 |       1,500 |
| `webpage_without_website`               |     190,965 |       1,500 |
| `webpage_ref_range_has_no_text`         |      73,560 |       1,500 |
| `webpage_ref_does_not_parse`            |       1,409 |       1,409 |
| `webpage_duplicate_url`                 |       1,209 |       1,209 |
| `webpage_without_last_updated`          |         704 |         704 |
| `note_id_is_string`                     |         269 |         269 |
| `note_public_id_collision`              |         180 |         180 |
| `note_ref_segment_has_no_text`          |         170 |         170 |
| `note_ref_does_not_parse`               |         129 |         129 |
| `website_num_webpages_derived`          |          99 |          99 |
| `manuscript_page_ref_range_has_no_text` |          49 |          49 |
| `note_ref_not_string`                   |           6 |           6 |
| `note_ref_range_has_no_text`            |           6 |           6 |
| `webpage_ref_node_has_no_text`          |           3 |           3 |
| `manuscript_page_without_refs`          |           2 |           2 |

## Timings and size

- Full pass over all 1,569,802 webpage documents (12.0 million refs, 12.19 million targets with the other kinds):
  **14.4 min** for the webpage stream (batches of 4,000 documents, sample mode with a VACUUM every 40 batches), 15.2 min
  for the whole run; 1,812 documents/s. Ref resolution: 220,390 distinct ref strings resolved (the cache hit 11.8 million
  times), about 5,000 resolutions/s once warm (the base resolver's linear range scan was replaced by a bisect).
  Everything else (websites, manuscripts and pages, media, guides, notes): 0.7 min.
- Database size: 5,294 MB before this work; 9,223 MB at the end, of which the other agent's links load is the larger
  part. This domain's tables (with indexes) in the final state: resource_target 360 MB (shared with ref-topic links),
  external_resource 83 MB, note 60 MB, webpage 34 MB, manuscript_page 7.8 MB, anchor 62 MB (shared). The peak
  during the pass stayed below 9.3 GB (guard `--max-db-gb 12`).

## What was kept, what was only checked

The database holds 20,000 webpages (the first 20,000 of the stream in `_id` order: the oldest pages) with 126,356 targets;
every one of the 1,568,593 migratable webpages was inserted and checked against all constraints and triggers
(`SET CONSTRAINTS ALL IMMEDIATE` per batch), then deleted. Of the 1,569,802 webpage documents in Mongo (`webpages` 1,549,795 + `webpages_long_urls` 20,007), 1,209 duplicate URLs were not
migrated and are flagged (1,569,802 - 1,209 = 1,568,593). (1,709,316 is the `documents` counter: all streams of the domain together, not webpages.) 12,021,583 webpage targets were generated: 6,267,320 chunks, 5,640,505 anchors, 1,531 sheet
targets (all notes and similar; webpages have a few), 280,999 unresolved (2.3%, all flagged and kept as `unresolved_ref`).
Anchors created for dropped rows were removed again (405,486); 5,000 stay for the kept rows.

## Owner decisions needed

1. **The 180 notes whose string `_id` equals another note's ObjectId** (R5): they get a generated public id. Alternative:
   drop the 164 that differ (older copies) or the 16 identical ones.
2. **Website `lastUpdated`** (1 website) has no column: not stored.
3. **Duplicate URLs** (1,209): newest kept, the others not migrated (their refs are not merged).
4. **Webpages to 205,673 refs of segments with no text and 73,560 of ranges with no text (2.3% of targets):** kept as
   `unresolved_ref`. If empty placeholder segments should become chunks, these resolve.
5. Webpages without a website: 190,965 (12%): `website_id` null.

## Comparison with the Sefaria models

`python -m text_model.migration.resources_compare` (seed 1). Webpages: 500 of the kept sample; manuscript pages: 500;
media: all 378 (5,846 entries); notes: 500. Result: **no field differs** except the items below.

- Webpages: `refs (meaning per position)` and `expandedRefs` differ for 1 of 500: the ref `Eight Chapters` (a whole complex
  text) is a node anchor, which covers 68 chunks; `Ref.all_segment_refs()` gives 67 (it misses one). The kept anchor is the
  complete subtree. `lastUpdated` compared in UTC. The cleaned title is compared with the connections-panel payload
  (`_webpage_client_contents_minimal`); `WebPage.client_contents()` itself never cleans titles (it reads a `_site_data` key
  that `contents()` does not carry), which is a Sefaria quirk, not a loader difference.
- Intentionally dropped or derived (not compared as stored data): `expandedRefs`, `expanded_refs`, `whitelisted`, site name
  and favicon (derived from the website), website `num_webpages`, all Mongo `_id`s except the note's `public_id`.

### Webpages (kept sample)

500 documents compared.

| Field                                                  | Compared | Differing | Example                                                                                                                                                                                                                                                   |
| ------------------------------------------------------ | -------: | --------: | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| articleSource                                          |      500 |         0 |                                                                                                                                                                                                                                                           |
| authors                                                |      500 |         0 |                                                                                                                                                                                                                                                           |
| client: cleaned description                            |      500 |         0 |                                                                                                                                                                                                                                                           |
| client: cleaned title (branding from website.policy)   |      500 |         0 |                                                                                                                                                                                                                                                           |
| client: domain                                         |      500 |         0 |                                                                                                                                                                                                                                                           |
| client: favicon                                        |      500 |         0 |                                                                                                                                                                                                                                                           |
| client: siteName                                       |      500 |         0 |                                                                                                                                                                                                                                                           |
| derived: expandedRefs == chunks covered by the targets |      500 |         0 |                                                                                                                                                                                                                                                           |
| derived: whitelisted                                   |      500 |         0 |                                                                                                                                                                                                                                                           |
| description                                            |      500 |         0 |                                                                                                                                                                                                                                                           |
| lastUpdated                                            |      500 |         0 |                                                                                                                                                                                                                                                           |
| linkerHits                                             |      500 |         0 |                                                                                                                                                                                                                                                           |
| refs (count and order)                                 |      500 |         0 |                                                                                                                                                                                                                                                           |
| refs (meaning per position)                            |      500 |         1 | `https://blogs.timesofisrael.com/maimonides-concealed-true-teachings/`: mongo `[('chunks', frozenset({145712})), ('chunks', frozenset({145308})), ('chunks', fr` vs pg `[('chunks', frozenset({145712})), ('chunks', frozenset({145308})), ('chunks', fr` |
| title                                                  |      500 |         0 |                                                                                                                                                                                                                                                           |
| type                                                   |      500 |         0 |                                                                                                                                                                                                                                                           |
| url                                                    |      500 |         0 |                                                                                                                                                                                                                                                           |

- `expandedRefs`, `whitelisted` and the site name/favicon are not stored on the webpage: they are derived (the check compares the derivation with Mongo's value).
- `lastUpdated` is compared as a naive UTC datetime. The webpage `_id` is not kept (decided: no other table keeps a Mongo id).
- `expandedRefs` check is `Mongo's segment refs that have text <= chunks covered by the targets` (ranges are clamped to chunks with text; Mongo's list also holds empty segments).

### Manuscript pages

500 documents compared.

| Field                                              | Compared | Differing | Example |
| -------------------------------------------------- | -------: | --------: | ------- |
| contained_refs (meaning per position)              |      500 |         0 |         |
| derived: expanded_refs == chunks of contained_refs |      500 |         0 |         |
| image_url                                          |      500 |         0 |         |
| manuscript.description                             |      500 |         0 |         |
| manuscript.he_description                          |      500 |         0 |         |
| manuscript.he_title                                |      500 |         0 |         |
| manuscript.license                                 |      500 |         0 |         |
| manuscript.source                                  |      500 |         0 |         |
| manuscript.title                                   |      500 |         0 |         |
| manuscript_slug                                    |      500 |         0 |         |
| page_id                                            |      500 |         0 |         |
| thumbnail_url                                      |      500 |         0 |         |

- `expanded_refs` is derived (not stored); `_id` is not kept. `manuscript.slug` is the key used to find the page.

### Media (all)

378 documents compared.

| Field                                                        | Compared | Differing | Example |
| ------------------------------------------------------------ | -------: | --------: | ------- |
| anchorRef (meaning)                                          |    5,846 |         0 |         |
| client: description                                          |    5,846 |         0 |         |
| client: description_he                                       |    5,846 |         0 |         |
| client: end_time (string in Mongo; str(numeric) equals it)   |    5,846 |         0 |         |
| client: license                                              |    5,846 |         0 |         |
| client: media_url                                            |    5,846 |         0 |         |
| client: source                                               |    5,846 |         0 |         |
| client: source_he                                            |    5,846 |         0 |         |
| client: source_site                                          |    5,846 |         0 |         |
| client: start_time (string in Mongo; str(numeric) equals it) |    5,846 |         0 |         |
| end_time as number                                           |    5,846 |         0 |         |
| media_type (not sent to clients)                             |      378 |         0 |         |
| number of ref entries                                        |      378 |         0 |         |
| start_time as number                                         |    5,846 |         0 |         |

- 5,846 per-ref entries compared. Times are `numeric` in Postgres: `str()` of the stored value reproduces Mongo's string exactly (trailing zeros included), so the API can keep serving strings.

### Notes

500 documents compared.

| Field           | Compared | Differing | Example |
| --------------- | -------: | --------: | ------- |
| _id (public_id) |      500 |         0 |         |
| anchorText      |      500 |         0 |         |
| one target      |      500 |         0 |         |
| owner           |      500 |         0 |         |
| public          |      500 |         0 |         |
| ref (meaning)   |      500 |         0 |         |
| text            |      500 |         0 |         |
| title           |      500 |         0 |         |
| type            |      500 |         0 |         |

- The 179 string-`_id` notes whose id equals another note's ObjectId string got a generated public id (flagged `note_public_id_collision`); they are not found by id here and are counted on the first line if sampled.
