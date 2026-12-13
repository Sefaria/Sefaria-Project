# Ref-topic link offsets that were not converted: study

Task B of the 2026-11-26 round, informational only (ruling D keeps the Mongo numbers in
`ref_topic_link.original_start_char` / `original_end_char`; no fix in this round). Read-only on Mongo and Postgres.
Scripts: the scratchpad scripts `offsets_study.py` (per-class sample from the problem log) and `offsets_study2.py`
(unbiased sample from the loaded table). Their logic is summarised here, they are not in the repo.

## Method

- **Population.** The 31,906 links with `original_start_char` set: every link with `charLevelData` whose offsets the
  loader could not convert (`text_model/migration/offsets.convert_offsets`).
- **Sample.** 1,500 drawn at random from that table (seed 5). Each was re-classified with the loader's own code against
  the loaded string. That gives 751 `in_footnote`, 457 `inside_markup`, 10 `out_of_range` and 282 with no string. The
  shares match the full counts (16,674 / 8,860 / 438 / 5,933).
- **Does it work today?** For each link, the raw segment string was read from Mongo `texts` today: the version named by
  `charLevelData.versionTitle` and `language`, navigated by node address and sections. The link "works today" when
  `html[startChar:endChar] == charLevelData.text`. This is exactly what a consumer slicing the HTML would get.
- **Earlier per-class sample.** A first pass (400 per class) sampled the problem log. The problem log is capped at 1,500
  rows per code, and the capped rows are the first ones inserted: all Jerusalem Talmud (Guggenheimer). That pass found
  0 working links in every class. The unbiased sample below supersedes it. It also corrects the line "all sampled
  non-convertible links were stale, none fresh" in `schema-reference.md` and `load_ref_topic_links.md` (both updated).

## Where the 31,906 come from

| Edition                                                                          |  Links |
| -------------------------------------------------------------------------------- | -----: |
| en, The Jerusalem Talmud, translation and commentary by Heinrich W. Guggenheimer | 20,418 |
| (no edition: version title no longer exists, or a non-segment ref)               |  5,909 |
| en, The Sefaria Sulam, 2023                                                      |  4,736 |
| he, The Jerusalem Talmud, edition by Heinrich W. Guggenheimer                    |    521 |
| en, William Davidson Edition - English                                           |    145 |
| en, The Contemporary Torah, JPS 2006                                             |     88 |
| he, Wikisource Talmud Bavli                                                      |     64 |
| other (4 editions)                                                               |     25 |

## Per class

| Class                                                                         |  Total |                     Sampled |      (1) Works today | Broken: text occurs once in today's string | Broken: several times | Broken: absent |
| ----------------------------------------------------------------------------- | -----: | --------------------------: | -------------------: | -----------------------------------------: | --------------------: | -------------: |
| `in_footnote`                                                                 | 16,674 |                         751 |        **166 (22%)** |                                        302 |                   282 |              1 |
| `inside_markup`                                                               |  8,860 |                         457 |             1 (0.2%) |                                        210 |                   242 |              4 |
| `out_of_range`                                                                |    438 | 10 (+400 in the first pass) |                    0 |                                          3 |                     3 |              4 |
| `bad_offsets`                                                                 |      1 |                           1 |   0 (endChar is -46) |                                          1 |                     0 |              0 |
| no string (`charleveldata_edition_not_found` 5,909, `_on_non_segment_ref` 24) |  5,933 |                         282 | n/a: no string today |                                            |                       |                |
| `in_dibbur_hamatchil`                                                         |      0 |                             |                      |                                            |                       |                |

### in_footnote (16,674)

1. **Works today: about 22%** (166 of 751; roughly 3,700 links if the share holds). All 166 fall wholly inside one
   footnote body (`<i class="footnote">...</i>`, nesting-aware). The examples are Sefaria Sulam footnotes on Zohar terms
   such as `<i>Atzilut</i>`, `<i>partzuf</i>`, "sefira" and "head". The other 78% are stale Guggenheimer Yerushalmi links. Their
   old offset now lands in a footnote, for example "Rebbi Mana" stored at 197 is at 221 today.
2. **Why no plain_text offset.** Footnote markers and bodies are not part of the segment's `plain_text`. A body is its
   own STRING row, referenced from the segment's footnote row. A span inside a footnote has no position in the segment
   string, so the sentinel conversion drops it.
3. **What it would take.** For the fresh ones: target the footnote's STRING (`resource_target` or a new
   `footnote_string_id`) and convert the offsets relative to that body's `plain_text`. This is the same conversion with
   the body as the html. It needs one more column, or a target that may point at a footnote string. The stale ones
   cannot be fixed by offset arithmetic. Text search would relocate the 302/585 where the text occurs once in today's
   string, which would still have to be checked for being in the segment or in a footnote.

### inside_markup (8,860)

1. **Works today: 1 of 457.** That one is not a real hit. The span is the word "Joshua" inside the attribute
   `data-ref="Joshua 20:1"` of an `<a class="refLink">`, so it slices correctly but points into a tag. Everything else is stale:
   almost all Guggenheimer Yerushalmi, where the text was re-edited (footnotes and ref links added) after the links were
   made.
2. **Why no plain_text offset.** A boundary sits inside a tag (`<...>`) or an entity (`&...;`). There is no
   character of `plain_text` there.
3. **What it would take.** Snapping to the nearest text boundary (start forward, end back) is mechanically easy but
   does not help. On the stale links it snaps to the wrong words, and on the one working link it snaps to an empty span.
   Recovery would need text search. That works for 210/456 (text once in today's string). The 242 with several
   occurrences need a nearest-to-old-offset or context rule, and 4 are gone.

### out_of_range (438), bad_offsets (1)

1. **Works today: 0.** These are stale: the string got shorter (the end is beyond the current length). The one bad
   offset has endChar -46.
2. They have no position in the current string at all.
3. Only text search could recover them: 3 of 10 sampled occur once, 4 not at all. The first pass gave 186/400 once,
   110 several, 104 absent.

### no string (5,933)

1. **Nothing to slice today.** The version title no longer exists, for example "The Five Books of Moses, by Everett
   Fox" (en) and "William Davidson Edition - Vocalized Punctuated Aramaic". Or the ref is a range or a section (24).
2. There is no string to convert against.
3. Re-anchoring to the version that replaced it would need a mapping of old version titles to editions. Out of scope.

## (4) Where the offsets are consumed

- **Server**
  - `sefaria/model/topic.py:1287-1291`: `RefTopicLink._pre_save` uses `charLevelData.startChar/endChar/versionTitle/
language` in the duplicate-check query. This is a write-path identity, not a display use.
  - `sefaria/model/text.py:4601`: `Ref.topiclinkset()` _excludes_ links with `charLevelData` unless
    `with_char_level_links=True`. No caller passes True. `helper/topic.py:556` and `helper/vector/embed_library_to_pgvector.py:292`
    use the default.
  - `sefaria/helper/topic.py:90-107` (topic API, `get_topic`): ref links go out as `l.contents()`, so `charLevelData`
    is passed through to the API response as-is.
- **Writers**
  - `scripts/import_named_entities.py:278-286` (the Yerushalmi named-entity import, the source of the Guggenheimer
    links).
  - `scripts/ImportAshlagTopics.py:309` (the Sulam links).
  - `scripts/catch_refs_yerushalmi_translation.py`.
- **Client.** No reader of `charLevelData`, `startChar` or `endChar` in `static/js`. The `startChar` hits in
  `static/js/linker.v3/main.js` and `sefaria/model/linker` belong to the find-refs API, which is unrelated.
- **Mobile** (`<Mobile>`, `git grep -i "charLevelData\|startChar"`): no hits.

So nothing renders these offsets today. They are carried through the topic API and used as part of a write-time
duplicate key.

## What the loader does with them now

- `start_offset` / `end_offset` are null.
- `matched_text` (the plain form of `charLevelData.text`) and the edition (`resource_target.edition_id`) are kept,
  except that the edition is null for the no-string class.
- The Mongo HTML numbers are kept in `ref_topic_link.original_start_char` / `original_end_char` (ruling D; 31,906 rows).
- A problem row is written per link, capped at 1,500 rows per code. The full counts are in `load_ref_topic_links.md`.
- Converted offsets (482,625, of which 63,837 are stale) are unchanged.

## Summary for a ruling (not needed this round)

- The only fresh, recoverable group is **in_footnote on Sefaria Sulam**: about a fifth of the class, roughly 3,700 links.
  Keeping it needs a footnote-string target plus a body-relative offset.
- Everything else is stale, mostly Guggenheimer Yerushalmi. Offsets cannot fix it; text-search relocation would succeed
  for about half.
