# Load report: history

Generated 2026-11-26 03:45:42 by `load_text_model` (run 1).
Scope: full library. Mode: load.
Duration: 0.0 min. Database size after the domain: 5305 MB.

## Reconciliation

| Table                 | Mongo | Postgres | Note                                                                  |
| --------------------- | ----: | -------: | --------------------------------------------------------------------- |
| chunk_edition_history |   841 |      841 | rows whose ref or version does not resolve are reported, not imported |
| change_log            |    23 |       23 |                                                                       |

## Counters (this run)

| Counter                    | Value |
| -------------------------- | ----: |
| rows:change_log            |    23 |
| rows:chunk_edition_history |   841 |

## Units

| Status | Units | Rows | Seconds |
| ------ | ----: | ---: | ------: |
| done   |     2 |  864 |     0.2 |

## Problems by code

0 problem rows. Full list: `SELECT * FROM text_model_migration.problem WHERE domain = 'history' AND code = '<code>'`.

| Code | Severity | Rows | Units | Examples |
| ---- | -------- | ---: | ----: | -------- |
