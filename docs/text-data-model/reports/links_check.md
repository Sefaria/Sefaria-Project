# Links: Postgres vs Mongo comparison

Sample: 300 segment refs and 50 range / section refs taken from random link ends (seed 7). 0 sampled refs skipped (they do not resolve).

Mongo links returned by `LinkSet(ref)`: 115,243; Postgres links touching the refs: 111,256; compared field by field (same two targets and same Mongo `_id`): 111,255. Chunk text checks: 150 (13 with no text to check); anchor span checks: 37,887. Char offsets that differ from Mongo's (converted to plain text): 245 (expected rule `char_offsets_converted_to_plain_text`: an HTML offset becomes a plain-text offset, so it can only shrink; they are not counted as `detail_mismatch`).

| Difference                        | Count |
| --------------------------------- | ----: |
| `missing_in_pg_unresolved_end`    | 3,984 |
| `missing_in_pg_duplicate_dropped` |     4 |
| `missing_in_pg_unexplained`       |     0 |
| `extra_in_pg`                     |     1 |
| `position_mismatch`               |     0 |
| `type_mismatch`                   |     0 |
| `auto_mismatch`                   |     0 |
| `generated_by_mismatch`           |     0 |
| `inline_reference_mismatch`       |     0 |
| `found_in_edition_mismatch`       |   129 |
| `score_mismatch`                  |     0 |
| `detail_mismatch`                 |     0 |
| `chunk_text_mismatch`             |     0 |
| `anchor_span_mismatch`            |     0 |

### `missing_in_pg_unresolved_end` examples

- Midrash Lekach Tov on Song of Songs 2:2:1: 6962ecf562025ff468e685aa ['Hosea 14:16', 'Midrash Lekach Tov on Song of Songs 2:2:1']
- Numbers 33:1: 62037ee56bfddfbb310fed0c ['Numbers 1:1-36:13', 'The Five Books of Moses, by Everett Fox, Numbers, On the Book of Numbers and Its Structure 2-52']
- Numbers 33:1: 62037eea6bfddfbb310fed1e ['Numbers 33:1-56', 'The Five Books of Moses, by Everett Fox, Numbers, Part III; The Preparations for Conquest, The Wilderness Marches 2-3']
- Numbers 33:1: 620380ae713bd8cd388d3e57 ['Numbers 26:1-36:13', 'The Five Books of Moses, by Everett Fox, Numbers, Part III; The Preparations for Conquest 2-10']
- Numbers 33:1: 657ecc7b758c1dc532ec9431 ['Numbers 33:1', 'Steinsaltz on Numbers 33:1']
- Numbers 33:1: 68920d13987271d71e47bf73 ['Numbers 33:1', 'The Kehot Chumash; A Chasidic Commentary, Numbers 33:1:1']

### `missing_in_pg_duplicate_dropped` examples

- BDB, עַל² 1: 6319d38eb6084aa1cbf2823d ['BDB, יָשַׁב', 'BDB, עַל² 1']
- BDB, בְּרִית 1: 6319d052b6084aa1cbf02235 ['BDB, אוֹת', 'BDB, בְּרִית 1']
- Sefer HaChinukh 380:4: 5afece69e37da9001896313f ['Sefer HaChinukh 380:1-6', 'Sefer HaMitzvot, Positive Commandments 57:1']
- Megillah 15b: 695f9faa606cc33f111055b6 ['Likutei Halakhot, Choshen Mishpat, Laws of Deposit and Four Guards 2:3:1', 'Megillah 15b:7']

### `extra_in_pg` examples

- Jerusalem Talmud Eruvin 7:8:3: link 12710477 mongo 61a622f087f574a17ca6a8ca ends {0: 'c2683910', 1: 'r:6222:2683935:2683967'}

### `found_in_edition_mismatch` examples

- Sanhedrin 32b:8: 571f275ed6e4a90eb2480ec2 mongo 571f273ed6e4a90eb2480756 pg 61ed2fca96f74d2670d73d73
- Gur Aryeh on Shemot 30:34:1: 571f276ed6e4a90eb2481146 mongo 571f273ed6e4a90eb2480756 pg 61ed2fca96f74d2670d73d73
- Numbers 23:24: 54bd48eefbfba2173336ad38 mongo 53f18f45fbfba21e30182374 pg 66e82df3c7e2e536a2410e6e
- Numbers 23:24: 5bf3e30309271600b7255ec8 mongo 5bf3e2f809271600b7255a48 pg 5bf3f832d34167006f906dee
- Numbers 23:24: 5bf3d77fc413e90088905181 mongo 5bf3d750c413e90088904df4 pg 5bf3f832d34167006f906dee
- Leviticus 7:18: 5bf3e1aae1fc2200b9c5a734 mongo 5bf3e183bfb49d008760a3c3 pg 5bf3f832d34167006f906dee

## Notes (written by hand after the run)

- **Expected rule `char_offsets_converted_to_plain_text`.** Mongo's `startChar`/`endChar` count characters of the stored HTML
  string; Postgres counts characters of `string.plain_text` (Decided 46). One or both offsets can therefore be smaller. Before
  2026-11-26 the checker only recognised the case where the _start_ moved, so links whose start stayed put and whose end
  shrank were listed as `detail_mismatch`. The three that were listed: `623cd95f4a46ce97b0ae468e` (Psalms 99:1-9, Siddur Edot
  HaMizrach, Kabbalat Shabbat 6: Mongo end 82, Postgres 60; `<b></b><small></small>` = 22 characters before the end),
  `623beae0754c871b8363a4d1` (Psalms 48:2, Siddur Ashkenaz, Pitum Haketoret 3: end 88 vs 84; one `<br>` = 4 characters) and, on
  Proverbs 24, probably `623bcdf1405d432fed9c9c0a` (Proverbs 24:14, Siddur Sefard, Zemirot 44: end 26 vs 19; the only Proverbs 24
  link whose start is unchanged while its end changed). Over all 25,811 Mongo links with `charLevelData`, 10,280 differ this way
  (all shrink, none grow). 77 of them keep the start and change only the end. `compare_details` now returns "expected rule"
  for any char offset pair where only the offsets differ and neither grew; everything else is still `detail_mismatch`.
- **`extra_in_pg` (1, `61a622f087f574a17ca6a8ca`).** Mongo's `refs[1]` is `Jerusalem Talmud Eruvin 7:1:2-10:4` (a range across
  halachot) but its `expandedRefs1` only lists `7:10:1-3`, so `LinkSet("Jerusalem Talmud Eruvin 7:8:3")` does not return it.
  Postgres stores the whole range and so does touch 7:8:3. A Mongo `expandedRefs` limitation, not a loader error (inferred from
  the stored document, one case).
