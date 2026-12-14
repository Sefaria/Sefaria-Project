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
