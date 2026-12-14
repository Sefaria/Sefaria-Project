# Load report: links

Generated 2026-11-26 08:45:20 by `load_text_model` (run 9).
Scope: full library. Mode: load.
Duration: 14.8 min. Database size after the domain: 16 GB.

## Reconciliation

| Table                          |      Mongo |   Postgres | Note                                                                                                                                                                                                          |
| ------------------------------ | ---------: | ---------: | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| link                           |  5,192,857 |  5,077,434 | this run: 5,077,655 loaded, 115,098 skipped (not loaded), 325 duplicates dropped (104 within a batch before loading + 221 found in the table afterwards; `links_loaded` still counts the 221), 0 out of scope |
| link_end                       | 10,385,714 | 10,154,868 |                                                                                                                                                                                                               |
| link_end with a chunk          |            |  9,578,153 |                                                                                                                                                                                                               |
| link_end with an anchor        |            |    576,715 |                                                                                                                                                                                                               |
| link_end_detail                |     58,554 |     52,916 | Mongo column = ends of links with charLevelData or type essay                                                                                                                                                 |
| link_type                      |         27 |         20 | 27 spellings -> 20 + unknown                                                                                                                                                                                  |
| link source map                |            |  5,077,434 |                                                                                                                                                                                                               |
| anchor                         |            |    185,352 |                                                                                                                                                                                                               |
| passage                        |     14,261 |     14,261 |                                                                                                                                                                                                               |
| match_template (passage)       |            |      2,046 |                                                                                                                                                                                                               |
| address_alias                  |     17,845 |     17,845 |                                                                                                                                                                                                               |
| term.anchor_id set             |         54 |         54 |                                                                                                                                                                                                               |
| ref cache rows (distinct refs) |            |  3,001,810 |                                                                                                                                                                                                               |

## Counters (this run)

| Counter                                                        |                                                                                        Value |
| -------------------------------------------------------------- | -------------------------------------------------------------------------------------------: |
| anchor_ends                                                    |                                                                                      576,863 |
| anchor_text_dropped                                            |                                                                                          469 |
| char_offsets_checked_unchanged                                 |                                                                                          502 |
| char_offsets_plain_equal                                       |                                                                                        2,943 |
| chunk_ends                                                     |                                                                                    9,578,447 |
| duplicate_links_dropped_in_table                               | 221 (of the 325 `problem:duplicate_link_dropped`; the other 104 were dropped within a batch) |
| end_details                                                    |                                                                                       52,916 |
| found_in_recovered_ids:only_version_with_text_at_all_sources   |                                                                                           23 |
| found_in_recovered_ids:single_version_of_source_work           |                                                                                           59 |
| found_in_recovered_links:only_version_with_text_at_all_sources |                                                                                        1,029 |
| found_in_recovered_links:single_version_of_source_work         |                                                                                          632 |
| links_loaded                                                   |                                                                                    5,077,655 |
| links_skipped:end_unresolved                                   |                                                                                      115,098 |
| links_skipped_end:node_has_no_text                             |                                                                                          725 |
| links_skipped_end:range_has_no_text                            |                                                                                        3,018 |
| links_skipped_end:ref_does_not_parse                           |                                                                                          438 |
| links_skipped_end:segment_has_no_text                          |                                                                                      111,870 |
| links_skipped_end:sheet_ref                                    |                                                                                           20 |
| passage_match_templates                                        |                                                                                        2,046 |
| problem:auto_coerced                                           |                                                                                       94,388 |
| problem:char_level_edition_not_found                           |                                                                                        9,804 |
| problem:char_level_text_missing                                |                                                                                          104 |
| problem:char_offsets_converted                                 |                                                                                       10,280 |
| problem:char_offsets_in_dibbur_hamatchil                       |                                                                                           35 |
| problem:char_offsets_inside_markup                             |                                                                                        2,004 |
| problem:char_offsets_out_of_range                              |                                                                                           87 |
| problem:duplicate_link_dropped                                 |                                                                                          325 |
| problem:link_end_unresolved                                    |                                                                                      115,098 |
| problem:self_link                                              |                                                                                        1,940 |
| problem:source_edition_not_found                               |                                                                                          616 |
| problem:source_edition_recovered                               |                                                                                        1,578 |
| ref_kind:chunk                                                 |                                                                                    2,772,684 |
| ref_kind:node                                                  |                                                                                        1,153 |
| ref_kind:range                                                 |                                                                                       83,640 |
| ref_kind:section                                               |                                                                                       48,410 |
| ref_kind:unresolved                                            |                                                                                       95,923 |
| ref_unresolved:node_has_no_text                                |                                                                                           32 |
| ref_unresolved:range_has_no_text                               |                                                                                        2,526 |
| ref_unresolved:ref_does_not_parse                              |                                                                                          151 |
| ref_unresolved:segment_has_no_text                             |                                                                                       93,200 |
| ref_unresolved:sheet_ref                                       |                                                                                           14 |
| rows:address_alias                                             |                                                                                       17,845 |
| rows:link                                                      |                                                                                    5,077,655 |
| rows:link_end                                                  |                                                                                   10,155,310 |
| rows:link_end_detail                                           |                                                                                       52,916 |
| rows:match_template                                            |                                                                                        2,046 |
| rows:passage                                                   |                                                                                       14,261 |
| type:''->None                                                  |                                                                                    2,146,132 |
| type:'allusion'->'allusion'                                    |                                                                                          751 |
| type:'commentary'->'commentary'                                |                                                                                    2,187,499 |
| type:'dibur_hamatchil'->'dibur_hamatchil'                      |                                                                                        1,651 |
| type:'ein mishpat / ner mitsvah'->'ein mishpat / ner mitsvah'  |                                                                                      118,751 |
| type:'ein mishpat'->'ein mishpat / ner mitsvah'                |                                                                                       21,554 |
| type:'ellucidation'->'ellucidation'                            |                                                                                           12 |
| type:'essay'->'essay'                                          |                                                                                          699 |
| type:'explication'->'explication'                              |                                                                                            2 |
| type:'law'->'law'                                              |                                                                                            1 |
| type:'liturgy'->'liturgy'                                      |                                                                                           13 |
| type:'mesorat hashas'->'mesorat hashas'                        |                                                                                       45,774 |
| type:'midrash'->'midrash'                                      |                                                                                        9,168 |
| type:'mishnah in talmud'->'mishnah in talmud'                  |                                                                                        2,390 |
| type:'none'->None                                              |                                                                                        1,928 |
| type:'parshanut'->'parshanut'                                  |                                                                                            5 |
| type:'quotation'->'quotation'                                  |                                                                                       28,173 |
| type:'quotation_auto'->'quotation'                             |                                                                                       11,544 |
| type:'quotation_auto_tanakh'->'quotation'                      |                                                                                       12,557 |
| type:'reference'->'reference'                                  |                                                                                      380,987 |
| type:'related passage'->'related'                              |                                                                                       16,331 |
| type:'related'->'related'                                      |                                                                                       18,167 |
| type:'sifrei mitzvot'->'sifrei mitzvot'                        |                                                                                       14,057 |
| type:'summary'->'summary'                                      |                                                                                            1 |
| type:'super commentary'->'super_commentary'                    |                                                                                        9,504 |
| type:'super_commentary'->'super_commentary'                    |                                                                                       15,382 |
| type:'targum'->'targum'                                        |                                                                                       34,726 |

## Units

| Status | Units |    Rows | Seconds |
| ------ | ----: | ------: | ------: |
| done   |   171 | 8111866 |   769.8 |

## Problems by code

132,791 problem rows. Full list: `SELECT * FROM text_model_migration.problem WHERE domain = 'links' AND code = '<code>'`.

| Code                               | Severity |    Rows | Units | Examples                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| ---------------------------------- | -------- | ------: | ----: | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `link_end_unresolved`              | error    | 115,098 |   101 | 516d01bfedbab43df9863798: {"refs": ["Bamidbar Rabbah 9:50", "Numbers 5:23"], "ends": [{"end": 0, "reason": "segment_has_no_text"}]}<br>51764e48edbab441fa20546f: {"refs": ["Deuteronomy 34:10", "Devarim Rabbah 11:11"], "ends": [{"end": 1, "reason": "segment_has_no_text"}]}<br>524bceb3edbab472182d3a4b: {"refs": ["Genesis 41:9", "Ibn Ezra on Genesis 41:9:2"], "ends": [{"end": 1, "reason": "segment_has_no_text"}]}                                         |
| `char_level_edition_not_found`     | warning  |   9,804 |     2 | 6121a820cd596b03e9e2bfd1: {"end": 1, "versionTitle": "Yalkut Shimoni on Torah", "language": "he"}<br>6121a820cd596b03e9e2bfd3: {"end": 1, "versionTitle": "Yalkut Shimoni on Torah", "language": "he"}<br>6121a821cd596b03e9e2bfd5: {"end": 1, "versionTitle": "Yalkut Shimoni on Torah", "language": "he"}                                                                                                                                                          |
| `char_offsets_inside_markup`       | warning  |   2,004 |     2 | 623b83296f741600362093f0: {"end": 1, "ref": "Siddur Sefard, Additional Prayers , Supplications After Prayers 3", "offsets": [1, 35], "length": 518}<br>623b832c6f74160036209404: {"end": 1, "ref": "Siddur Sefard, Chanukah, Menorah Lighting 26", "offsets": [1, 102], "length": 498}<br>623b832c6f74160036209406: {"end": 1, "ref": "Siddur Sefard, Chanukah, Menorah Lighting 35", "offsets": [9, 50], "length": 83}                                              |
| `self_link`                        | info     |   1,940 |    76 | 5146c879edbab43ea856fb6b: {"refs": ["Genesis 15:17", "Genesis 15:17"]}<br>515da366edbab4483c99ca3d: {"refs": ["Exodus 5:6", "Exodus 5:6"]}<br>51d96909edbab443a0c159ee: {"refs": ["Deuteronomy 3:25-26", "Deuteronomy 3:25-26"]}                                                                                                                                                                                                                                     |
| `source_edition_recovered`         | info     |   1,578 |    21 | 54b1db59fbfba21603f70b14: {"source_text_oid": "51b002cb8799930990f63d79", "rule": "only_version_with_text_at_all_sources"}<br>54b1db59fbfba21603f70b16: {"source_text_oid": "51b002cb8799930990f63d79", "rule": "only_version_with_text_at_all_sources"}<br>54b1db59fbfba21603f70b28: {"source_text_oid": "51b002cb8799930990f63d79", "rule": "only_version_with_text_at_all_sources"}                                                                               |
| `auto_coerced`                     | warning  |   1,000 |     4 | 53c825eefbfba203f63edcdc: {"auto": "0", "to": false}<br>53c95e64fbfba2123e598ccb: {"auto": "0", "to": false}<br>53ce7817fbfba215725c3a0f: {"auto": "0", "to": false}                                                                                                                                                                                                                                                                                                 |
| `source_edition_not_found`         | warning  |     616 |    17 | 4fde2db0edbab43f7f000037: {"source_text_oid": "66b36e9cda5d55c7123fd7df"}<br>4fde2db0edbab43f7f000041: {"source_text_oid": "66b36e9cda5d55c7123fd7df"}<br>4fe47ba7edbab46f1f000013: {"source_text_oid": "66b36e9cda5d55c7123fd7df"}                                                                                                                                                                                                                                  |
| `duplicate_link_dropped`           | warning  |     325 |    14 | 6319cf93b6084aa1cbef9753: {"kept": "6319cf92b6084aa1cbef9637", "targets": ["c66448", "c66453"], "where": "batch", "type": "reference", "auto": true}<br>6319cf94b6084aa1cbef97a5: {"kept": "6319cf94b6084aa1cbef9767", "targets": ["c66454", "c66457"], "where": "batch", "type": "reference", "auto": true}<br>6319cf94b6084aa1cbef97c7: {"kept": "6319cf94b6084aa1cbef9787", "targets": ["c66457", "c66458"], "where": "batch", "type": "reference", "auto": true} |
| `char_offsets_converted`           | info     |     200 |     3 | 589bf9c8d6e4a91161e332fd: {"end": 1, "from": [3, 80], "to": [0, 73]}<br>589bf9d9d6e4a91161e33301: {"end": 1, "from": [3, 85], "to": [0, 78]}<br>5f6877e665fa995325fc6a86: {"end": 1, "from": [3, 42], "to": [0, 35]}                                                                                                                                                                                                                                                 |
| `char_level_text_missing`          | warning  |     104 |     1 | 623bea9114bdd7799e218c96: {"end": 1, "ref": "Siddur Ashkenaz, Shabbat, Kabbalat Shabbat, Ana Bekoach 1", "edition_id": 385}<br>623bea9214bdd7799e218c98: {"end": 1, "ref": "Siddur Ashkenaz, Shabbat, Kabbalat Shabbat, Bameh Madlikin 9", "edition_id": 385}<br>623bea9214bdd7799e218c9a: {"end": 1, "ref": "Siddur Ashkenaz, Shabbat, Kabbalat Shabbat, Bameh Madlikin 9", "edition_id": 385}                                                                      |
| `char_offsets_out_of_range`        | warning  |      87 |     2 | 61023bf5c795231b79e36374: {"end": 1, "ref": "Tzror HaMor on Torah, Leviticus 26:8:1", "offsets": [1186, 1204], "length": 299}<br>61023e68c795231b79e368fc: {"end": 1, "ref": "Tzror HaMor on Torah, Leviticus 26:8:1", "offsets": [543, 561], "length": 299}<br>623b86f5240f5b584fe47f92: {"end": 1, "ref": "Siddur Sefard, Musaf 113", "offsets": [25, 134], "length": 86}                                                                                          |
| `char_offsets_in_dibbur_hamatchil` | warning  |      35 |     1 | 61023637c795231b79e3558f: {"end": 1, "ref": "Tzror HaMor on Torah, Deuteronomy 10:12:1", "offsets": [3, 47], "length": 2504}<br>61023688c795231b79e3568b: {"end": 1, "ref": "Tzror HaMor on Torah, Deuteronomy 22:6:1", "offsets": [10, 35], "length": 2165}<br>610236c0c795231b79e35743: {"end": 1, "ref": "Tzror HaMor on Torah, Deuteronomy 29:21:1", "offsets": [3, 19], "length": 2063}                                                                         |
