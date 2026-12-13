# Load report: works

Generated 2026-11-26 18:55:08 by `load_text_model` (run 16).
Scope: full library. Mode: load.
Duration: 0.1 min. Database size after the domain: 16 GB.

## Reconciliation

| Table                                               | Mongo | Postgres | Note                                                                                                   |
| --------------------------------------------------- | ----: | -------: | ------------------------------------------------------------------------------------------------------ |
| term_scheme                                         |     3 |       10 | Mongo term_scheme documents; PG adds scheme values that have no document (problem term_scheme_created) |
| term + term_translation (+ section-name-only terms) | 2,781 |    2,781 | every Mongo term is a TERM, a TERM_TRANSLATION or a SECTION_NAME                                       |
| section_name                                        |       |       86 | distinct sectionNames of schema jagged-array nodes                                                     |
| category                                            | 1,268 |    1,268 |                                                                                                        |
| work                                                | 6,606 |    6,606 | indexes in scope (Sheet excluded)                                                                      |
| title (work-owned)                                  |       |   24,828 | root-node titles                                                                                       |
| title (term-owned)                                  |       |    2,182 |                                                                                                        |
| work_base_text                                      | 6,042 |    6,042 | entries naming no index are dropped and reported                                                       |

## Counters (this run)

| Counter                 |  Value |
| ----------------------- | -----: |
| rows:term_translation   |  1,933 |
| rows:title              | 31,257 |
| rows:work_base_text     |  6,042 |
| section_name_only_terms |      1 |
| section_names           |     86 |
| term_translation_titles |  4,245 |
| term_translations       |  1,933 |
| terms                   |    847 |

## Units

| Status | Units |  Rows | Seconds |
| ------ | ----: | ----: | ------: |
| done   |     4 | 48049 |     5.0 |

## Problems by code

50 problem rows. Full list: `SELECT * FROM text_model_migration.problem WHERE domain = 'works' AND code = '<code>'`.

| Code                                       | Severity | Rows | Units | Examples                                                                                                                                                                                                                                                                   |
| ------------------------------------------ | -------- | ---: | ----: | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `has_error_margin_differs_from_derivation` | info     |   20 |     1 | Mekhilta DeRabbi Shimon Ben Yochai: {"hasErrorMargin": null, "compDate": [200, 500]}<br>Weekday Siddur Chabad: {"hasErrorMargin": true, "compDate": [1803]}<br>On the Life of Moses: {"hasErrorMargin": null, "compDate": [-100, 0]}                                       |
| `base_text_title_as_written_kept`          | info     |    9 |     1 | Ben Yehoyada on Eduyot: {"written": "Eduyot", "work": "Mishnah Eduyot"}<br>Biur Halacha: {"written": "Shulchan Arukh, Orach_Chayim", "work": "Shulchan Arukh, Orach Chayim"}<br>Chiddushei HaRadal on Eikhah Rabbah: {"written": "Eichah Rabbah", "work": "Eikhah Rabbah"} |
| `dependence_case_variant_kept`             | info     |    7 |     1 | Targum Sheni on Esther: targum<br>Reshimot Shiurim on Sanhedrin: commentary<br>Reshimot Shiurim on Horayot: commentary                                                                                                                                                     |
| `term_scheme_created`                      | info     |    7 |     1 | targum_titles: scheme value without a term_scheme document<br>commentary_works: scheme value without a term_scheme document<br>toc_categories: scheme value without a term_scheme document                                                                                 |
| `empty_date`                               | info     |    3 |     1 | Weekday Siddur Chabad: {"field": "pubDate"}<br>The Jonathan Sacks Haggadah: {"field": "compDate"}<br>Midrash BeChiddush on Pesach Haggadah: {"field": "compDate"}                                                                                                          |
| `term_scheme_url_nulled`                   | info     |    3 |     1 | Urim VeTumim: http://localhost:8000<br>Guggenheimer Notes: https://jt4.cauldron.sefaria.org<br>Notes by Heinrich Guggenheimer on Jerusalem Talmud: https://www.sefaria.org                                                                                                 |
| `unknown_base_text_mapping_kept`           | warning  |    1 |     1 | Biur Halacha: commentary_increment_base_text_depth                                                                                                                                                                                                                         |
