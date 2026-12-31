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
