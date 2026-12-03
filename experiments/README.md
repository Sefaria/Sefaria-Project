# experiments/ — Reader Experiments

Opt-in experiments that run inside the new reader (reader-next). The design is in `READER_EXPERIMENTS_ARCHITECTURE.md`; this app is
the Django half: the catalogue, who may enter, and the routes under `/api/experiments`. Every route follows the first shape in
`social/README.md`: browser-facing, on the signed-in session (CSRF applies to writes). nginx sends `/api/` to Django whatever the
routing cookies say.

## Endpoints and modules

| Route                                | Module                  | What it does                                                                     |
| ------------------------------------ | ----------------------- | -------------------------------------------------------------------------------- |
| `GET /api/experiments[?slug=<slug>]` | `views.py`, `access.py` | the experiments this viewer may see, each with `can_enter` and `reason` (anyone) |

Phase 0 has only the catalogue. Enrolment, exit, votes, feedback and data (`/api/experiments/<slug>/…`) come in later phases.

`GET /api/experiments` returns `{"experiments": [...], "disabled": bool}`. Live experiments are listed for everyone, drafts for staff
too; paused, graduated and retired ones for nobody. `?slug=` adds that one experiment when it is not listed for this viewer, as a
short item (`slug`, `title`, `listed: false`, `can_enter`, `reason`), so a try-link (`?exp=<slug>`) can say it cannot be entered.
`disabled` is true while the experiments kill switch or the new reader's is on. `owner_email` is never returned. Signed in:
`Cache-Control: private, no-store`; signed out: `public, max-age=60`; always `Vary: Cookie`.

| Module      | What it holds                                                                                                       |
| ----------- | ------------------------------------------------------------------------------------------------------------------- |
| `models.py` | `Experiment`, edited in Django admin. `clean()` validates the slug, `start_path` and dates; `save()` runs it too.   |
| `access.py` | `may_enter(user, experiment) -> (bool, reason)` and `visible(user, experiment)`. The client never repeats the rule. |
| `live.py`   | The catalogue rows and the kill switch, read from the database at most every 30 seconds per process.                |

`may_enter` refuses, in order: `reader_off` (`reader_choice.next_disabled()`), `experiments_off` (remote config
`feature.reader.experiments.disabled`), `not_live` (status is not `live`, unless `draft` for a staff user), `signin`
(`requires_signin` and signed out).

## Kill switches

- One experiment: set its `status` to `paused` in admin.
- All experiments: set remote config `feature.reader.experiments.disabled` to `1` (seeded off by `remote_config` migration 0006).
- The new reader: remote config `feature.reader.next.disabled` (existing).

remote_config's own cache reloads only in the process that saved a change, so `live.py` reads the experiments switch and the
`Experiment` rows straight from the database with a 30-second cache: a pause or the switch reaches every pod within 30 seconds, no
restart. A save in the same process clears its cache at once. (`next_disabled()` still goes through `remoteConfigCache`.)

## Adding to it

Put the code here, route it in `urls.py` under `/api/experiments`, check the slug with `models.is_valid_slug`, decide entry only
with `access.may_enter`, and add unmarked Django tests in `experiments/tests/` (`*_test.py`; CI runs `./experiments`).
