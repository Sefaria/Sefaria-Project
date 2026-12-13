# Load report: ref_topic_links

Generated 2026-11-26 08:50:53 by `load_text_model` (run 9).
Scope: full library. Mode: load.
Duration: 5.3 min. Database size after the domain: 16 GB.

## Reconciliation

| Table                                 |   Mongo | Postgres | Note |
| ------------------------------------- | ------: | -------: | ---- |
| ref_topic_link                        | 788,111 |  787,800 |      |
| ref_topic_link to library text        | 685,714 |  685,411 |      |
| ref_topic_link to sheets              | 102,397 |  102,389 |      |
| ref_topic_link with charLevelData     | 514,761 |  514,531 |      |
| of which offsets converted            |         |  482,625 |      |
| ref_topic_link_description            |  17,234 |   17,234 |      |
| external_resource kind ref_topic_link |         |  787,800 |      |
| topics with parasha_anchor_id         |      71 |       71 |      |
| work_author                           |   6,030 |    6,030 |      |
| topic_stat                            |  40,659 |   40,658 |      |
| anchor (all, shared)                  |         |  185,352 |      |

## Counters (this run)

| Counter                         |   Value |
| ------------------------------- | ------: |
| rows:external_resource          | 787,800 |
| rows:ref_topic_link             | 787,800 |
| rows:ref_topic_link_description |  17,234 |
| rows:resource_target            | 787,800 |
| rows:work_author                |   6,030 |

## Units

| Status | Units |   Rows | Seconds |
| ------ | ----: | -----: | ------: |
| done   |   266 | 834559 |   300.7 |

## Problems by code

9,481 problem rows. Full list: `SELECT * FROM text_model_migration.problem WHERE domain = 'ref_topic_links' AND code = '<code>'`.

| Code                                            | Severity |  Rows | Units | Examples                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ----------------------------------------------- | -------- | ----: | ----: | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `charleveldata_edition_not_found`               | warning  | 1,500 |    37 | 61ba16529f0d0f292e99eb45: {"versionTitle": "William Davidson Edition - Vocalized Punctuated Aramaic", "language": "he", "work_id": 105}<br>61ba16529f0d0f292e99eb60: {"versionTitle": "William Davidson Edition - Vocalized Punctuated Aramaic", "language": "he", "work_id": 105}<br>61ba16529f0d0f292e99eb66: {"versionTitle": "William Davidson Edition - Vocalized Punctuated Aramaic", "language": "he", "work_id": 105}             |
| `ref_topic_link_offsets_in_footnote`            | warning  | 1,500 |     5 | 61ba16519f0d0f292e984b89: {"startChar": 197, "endChar": 207, "text": "Rebbi Mana", "string_length": 3776}<br>61ba16519f0d0f292e984b8f: {"startChar": 3628, "endChar": 3640, "text": "Rebbi Ismael", "string_length": 3792}<br>61ba16519f0d0f292e984b91: {"startChar": 3865, "endChar": 3877, "text": "Rebbi Simeon", "string_length": 9062}                                                                                               |
| `ref_topic_link_offsets_inside_markup`          | warning  | 1,500 |     7 | 61ba16519f0d0f292e984b82: {"startChar": 2852, "endChar": 2858, "text": "Israel", "string_length": 6517}<br>61ba16519f0d0f292e984b85: {"startChar": 626, "endChar": 638, "text": "Rebbi Abbahu", "string_length": 812}<br>61ba16519f0d0f292e984b98: {"startChar": 949, "endChar": 964, "text": "Rebbi Mar Uqban", "string_length": 1386}                                                                                                   |
| `ref_topic_link_offsets_stale`                  | warning  | 1,500 |     2 | 61ba16519f0d0f292e984b7e: {"startChar": 108, "endChar": 123, "text": "רִבִּי יוֹחָנָן", "now_at_offsets": "ִבִּי יוֹחָנָן "}<br>61ba16519f0d0f292e984b7f: {"startChar": 1174, "endChar": 1195, "text": "Rebbi Joshua ben Levi", "now_at_offsets": "shame. How did he sho"}<br>61ba16519f0d0f292e984b83: {"startChar": 110, "endChar": 125, "text": "רִבִּי אַבָּהוּ", "now_at_offsets": "ּי בְשֵׁם רִבִּ"}                                |
| `ref_topic_link_unambiguous_topic_missing`      | warning  | 1,500 |    40 | 61ba16519f0d0f292e9854be: {"unambiguousToTopic": "'rabbi-hanina-of-tzipori'", "how": "missing"}<br>61ba16519f0d0f292e985894: {"unambiguousToTopic": "'menasseh-(son-of-jacob)'", "how": "missing"}<br>61ba16519f0d0f292e9873ab: {"unambiguousToTopic": "'rebbi-zeura'", "how": "missing"}                                                                                                                                                 |
| `ref_topic_link_ref_segment_has_no_text`        | warning  |   814 |    70 | 5e24932d7573bc152edca1dd: {"ref": "Shulchan Arukh, Choshen Mishpat 74:8", "reason": "segment_has_no_text"}<br>5e2493657573bc152edcad9e: {"ref": "Eruvin 21a:25", "reason": "segment_has_no_text"}<br>5e2493847573bc152edcb450: {"ref": "Yoma 79a:5", "reason": "segment_has_no_text"}                                                                                                                                                     |
| `ref_topic_link_offsets_out_of_range`           | warning  |   438 |    68 | 61ba16519f0d0f292e984b88: {"startChar": 710, "endChar": 728, "text": "כְּרִבִּי יוֹחָנָן", "string_length": 722}<br>61ba16519f0d0f292e984cf9: {"startChar": 225, "endChar": 232, "text": "דָּוִֽד", "string_length": 219}<br>61ba16519f0d0f292e984d2b: {"startChar": 946, "endChar": 975, "text": "כְּרִבִּי שִׁמְעוֹן שְׁזוּרִי", "string_length": 971}                                                                                  |
| `ref_topic_link_ref_range_has_no_text`          | warning  |   317 |    40 | 5e2493417573bc152edca525: {"ref": "Tur, Choshen Mishpat 427", "reason": "range_has_no_text"}<br>5e2493c67573bc152edcc38a: {"ref": "Sotah 23a:14-15", "reason": "range_has_no_text"}<br>5e2494af7573bc152edcf572: {"ref": "Ohr Chadash 1:15", "reason": "range_has_no_text"}                                                                                                                                                               |
| `ref_topic_link_topic_missing`                  | error    |   311 |   131 | 5e2495827573bc152edd2d74: {"toTopic": "'menasseh-(son-of-jacob)'", "how": "missing", "ref": "Genesis 41:51"}<br>5e2495827573bc152edd2d75: {"toTopic": "'menasseh-(son-of-jacob)'", "how": "missing", "ref": "Numbers 32:33-41"}<br>5e2495827573bc152edd2d76: {"toTopic": "'menasseh-(son-of-jacob)'", "how": "missing", "ref": "Deuteronomy 33:17"}                                                                                       |
| `ref_topic_link_ref_does_not_parse`             | warning  |    72 |    23 | 5e24949d7573bc152edcf340: {"ref": "Tanna DeBei Eliyahu Zuta, Seder Eliyahu Zuta 2:1", "reason": "ref_does_not_parse: PartialRefInputError"}<br>5e24949d7573bc152edcf341: {"ref": "Tanna DeBei Eliyahu Zuta, Seder Eliyahu Zuta 5:1", "reason": "ref_does_not_parse: PartialRefInputError"}<br>5e24949d7573bc152edcf342: {"ref": "Tanna DeBei Eliyahu Zuta, Seder Eliyahu Zuta 9:1", "reason": "ref_does_not_parse: PartialRefInputError"} |
| `charleveldata_on_non_segment_ref`              | warning  |    24 |    16 | 61ba16519f0d0f292e987b3d: {"target": "unresolved", "ref_work": 5179}<br>61ba16519f0d0f292e988d62: {"target": "unresolved", "ref_work": 5155}<br>61ba16519f0d0f292e989e7b: {"target": "unresolved", "ref_work": 5178}                                                                                                                                                                                                                      |
| `ref_topic_link_unambiguous_topic_via_old_slug` | info     |     4 |     4 | 61ba16539f0d0f292e9b49ec: {"unambiguousToTopic": "milcah1"}<br>61ba16539f0d0f292e9babb5: {"unambiguousToTopic": "milcah1"}<br>61ba16539f0d0f292e9bfc35: {"unambiguousToTopic": "milcah1"}                                                                                                                                                                                                                                                 |
| `ref_topic_link_offsets_bad_offsets`            | warning  |     1 |     1 | 61ba16559f0d0f292e9ead47: {"startChar": 35, "endChar": -46, "text": "ר\"ש", "string_length": 84}                                                                                                                                                                                                                                                                                                                                          |

## Full pass vs kept sample

Counters summed over all units of the full pass (exact; not affected by dropping rows):

| Counter                                   |   Total |
| ----------------------------------------- | ------: |
| authors_in_mongo                          |   6,030 |
| descriptions                              |  17,234 |
| documents                                 | 788,111 |
| links_inserted                            | 787,800 |
| not_migrated_topic_missing                |     311 |
| offsets_bad_offsets                       |       1 |
| offsets_converted_fresh                   | 418,788 |
| offsets_converted_stale                   |  63,837 |
| offsets_in_footnote                       |  16,674 |
| offsets_inside_markup                     |   8,860 |
| offsets_not_converted_no_string           |   5,933 |
| offsets_out_of_range                      |     438 |
| parasha_anchors_set                       |      71 |
| parasha_topics_in_mongo                   |      71 |
| targets_anchor                            |  43,862 |
| targets_chunk                             | 640,346 |
| targets_sheet                             | 102,389 |
| targets_unresolved                        |   1,203 |
| topic_stat_differs_from_stored_numSources |       0 |
| topic_stat_rows                           |  40,658 |
| with_char_level_data                      | 514,531 |
| work_author_rows                          |   6,030 |

| Unit stream     | Seconds in units |
| --------------- | ---------------: |
| links           |              281 |
| parasha_anchors |               15 |
| topic_stat      |                3 |
| work_author     |                1 |

## Exact problem counts of the full pass

Stored rows in `text_model_migration.problem` are capped at 1500 per code and run; these counts are exact.

| Code                                            | Exact count | Rows stored |
| ----------------------------------------------- | ----------: | ----------: |
| `ref_topic_link_offsets_stale`                  |      63,837 |       1,500 |
| `ref_topic_link_offsets_in_footnote`            |      16,674 |       1,500 |
| `ref_topic_link_offsets_inside_markup`          |       8,860 |       1,500 |
| `ref_topic_link_unambiguous_topic_missing`      |       8,488 |       1,500 |
| `charleveldata_edition_not_found`               |       5,909 |       1,500 |
| `ref_topic_link_ref_segment_has_no_text`        |         814 |         814 |
| `ref_topic_link_offsets_out_of_range`           |         438 |         438 |
| `ref_topic_link_ref_range_has_no_text`          |         317 |         317 |
| `ref_topic_link_topic_missing`                  |         311 |         311 |
| `ref_topic_link_ref_does_not_parse`             |          72 |          72 |
| `charleveldata_on_non_segment_ref`              |          24 |          24 |
| `ref_topic_link_unambiguous_topic_via_old_slug` |           4 |           4 |
| `ref_topic_link_offsets_bad_offsets`            |           1 |           1 |

## Timings and size

- Full load: **4.2 min** (4.0 min for the 788,111 links in 263 units of 3,000; 192,590 distinct refs resolved, 595,281
  cache hits), plus the parasha anchors (0.2 min), `work_author` and `topic_stat` (seconds). 3,266 links/s.
- This domain's rows: ref_topic_link 296 MB with indexes, resource_target 360 MB (shared with `resources`),
  ref_topic_link_description 12 MB. Database at the end of the run: 7.8 GB (the links agent was loading at the same time).

## Migrated vs not migrated

787,800 of 788,111 links migrated. **311 are not**: their `toTopic` is not a topic and has no `_old_slug`
(`menasseh-(son-of-jacob)`, `hebron-(son-of-kehat)`, `zipporah`, `michiyahu`, `the-name-of--hosts`), and `topic_id` is
NOT NULL. Owner ruling needed (T1). 685,411 text targets (685,714 in Mongo minus those 303 that were skipped) and 102,389
sheet targets (102,397 minus 8).

## Offsets (Decided items 45, 46): results over all 514,761 links with `charLevelData`

| Outcome                                                                              |   Links |
| ------------------------------------------------------------------------------------ | ------: |
| Offsets converted, raw slice equals the stored text (fresh)                          | 418,788 |
| Offsets converted, raw slice differs (stale, flagged `ref_topic_link_offsets_stale`) |  63,837 |
| Not convertible: stale offset lands inside a footnote (`_in_footnote`)               |  16,674 |
| Not convertible: stale offset lands inside a tag or entity (`_inside_markup`)        |   8,860 |
| Not convertible: beyond the current string (`_out_of_range`)                         |     438 |
| Not convertible: negative/inverted offsets (`_bad_offsets`)                          |       1 |
| Version title no longer exists, so no string (`charleveldata_edition_not_found`)     |   5,909 |
| Ref is a range, section or unresolved (`charleveldata_on_non_segment_ref`)           |      24 |

Stale in all: 89,810 = 17.5% (the doc's sample said about 15%). Not convertible (offsets stored null, `matched_text`
kept, the Mongo HTML numbers kept in `original_start_char` / `original_end_char`, Decided item 50): 25,973 + 5,909 + 24
= 31,906 links (6%). An earlier sample of 600 taken from the capped problem rows (all Jerusalem Talmud) found none fresh;
an unbiased sample of 1,500 of the 31,906 corrects that: **166 of 751 `_in_footnote` links are fresh** (whole span
inside one footnote body; the examples are Sefaria Sulam footnotes), every other sampled class is stale or has no string. Study:
[`ref_topic_link_offsets_study.md`](ref_topic_link_offsets_study.md).

## Other data findings

- `user_votes` is an average (non-integral) on 6,029 links: stored in `ranking_scores`, column null (T2).
- `unambiguousToTopic` is no topic on 8,488 links (12 slugs, e.g. `rav-yosef` 5,677, `rabbi-chanina` 1,946): null, flagged.
- 4 further links map through `_old_slug` (`milcah1`).
- Refs to segments or ranges with no text: 814 + 317; 72 unparseable (`Tanna DeBei Eliyahu Zuta`): `unresolved_ref`.
- `topic_stat`: 40,655 rows, 0 topics differ from Mongo's stored `numSources`/`numSourceSheets` (rule check: the rule
  reproduces the stored numbers exactly).
- Topics in Mongo not in Postgres (4: an empty slug and 3 very long slugs) are the topics loader's, not this domain's.

## Comparison with the Sefaria model

`RefTopicLink.contents()` against Postgres, 1,000 links (589 with charLevelData including all kinds of status, 200+ sheet
links, the rest random):

1,000 documents compared.

| Field                                                                  | Compared | Differing | Example                                                                                                  |
| ---------------------------------------------------------------------- | -------: | --------: | -------------------------------------------------------------------------------------------------------- |
| charLevelData offsets converted                                        |       38 |        38 | `61ba16529f0d0f292e9933cb`: mongo `True` vs pg `False`                                                   |
| charLevelData present                                                  |    1,000 |         0 |                                                                                                          |
| charLevelData.language                                                 |      595 |         8 | `61ba16559f0d0f292e9e19e1`: mongo `he` vs pg `None`                                                      |
| charLevelData.text (plain form of the stored text)                     |      595 |         0 |                                                                                                          |
| charLevelData.versionTitle (edition title; merged editions may differ) |      595 |         8 | `61ba16559f0d0f292e9e19e1`: mongo `William Davidson Edition - Vocalized Punctuated Aramaic` vs pg `None` |
| dataSource                                                             |    1,000 |         0 |                                                                                                          |
| descriptions                                                           |    1,000 |         0 |                                                                                                          |
| expandedRefs (derived, not stored): chunks of the ref                  |    1,000 |         0 |                                                                                                          |
| fresh: plain slice == matched text                                     |      491 |         0 |                                                                                                          |
| fresh: round trip to HTML offsets == Mongo startChar/endChar           |      491 |        16 | `63c9623f1da851a4a57f1dd1`: mongo `(1182, 1193)` vs pg `(1185, 1189)`                                    |
| generatedBy                                                            |    1,000 |         0 |                                                                                                          |
| isJudgementCall                                                        |    1,000 |         0 |                                                                                                          |
| is_sheet (implied by sheet_id)                                         |    1,000 |         0 |                                                                                                          |
| linkType                                                               |    1,000 |         0 |                                                                                                          |
| one target                                                             |    1,000 |         0 |                                                                                                          |
| order (rebuilt from columns + ranking_scores)                          |    1,000 |         0 |                                                                                                          |
| ref (meaning)                                                          |    1,000 |         0 |                                                                                                          |
| stale: link flagged (raw slice != stored text)                         |       66 |         0 |                                                                                                          |
| topic (toTopic)                                                        |    1,000 |         0 |                                                                                                          |
| unambiguousToTopic                                                     |    1,000 |         5 | `61ba16559f0d0f292e9e18f7`: mongo `rav-yosef` vs pg `None`                                               |

- Fresh links whose offsets came back to exactly Mongo's HTML offsets: 475; to a different pair of HTML offsets that mark the same plain text (tags at the edges of the match): 16.
- Intentionally not stored: `expandedRefs` (derived), `is_sheet` (implied by `sheet_id`), `class` (two tables), `_id` is `public_id`.
- `versionTitle` comes from the edition title: editions that merged several version titles (decision file) show the canonical title.

Reading the differences: `charLevelData offsets converted` (38) are the non-convertible links above; `language` /
`versionTitle` (8) are links whose edition no longer exists; `unambiguousToTopic` (5) are the dangling slugs; the 16 round
trips that differ give an equivalent pair of HTML offsets (the Mongo match includes tags at its edges). Everything else
(topic, link type, data source, generatedBy, judgement flag, `order` rebuilt from the columns, ref meaning, sheet links,
descriptions, text) matches in all 1,000.
