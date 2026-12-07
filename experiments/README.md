# experiments/ — Reader Experiments

Opt-in experiments that run inside the new reader (reader-next). The design is in `READER_EXPERIMENTS_ARCHITECTURE.md`; this app is
the Django half: the catalogue, who may enter, and the routes under `/api/experiments`. Every route follows the first shape in
`social/README.md`: browser-facing, on the signed-in session (CSRF applies to writes). nginx sends `/api/` to Django whatever the
routing cookies say.

## Endpoints and modules

| Route                                                     | Module                  | Who                                  | What it does                                                                                        |
| --------------------------------------------------------- | ----------------------- | ------------------------------------ | --------------------------------------------------------------------------------------------------- |
| `GET /api/experiments[?slug=<slug>]`                      | `views.py`, `access.py` | anyone                               | the experiments this viewer may see, trending first, with `can_enter`, `enrolled`, `voted`, `stats` |
| `POST /api/experiments/<slug>/enter`                      | `views.py`, `store.py`  | signed in (CSRF)                     | runs `may_enter`; upserts the enrolment and adds today to `days_entered`                            |
| `POST /api/experiments/<slug>/exit`                       | `views.py`, `store.py`  | signed in (CSRF)                     | counts the exit; an optional rating or text is stored as feedback                                   |
| `POST /api/experiments/<slug>/feedback`                   | `views.py`, `store.py`  | anyone (CSRF)                        | stores a comment; rate-limited per user or address, and for everyone together                       |
| `GET /api/experiments/<slug>/feedback[?page=N]`           | `views.py`, `store.py`  | staff                                | the comments, newest first, 50 a page: `{feedback, page, has_more}`                                 |
| `POST`, `DELETE /api/experiments/<slug>/vote`             | `views.py`, `store.py`  | signed in, enrolled (CSRF)           | adds or removes the user's vote; idempotent                                                         |
| `GET /api/experiments/<slug>/data`                        | `views.py`, `store.py`  | signed in, enrolled                  | the user's saved keys in this experiment                                                            |
| `GET`, `PUT`, `DELETE /api/experiments/<slug>/data/<key>` | `views.py`, `store.py`  | signed in, enrolled (CSRF on writes) | one saved value; the experiment's only write path                                                   |

`GET /api/experiments` returns `{"experiments": [...], "disabled": bool}`. Live experiments are listed for everyone, drafts for staff
too; paused, graduated and retired ones for nobody. `?slug=` adds that one experiment when it is not listed for this viewer, as a
short item (`slug`, `title`, `listed: false`, `can_enter`, `reason`, `enrolled`, `voted`), so a try-link (`?exp=<slug>`) can say it
cannot be entered. `enrolled` and `voted` are true where a signed-in viewer has an enrolment or a vote (one Mongo query each for all
items; false if Mongo fails). `stats` is read from `experiment_stats` (never counted per request): `{votes, tried, came_back,
votes_14d, tried_14d, came_back_share, loved_rank}`, every count below 10 as null; `came_back_share` is `came_back / tried` (two
decimals) when both are shown, else null; `loved_rank` is the rank by `loved` among the live experiments listed (1 is most loved,
equal values share a rank; null while `tried` is under 20). The raw `loved` goes to staff only: for a known `tried` it maps one-to-one
to `votes`, so it would give away a hidden vote count. Staff also get `loved`, `up` and `down`; `stats` is null when the experiment has no stats row yet (or Mongo fails). `new` is true while `live_at` is within 14 days.
Listed items come in trending order: `votes_14d` descending, then `tried_14d`, then `live_at` descending (none last), using the
stored counts, not the nulled ones; the short `?slug=` item comes last. `disabled` is true while the experiments kill switch or the
new reader's is on.
`owner_email` is never returned. Signed in: `Cache-Control: private, no-store`; signed out: `public, max-age=60`; always
`Vary: Cookie`.

The writes take a JSON body and answer JSON; every error is `{"error": "<code>"}`. A malformed slug is treated as unknown, and so is
a draft for anyone but staff (404 `unknown_experiment` on every route), so a draft's slug cannot be found by probing.

The reader calls `enter` when an experiment starts and again, while one is active and the reader is signed in, once a day per browser
(`reader-next/src/features/experiments/actions.ts` `enterOncePerDay`). That is what adds return days to `days_entered`, and it enrols
a reader who started an experiment signed out and signed in later.

| Route        | Body                                                                                             | Answers                                                                                                                                                                                                                           |
| ------------ | ------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `enter`      | none                                                                                             | 200 `{"enrolled": true}`; 401 `signin_required`; 403 the `may_enter` reason; 404 `unknown_experiment`                                                                                                                             |
| `exit`       | optional `{rating: 1 \| -1 \| null, text: ≤2000, path}`; feedback row when rating or text is set | 200 `{"ok": true}`; 400 `bad_request`; 401; 404; 413 `too_large`; 429 (feedback not stored, exit counted)                                                                                                                         |
| `feedback`   | `{text: 1..2000 (required), rating?, path?}`                                                     | 201 `{"ok": true}`; 400; 404; 413; 429 `rate_limited` with `Retry-After`                                                                                                                                                          |
| `vote`       | none; `POST` adds, `DELETE` removes                                                              | 200 `{"voted": true \| false}`; 401; 403 the `may_enter` reason or `not_enrolled`; 404                                                                                                                                            |
| `data`       | `GET` only                                                                                       | 200 `{"keys": [...]}` (sorted); 401; 403 `no_data`, the `may_enter` reason or `not_enrolled`; 404                                                                                                                                 |
| `data/<key>` | `PUT {value: <any JSON>}`                                                                        | `GET` 200 `{"value": ...}` or 404 `not_found`; `PUT` 200 `{"ok": true}`, 400 `bad_request`, 409 `too_many_keys`, 413 `too_large`, 429 `rate_limited`; `DELETE` 200 `{"ok": true}` (idempotent); all: 400 `bad_key`, 401, 403, 404 |

"Signed in" means a session: a user authenticated another way (the chatbot's `X-Session-ID`) gets 401. Text is trimmed; `path` must be
a same-site path (`models.start_path_error`) of at most 500 characters. Bodies over 16 KB get 413. `exit` succeeds whatever the status:
a reader ejected by a pause still exits. Its rating is kept only from a user enrolled in the experiment (the text is kept either way).
Feedback (from `feedback`, or from `exit` when it carries a rating or text) is accepted for any known experiment whatever its status,
stored with the user's id or null, and limited in Django's default cache, per `EXPERIMENTS_FEEDBACK_RATE_WINDOW_SECONDS` (3600):

- signed in: `EXPERIMENTS_FEEDBACK_RATE_LIMIT` (10) per user id, so readers behind one office address are not capped together;
- signed out: the same limit per client address (as `reader/browser_errors.py` resolves it; an IPv6 address by its /64) and,
  separately, per session when the visitor has one;
- then `EXPERIMENTS_FEEDBACK_RATE_LIMIT_GLOBAL` (500) from everyone together, as `reader/browser_errors.py` caps its beacons.

The vote and data routes check, in order: signed in (401 `signin_required`), a known slug (404 `unknown_experiment`; a draft too,
for anyone but staff), for data `stores_data` (403 `no_data`), for adding (`POST` vote, `PUT` data) `may_enter` (403 with its
reason, so live, or draft for staff), and an enrolment (403 `not_enrolled`). Withdrawing a vote and listing, reading or deleting
one's own saved data need only the experiment and the enrolment, so they work while it is paused, retired or switched off; then for data the key, `^[A-Za-z0-9_.-]{1,64}$` (400 `bad_key`). A `PUT` value is any JSON (not NaN or
Infinity); serialized compactly it may be at most `EXPERIMENTS_DATA_MAX_VALUE_BYTES` (65,536) bytes of UTF-8 (413), and a new key
is refused once the user has `EXPERIMENTS_DATA_MAX_KEYS` (200) in the experiment (409; rewriting an existing key is fine). `PUT` is
limited to `EXPERIMENTS_DATA_RATE_LIMIT` (120) per `EXPERIMENTS_DATA_RATE_WINDOW_SECONDS` (60) per user (429 with `Retry-After`).

### Leaderboard (`stats.py`)

`stats.compute_stats()` rewrites one `experiment_stats` row per **live** experiment with `computed_at`:

| Field        | Computed as                                                                               |
| ------------ | ----------------------------------------------------------------------------------------- |
| `tried`      | enrolments for the slug                                                                   |
| `came_back`  | enrolments with two or more days in `days_entered`                                        |
| `votes`      | votes for the slug                                                                        |
| `votes_14d`  | votes created in the last 14 days                                                         |
| `tried_14d`  | enrolments with a day in `days_entered` on or after the UTC date 14 days ago              |
| `loved`      | Wilson lower bound (z = 1.96) of votes / tried, n = tried; null while `tried` is under 20 |
| `up`, `down` | feedback rows with rating 1 and -1 (returned to staff only)                               |

It runs from the Celery task `experiments.compute_stats` or `./manage.py compute_experiment_stats`. The project has no Celery
beat: the hourly schedule is the Helm CronJob `experiments-compute-stats` (`cronJobs.experimentsComputeStats.enabled`, off by
default), which runs the command.

### Ending an experiment (`ending.py`)

- `./manage.py purge_experiment <slug> [--force]` deletes the slug's rows in all five collections and prints the count per
  collection. It refuses unless the catalogue row is `retired` or `graduated`; `--force` purges whatever the status (or a slug with
  no row). Cannot be undone.
- `./manage.py export_experiment_data <slug> [--out PATH]` writes the slug's `experiment_data` rows as JSON Lines, one
  `{"uid", "key", "value", "updated"}` per line, ordered by uid and key (stdout by default). Run it before purging a graduated one.
- Daily, `./manage.py purge_retired_experiments` (Celery task `experiments.purge_retired`; Helm CronJob
  `experiments-purge-retired`, `cronJobs.experimentsPurgeRetired.enabled`, off by default) purges every `retired` experiment
  whose `ends_at` is more than 30 days past. Graduated ones are left for an export first. Saving a row as `retired` or
  `graduated` with no `ends_at` sets it to now (`models.Experiment.save`); a retired row that still has none (changed around
  `save()`) is not purged and is reported: logged as an error, and the command exits with an error naming it.
- Account deletion: `sefaria.utils.user.delete_user_account` calls `store.delete_user(uid)`, removing the user's rows in
  enrolments, votes, feedback and data. As for the Mongo steps before it, a failure is logged (`logger.exception`) and stops the
  deletion before the account is removed, so it can be run again. `./manage.py purge_experiment_user <uid>` removes one user's rows
  on its own (cleanup).
- Staff read an experiment's feedback with `GET /api/experiments/<slug>/feedback[?page=N]`: newest first, 50 a page, each row
  `{rating, text, path, created, signed_in}` (plain text as a JSON string; no user id); 401 signed out, 403 `staff_only` for anyone
  else (before the slug is looked at), 400 for a bad `page`. The owner page that reads it is phase 3.

### Mongo collections (`store.py`)

| Collection               | Document                                                                                              | Indexes                              |
| ------------------------ | ----------------------------------------------------------------------------------------------------- | ------------------------------------ |
| `experiment_enrollments` | `uid`, `slug`, `first_entered`, `last_entered`, `days_entered` (UTC `YYYY-MM-DD`, each once), `exits` | (`uid`, `slug`) unique; `slug`       |
| `experiment_feedback`    | `slug`, `uid` (null when signed out), `rating` (1, -1 or null), `text`, `path`, `created`             | `slug`; `uid`                        |
| `experiment_votes`       | `uid`, `slug`, `created`                                                                              | (`uid`, `slug`) unique; `slug`       |
| `experiment_data`        | `slug`, `uid`, `key`, `value` (the JSON text, as a string), `updated`                                 | (`slug`, `uid`, `key`) unique; `uid` |
| `experiment_stats`       | `slug`, `tried`, `came_back`, `votes`, `votes_14d`, `tried_14d`, `loved`, `up`, `down`, `computed_at` | `slug` unique                        |

The indexes are registered in `sefaria/system/database.py` `ensure_indices`; `./manage.py ensure_mongo_indexes --create` builds them.

### Links from the classic reader

`access.page_linked()` (this deployment runs the new reader, `READER_OPTIN`, and its kill switch is off) reaches the page as the
base prop `experimentsPageLinked`. When true, the classic header's account menu and mobile menu (Library module only) and the account
settings page link to `/experiments`. There is no audience check, as for entry.

| Module      | What it holds                                                                                                       |
| ----------- | ------------------------------------------------------------------------------------------------------------------- |
| `models.py` | `Experiment`, edited in Django admin. `clean()` validates the slug, `start_path` and dates; `save()` runs it too.   |
| `access.py` | `may_enter(user, experiment) -> (bool, reason)` and `visible(user, experiment)`. The client never repeats the rule. |
| `live.py`   | The catalogue rows and the kill switch, read from the database at most every 15 seconds per process.                |
| `store.py`  | The Mongo collections. Only this app's views, `stats.py` and `ending.py` write them.                                |
| `stats.py`  | The leaderboard numbers, written to `experiment_stats`.                                                             |
| `ending.py` | Purge, the daily purge of retired experiments, and the data export.                                                 |
| `tasks.py`  | Celery tasks `experiments.compute_stats` and `experiments.purge_retired`.                                           |

`may_enter` refuses, in order: `reader_off` (`reader_choice.next_disabled()`), `experiments_off` (remote config
`feature.reader.experiments.disabled`), `not_live` (status is not `live`, unless `draft` for a staff user), `signin`
(`requires_signin` and signed out).

## Scheduled jobs (Helm CronJobs)

Both jobs are off in `helm-chart/sefaria/values.yaml`; which environments run them is a deploy decision. To turn one on in an
environment, set its flag in that environment's values override (the values its HelmRelease or `helm upgrade -f` passes, as
`build/ci/preprod-values.yaml` does for `cronJobs.dailyEmailNotifications`):

```yaml
cronJobs:
  experimentsComputeStats: # experiments-compute-stats, "7 * * * *": compute_experiment_stats
    enabled: true
  experimentsPurgeRetired: # experiments-purge-retired, "23 7 * * *": purge_retired_experiments
    enabled: true
```

Each renders `<deployEnv>-experiments-…` from `helm-chart/sefaria/templates/cronjob/`. Without the stats job the leaderboard's
counts and trending order stay as the last run left them (no counts and newest first if it never ran); without the purge job
retired experiments' rows stay until `purge_experiment` is run by hand. Either command can be run once by hand
(`./manage.py compute_experiment_stats`) to check an environment before turning its job on. Turning the purge job on deletes
data for good: check the retired experiments' `ends_at` first.

## Kill switches

- One experiment: set its `status` to `paused` in admin.
- All experiments: set remote config `feature.reader.experiments.disabled` to `1` (seeded off by `remote_config` migration 0006).
- The new reader: remote config `feature.reader.next.disabled` (existing).

remote_config's own cache reloads only in the process that saved a change, so `live.py` reads the experiments switch and the
`Experiment` rows straight from the database with a 15-second cache: a pause or the switch reaches every pod within 15 seconds, no
restart. A save in the same process clears its cache at once. (`next_disabled()` still goes through `remoteConfigCache`.)

## Adding to it

Put the code here, route it in `urls.py` under `/api/experiments`, check the slug with `models.is_valid_slug`, decide entry only
with `access.may_enter`, and add unmarked Django tests in `experiments/tests/` (`*_test.py`; CI runs `./experiments`).
