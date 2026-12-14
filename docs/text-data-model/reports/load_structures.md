# Load report: structures

Generated 2026-11-26 16:54:06 by `load_text_model` (run 14).
Scope: full library. Mode: load.
Duration: 17.2 min. Database size after the domain: 16 GB.

## Reconciliation

| Table                                                      |   Mongo | Postgres | Note                               |
| ---------------------------------------------------------- | ------: | -------: | ---------------------------------- |
| structure (default)                                        |   6,606 |    6,606 |                                    |
| structure (alternative)                                    |   1,239 |    1,239 |                                    |
| node (default structures)                                  |  28,526 |   28,526 |                                    |
| node kind reference (alt leaves + their numbered children) |  59,039 |   59,039 | 77 empty-string items are not rows |
| jagged_array_node                                          |         |   25,598 |                                    |
| node_level                                                 |         |   41,985 |                                    |
| dictionary_node                                            |         |        9 |                                    |
| linker_term                                                |   3,366 |    3,366 |                                    |
| lexicon                                                    |      11 |       11 |                                    |
| lexicon_entry                                              | 130,495 |  130,495 | entries of the lexicons in scope   |
| lexicon_entry with a chunk                                 |         |  121,695 |                                    |
| dictionary chunks (= sum of segment_count)                 | 129,414 |  129,414 |                                    |
| match_template                                             |         |   84,348 |                                    |
| ref_context_mutation                                       |         |    3,448 |                                    |

## Counters (this run)

| Counter                   |   Value |
| ------------------------- | ------: |
| lexicon_chunks            | 129,414 |
| lexicon_entries           | 130,495 |
| multi_segment_entries     |   2,712 |
| nodes                     |  89,528 |
| rows:chunk                |       0 |
| rows:dictionary_node      |       9 |
| rows:jagged_array_node    |  25,598 |
| rows:lexicon_entry        | 130,495 |
| rows:match_template       |  82,302 |
| rows:node_level           |  41,985 |
| rows:placement            | 129,414 |
| rows:ref_context_mutation |   3,448 |
| rows:schema_node          |   4,882 |
| rows:title                | 100,831 |
| works                     |   6,606 |

## Units

| Status | Units |   Rows | Seconds |
| ------ | ----: | -----: | ------: |
| done   | 6,620 | 619714 | 1,029.1 |

## Problems by code

3,210 problem rows. Full list: `SELECT * FROM text_model_migration.problem WHERE domain = 'structures' AND code = '<code>'`.

| Code                                       | Severity |  Rows | Units | Examples                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ------------------------------------------ | -------- | ----: | ----: | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `title_surrounding_whitespace`             | warning  | 2,525 |    77 | Yevamot/Chapters/6: {"lang": "en", "title": "'Chapter 7; Almanah LeKohen Gadol '"}<br>Sotah/Chapters/1: {"lang": "en", "title": "'Chapter 2; Hayah Mevi '"}<br>Tamid/Chapters/0: {"lang": "en", "title": "'Chapter 1; BiShloshah Mekomot '"}                                                                                                                                                                              |
| `title_contains_colon`                     | warning  |   379 |    35 | Sefer HaKanah/Topic/30: {"lang": "he", "title": "'כוונת ההודאות והברכות:'"}<br>Sefer HaKanah/Topic/53: {"lang": "he", "title": "'סוד של שם מ\"ב אותיות:'"}<br>Avodat HaKodesh//0: {"lang": "he", "title": "\"חלק א': בית נתיבות\""}                                                                                                                                                                                       |
| `sibling_title_duplicate`                  | warning  |   203 |    13 | Siddur Ashkenaz//1/4: {"lang": "he", "title": "קדיש יתום", "count": 3, "positions": [6, 8, 11]}<br>Siddur Ashkenaz//1/4: {"lang": "en", "title": "Mourner's Kaddish", "count": 3, "positions": [6, 8, 11]}<br>Otzar Midrashim//: {"lang": "en", "title": "Seventy Names of Metatron", "count": 2, "positions": [139, 174]}                                                                                                |
| `referenceable_sections_length`            | error    |    70 |    43 | Maadaney Yom Tov on Berakhot/Maadaney Yom Tov on Berakhot: {"depth": 1, "referenceableSections": [true, true]}<br>Divrey Chamudot on Berakhot/Divrey Chamudot on Berakhot: {"depth": 1, "referenceableSections": [true, true]}<br>Divrey Chamudot on Niddah/Divrey Chamudot on Niddah/default: {"depth": 1, "referenceableSections": [true, true]}                                                                        |
| `duplicate_sibling_key`                    | error    |     8 |     7 | Maadaney Yom Tov on Menachot/Maadaney Yom Tov on Menachot: {"key": "Hilchot Tefilin, Shimoosha Raba", "as": "Hilchot Tefilin, Shimoosha Raba#2"}<br>Siddur Ashkenaz/Siddur Ashkenaz/Shabbat/Musaf L'Shabbat: {"key": "Kaddish Yatom", "as": "Kaddish Yatom#2"}<br>Siddur Ashkenaz/Siddur Ashkenaz/Shabbat/Musaf L'Shabbat: {"key": "Kaddish Yatom", "as": "Kaddish Yatom#3"}                                              |
| `several_primary_titles`                   | warning  |     6 |     1 | toldot: {"lang": "he", "n": 2}<br>bechukotai: {"lang": "en", "n": 2}<br>chapter-1110: {"lang": "he", "n": 2}                                                                                                                                                                                                                                                                                                              |
| `duplicate_title`                          | warning  |     5 |     1 | nehemiah: {"lang": "en", "text": "Nechemyah"}<br>foreign-worship-and-customs-of-the-nations: {"lang": "en", "text": "Avoda Zara"}<br>shofar-sukkah-and-lulav: {"lang": "en", "text": "Shofar, Sukkah and Lulav"}                                                                                                                                                                                                          |
| `default_struct_missing`                   | error    |     4 |     4 | Yalkut Shimoni on Torah: 'Remez'<br>Yalkut Shimoni on Nach: 'Remez'<br>Terumat HaDeshen: 'Contents'                                                                                                                                                                                                                                                                                                                       |
| `headword_map_differs_from_entries`        | info     |     4 |     4 | Jastrow Dictionary: {"letters": 22, "differing": [{"letter": "ש", "stored": "Jastrow, שׁ", "derived": "Jastrow, ש"}]}<br>Sefer HaShorashim: {"letters": 22, "differing": [{"letter": "מ", "stored": "Sefer HaShorashim, מאד", "derived": "Sefer HaShorashim, מתלהלה"}]}<br>BDB Aramaic Dictionary: {"letters": 23, "differing": [{"letter": "שׁ", "stored": "BDB Aramaic, שְׁאֵל", "derived": "BDB Aramaic, שַׂבְּכָא"}]} |
| `entry_with_empty_headword`                | warning  |     2 |     1 | Halachic Terminology/55925f5efbfba21c01b3cef4: ''<br>Halachic Terminology/55925f5efbfba21c01b3cfeb: ''                                                                                                                                                                                                                                                                                                                    |
| `last_word_differs_from_entries`           | info     |     2 |     2 | BDB Dictionary: {"stored": "תִּשְׁעִים", "derived": "תִּשְׁעִים"}<br>BDB Aramaic Dictionary: {"stored": "תַּתְּנַי", "derived": "תַּתְּנַי"}                                                                                                                                                                                                                                                                              |
| `check_first_resolved_by_alt_title`        | warning  |     1 |     1 | Taanit/Taanit: {"stored": "Mishnah Taanit", "work": "Mishnah Ta'anit"}                                                                                                                                                                                                                                                                                                                                                    |
| `lexicon_index_title_points_at_other_work` | warning  |     1 |     1 | Animadversions by Elias Levita on Sefer HaShorashim: {"index_title": "Sefer HaShorashim", "dictionary_node_in": "Animadversions by Elias Levita on Sefer HaShorashim"}                                                                                                                                                                                                                                                    |
