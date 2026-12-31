# Load report: word_forms

Generated 2026-12-10 04:47:52 by `load_text_model` (run 22).
Scope: full library. Mode: load.
Duration: 0.8 min. Database size after the domain: 18 GB.

## Reconciliation

| Table                            |   Mongo | Postgres | Note                                                                                           |
| -------------------------------- | ------: | -------: | ---------------------------------------------------------------------------------------------- |
| word_form                        | 370,008 |  370,008 |                                                                                                |
| word_form (with attested chunks) | 262,408 |  262,408 |                                                                                                |
| word_form_lookup                 | 601,772 |  642,913 | Mongo: lookups; Postgres: one row per entry a lookup names (a lookup naming no entry has none) |
| word_form_lookup (primary)       |     745 |      745 | Mongo: forms with a primary lookup; Postgres: primary rows                                     |

## Counters (this run)

| Counter                                                          |     Value |
| ---------------------------------------------------------------- | --------: |
| language_code_not_kept                                           |   126,785 |
| lookups                                                          |   601,772 |
| lookups_naming_no_entry                                          |       220 |
| lookups_naming_several_entries                                   |    30,426 |
| lookups_primary                                                  |       745 |
| lookups_with_strong_number                                       |       544 |
| refs_dropped                                                     |   584,498 |
| refs_kept                                                        | 5,443,977 |
| refs_not_in_normal_form                                          |       308 |
| refs_resolved:chunk                                              |   137,268 |
| refs_resolved:range                                              |        74 |
| refs_resolved:section                                            |         5 |
| refs_unresolved:range_has_no_text                                |         1 |
| refs_unresolved:ref_does_not_parse: DictionaryEntryNotFoundError |         6 |
| refs_unresolved:ref_does_not_parse: InputError                   |         1 |
| refs_unresolved:ref_does_not_parse: PartialRefInputError         |         1 |
| refs_unresolved:segment_has_no_text                              |    25,660 |
| rows:word_form                                                   |   370,008 |
| rows:word_form_lookup                                            |   642,913 |
| stale_forms_deleted                                              |         0 |

## Units

| Status | Units |    Rows | Seconds |
| ------ | ----: | ------: | ------: |
| done   |     9 | 1012921 |    25.5 |

## Problems by code

26,197 problem rows. Full list: `SELECT * FROM text_model_migration.problem WHERE domain = 'word_forms' AND code = '<code>'`.

| Code                     | Severity |   Rows | Units | Examples                                                                                                                                                                                                                                                                                                                                                                 |
| ------------------------ | -------- | -----: | ----: | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `ref_unresolved`         | warning  | 25,669 |     1 | Arakhin 10a:15: segment_has_no_text<br>Arakhin 10a:16: segment_has_no_text<br>Arakhin 10a:17: segment_has_no_text                                                                                                                                                                                                                                                        |
| `ref_not_in_normal_form` | info     |    308 |     1 | Bereishit Rabbah 18:1: Bereshit Rabbah 18:1<br>Eichah Rabbah 1:1: Eikhah Rabbah 1:1<br>Eichah Rabbah 1:22: Eikhah Rabbah 1:22                                                                                                                                                                                                                                            |
| `lookup_names_no_entry`  | warning  |    220 |     4 | 5c4703e708d98a0285f78d94: {"form": "זִיף", "headword": "זִיף", "lexicon": "Klein Dictionary", "strong_number": null}<br>5c4703e708d98a0285f78d95: {"form": "זִיֵּף", "headword": "זִיף", "lexicon": "Klein Dictionary", "strong_number": null}<br>5c4703e708d98a0285f78d96: {"form": "זֻיַּף", "headword": "זִיף", "lexicon": "Klein Dictionary", "strong_number": null} |
