# experiments/ — Reader Experiments

Opt-in experiments that run inside the new reader (reader-next). The design is in `READER_EXPERIMENTS_ARCHITECTURE.md`; this app is
the Django half: the catalogue, who may enter, and the routes under `/api/experiments`. Every route follows the first shape in
`social/README.md`: browser-facing, on the signed-in session (CSRF applies to writes). nginx sends `/api/` to Django whatever the
routing cookies say.

## Endpoints and modules

| Route                                   | Module                  | Who              | What it does                                                                     |
| --------------------------------------- | ----------------------- | ---------------- | -------------------------------------------------------------------------------- |
| `GET /api/experiments[?slug=<slug>]`    | `views.py`, `access.py` | anyone           | the experiments this viewer may see, each with `can_enter`, `reason`, `enrolled` |
| `POST /api/experiments/<slug>/enter`    | `views.py`, `store.py`  | signed in (CSRF) | runs `may_enter`; upserts the enrolment and adds today to `days_entered`         |
| `POST /api/experiments/<slug>/exit`     | `views.py`, `store.py`  | signed in (CSRF) | counts the exit; an optional rating or text is stored as feedback                |
| `POST /api/experiments/<slug>/feedback` | `views.py`, `store.py`  | anyone (CSRF)    | stores a comment; rate-limited per user or address, and for everyone together    |

Votes and data (`/api/experiments/<slug>/vote`, `/data`) come in phase 2.

`GET /api/experiments` returns `{"experiments": [...], "disabled": bool}`. Live experiments are listed for everyone, drafts for staff
too; paused, graduated and retired ones for nobody. `?slug=` adds that one experiment when it is not listed for this viewer, as a
short item (`slug`, `title`, `listed: false`, `can_enter`, `reason`, `enrolled`, `voted`), so a try-link (`?exp=<slug>`) can say it
cannot be entered. `enrolled` is true where a signed-in viewer has an enrolment (one Mongo query for all items; false if Mongo fails);
`voted` is false and `stats` null until phase 2. `disabled` is true while the experiments kill switch or the new reader's is on.
`owner_email` is never returned. Signed in: `Cache-Control: private, no-store`; signed out: `public, max-age=60`; always
`Vary: Cookie`.

The writes take a JSON body and answer JSON; every error is `{"error": "<code>"}`. A malformed slug is treated as unknown, and so is
a draft for anyone but staff (404 `unknown_experiment` on every route), so a draft's slug cannot be found by probing.

The reader calls `enter` when an experiment starts and again, while one is active and the reader is signed in, once a day per browser
(`reader-next/src/features/experiments/actions.ts` `enterOncePerDay`). That is what adds return days to `days_entered`, and it enrols
a reader who started an experiment signed out and signed in later.

| Route      | Body                                                                                             | Answers                                                                                                   |
| ---------- | ------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------- |
| `enter`    | none                                                                                             | 200 `{"enrolled": true}`; 401 `signin_required`; 403 the `may_enter` reason; 404 `unknown_experiment`     |
| `exit`     | optional `{rating: 1 \| -1 \| null, text: ≤2000, path}`; feedback row when rating or text is set | 200 `{"ok": true}`; 400 `bad_request`; 401; 404; 413 `too_large`; 429 (feedback not stored, exit counted) |
| `feedback` | `{text: 1..2000 (required), rating?, path?}`                                                     | 201 `{"ok": true}`; 400; 404; 413; 429 `rate_limited` with `Retry-After`                                  |

"Signed in" means a session: a user authenticated another way (the chatbot's `X-Session-ID`) gets 401. Text is trimmed; `path` must be
a same-site path (`models.start_path_error`) of at most 500 characters. Bodies over 16 KB get 413. `exit` succeeds whatever the status:
a reader ejected by a pause still exits. Its rating is kept only from a user enrolled in the experiment (the text is kept either way).
Feedback (from `feedback`, or from `exit` when it carries a rating or text) is accepted for any known experiment whatever its status,
stored with the user's id or null, and limited in Django's default cache, per `EXPERIMENTS_FEEDBACK_RATE_WINDOW_SECONDS` (3600):

- signed in: `EXPERIMENTS_FEEDBACK_RATE_LIMIT` (10) per user id, so readers behind one office address are not capped together;
- signed out: the same limit per client address (as `reader/browser_errors.py` resolves it; an IPv6 address by its /64) and,
  separately, per session when the visitor has one;
- then `EXPERIMENTS_FEEDBACK_RATE_LIMIT_GLOBAL` (500) from everyone together, as `reader/browser_errors.py` caps its beacons.

### Mongo collections (`store.py`)

| Collection               | Document                                                                                              | Indexes                        |
| ------------------------ | ----------------------------------------------------------------------------------------------------- | ------------------------------ |
| `experiment_enrollments` | `uid`, `slug`, `first_entered`, `last_entered`, `days_entered` (UTC `YYYY-MM-DD`, each once), `exits` | (`uid`, `slug`) unique; `slug` |
| `experiment_feedback`    | `slug`, `uid` (null when signed out), `rating` (1, -1 or null), `text`, `path`, `created`             | `slug`                         |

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
| `store.py`  | The Mongo collections: enrolments and feedback. Only this app's views write them.                                   |

`may_enter` refuses, in order: `reader_off` (`reader_choice.next_disabled()`), `experiments_off` (remote config
`feature.reader.experiments.disabled`), `not_live` (status is not `live`, unless `draft` for a staff user), `signin`
(`requires_signin` and signed out).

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
