# Django Apps

> Sources: various top-level Django apps

## Purpose

These are the smaller Django apps that sit alongside the main `reader/` and `sefaria/` packages. Each one is a focused, self-contained Django app (with its own `apps.py`, admin, and usually migrations) providing a narrow capability: REST endpoints, ORM-backed admin UIs for curation, auth monkey-patches, feature flags, etc. They are registered in `INSTALLED_APPS` and most back data into Postgres/MySQL via Django ORM, while the core Sefaria data model still lives in MongoDB under `sefaria/model/`.

## Apps

### api/

> Source: `api/`

- **Purpose**: New-style REST API endpoints; currently only a class-based `Text` view for fetching versioned text by `Ref`.
- **Key files**: `views.py` (`Text(View)` with `get` + `dispatch` that resolves the `Ref`), `api_warnings.py` (structured response warnings: `APINoVersion`, `APINoLanguageVersion`, `APINoSourceText`, `APINoTranslationText` with numeric `APIWarningCode`s 101-104), `api_errors.py` (stub, largely empty).
- **Ref expansion**: `POST /api/refs/expand` (`api/ref_expand.py`, `refs_expand_api`): body `{"refs": [...]}` (at most 200, else 400), answers `{"results": [...]}` in input order, each `{input, ok: true, ref, heRef, sectionRefs, segmentRefs}` or `{input, ok: false, error}`. A bad ref is a per-ref error, never a 400 or 500. Uses `Ref(...)` (no legacy or partial-match fallback), `all_segment_refs()` and `section_ref()`, then checks each segment against its section's `all_subrefs()`, because `Ref` checks only section bounds (`Genesis 1:99` parses). A ref over 2,000 segments is refused. Anonymous, read-only, CSRF-exempt; built for Sefaria Social's Claude-asset save, which has no text library. Tests: `reader/tests/refs_expand_api_test.py`.
- **Non-obvious**: Delegates actual text assembly to `sefaria.model.text_request_adapter.TextRequestAdapter`. Versions are passed as pipe-delimited `version=lang|vtitle` query params, underscores in `vtitle` are converted to spaces. Warnings are attached alongside returned data rather than raised; only truly empty refs return 404. This is separate from the older API surface in `reader/views.py`.

### django_topics/

> Source: `django_topics/`

- **Purpose**: Django-ORM-backed admin surface for Sefaria-product-specific topic metadata that doesn't belong in Mongo: topic pool membership, Topic of the Day, Featured Topic, Seasonal Topic schedules for the landing page.
- **Key files**: `models/topic.py` (`Topic` with slug PK and M2M to `TopicPool`; `TopicManager` has a process-local `slug_to_pools` cache rebuilt on save), `models/pool.py` (`TopicPool` + `PoolType` enum: `LIBRARY`, `SHEETS`, `TORAH_TAB`, `GENERAL_EN`, `GENERAL_HE`), `models/featured_topic.py`, `models/seasonal_topic.py`, `models/topic_of_the_day.py` (each uses EN/HE proxy models that force the `lang` field in `save()` so admin gets two separate list views per concept).
- **Non-obvious**: The real source of truth for topics is `sefaria/model/topic.py` (MongoDB). `sefaria.model.topic.Topic` imports `Topic as DjangoTopic` and mirrors a minimal row (slug + pools) into the ORM via `get_or_create` whenever a Mongo topic is saved (`topic.py:196`), deletes the Django row on Mongo deletion (`topic.py:1198`), and renames on slug change (`topic.py:393`). Pool membership lives only on the Django side and is read back via `DjangoTopic.objects.get_pools_by_topic_slug`. Seasonal topics have separate Israel/diaspora display date ranges with auto-population in `clean()`.

### chatbot/

> Source: `chatbot/`

- **Purpose**: Tiny app exposing editable chatbot welcome/restart/new-session messages (EN/HE) to the admin.
- **Key files**: `models.py` — defines `ChatbotWelcomeMessageProxy(RemoteConfigEntry)` (a Django admin proxy so the single JSON `feature.chatbot.welcome_messages` entry shows under the `chatbot` app label), plus `get_chatbot_welcome_messages()` which reads from `remoteConfigCache` and falls back to hard-coded `DEFAULTS` for any missing/empty keys.
- **Non-obvious**: There's no actual chatbot backend in this app — it's purely the message strings stored as a JSON value in `remote_config` under key `CHATBOT_WELCOME_MESSAGES`. Other chatbot knobs (`CHATBOT_MAX_INPUT_CHARS`, `CHATBOT_MAX_PROMPTS`, `SHOW_JOIN_CHATBOT_BANNER`) also live in `remote_config/keys.py`.

### emailusernames/

> Source: `emailusernames/`

- **Purpose**: Lets users log in with their email instead of Django's 30-char `username`. Historical third-party app vendored into the repo.
- **Key files**: `models.py` (monkey-patches `User.__init__` and `User.save_base` via `monkeypatch_user()`; also overrides `AdminSite.login_form` and `login_template`), `backends.py` (`EmailAuthBackend` — custom auth backend that looks up user by hashed email), `utils.py` (`_email_to_username` = first 30 chars of urlsafe-b64 SHA256; helpers `get_user`, `user_exists`, `create_user`, `create_superuser`, plus a `migrate_usernames` one-shot).
- **Non-obvious**: The `username` column stores a 30-char hash of the lowercased email; the `User` instance presents `username == email` in memory, then rewrites it to the hash inside `save_base`. `monkeypatch_user()` is called from `EmailUsernamesConfig.ready()` and re-applies itself if Django's test DB creation strips the patch. Anywhere you need to look up a user, call `emailusernames.utils.get_user(email)` rather than `User.objects.get(username=...)`.

### guides/

> Source: `guides/`

- **Purpose**: Backs the in-product "info card" guides (e.g., the editor quick-start carousel) that are editable from admin.
- **Key files**: `models.py` — `Guide` (keyed by a closed choices list, currently just `editor`; has title prefix and up to 2 footer links in EN/HE) and `InfoCard(Sortable)` (ordered tip cards with EN/HE title/markdown-text/video URL; uses `adminsortable`). Both expose a `contents()` method that emits the camelCase JSON shape the frontend expects (`titlePrefix`, `footerLinks`, `cards` with `videoUrl`). `views.py` exposes `guides_api(request, guide_key)` which returns `guide.contents()` or 404.
- **Non-obvious**: Video URLs are expected to be uploaded manually to the `guides-resources` GCS bucket — the model just stores the URL. Adding a new guide requires editing the `choices=[('editor', 'editor')]` tuple on `Guide.key`.

### remote_config/

> Source: `remote_config/`

- **Purpose**: Centralized feature-flag / runtime-config store. Anything that needs to be togglable without a deploy (linker version, ref cache limit, sentry config, chatbot knobs, client-side config JSON) lives here.
- **Key files**: `models.py` (`RemoteConfigEntry` with `key`, `raw_value`, `value_type` ∈ `string|int|bool|json`, `is_active`; `parse_value()` coerces; `save`/`delete` call `remoteConfigCache.reload()`), `cache.py` (`RemoteConfigCache` — thread-safe, lazily-built, process-local dict of `{key: parsed_value}` for active entries; singleton `remoteConfigCache`), `keys.py` (all known key constants — always reference these, don't hardcode), `views.py` (`remote_config_values` GET returns the whole cache as JSON for the client), `README.md` (full usage guide).
- **Non-obvious**: Cache is **process-local** — updates from admin/shell in one process don't propagate to Celery workers or other gunicorn workers until they reload. `apps.py:ready()` eagerly warms the cache on startup but swallows DB-unavailable errors. For `bool`, only the strings `"0"` and `"1"` are valid. Always call `remoteConfigCache.get(KEY, default=...)`; never query the ORM directly in hot paths.
- **New-reader keys** (data migrations create them with safe defaults, never overwriting an existing row): `feature.reader.optin.audience` (`READER_OPTIN_AUDIENCE`: `"staff"` default, or `"all"`; who may opt in to the new reader) and `feature.reader.next.disabled` (`READER_NEXT_DISABLED`: bool kill switch, default off; while on nobody is sent to the new reader). Both are read by `sefaria/helper/reader_choice.py` and, being process-local, need the web pods restarted to take effect everywhere. Migration `0005_client_web_vitals` adds a `webVitals` entry (off: `enabled` 0) to the existing `feature.client.remote_config_json` object, which both clients read; its reverse is a no-op.

### sourcesheets/

> Source: `sourcesheets/`

- **Purpose**: All HTTP routes for Source Sheets — viewing, editing, saving, collection (=sheet group) management, likes, tags, export, and media upload.
- **Key files**: Only `views.py` (~1100 lines) plus migrations. Notable functions: `view_sheet`, `save_sheet_api`, `add_source_to_sheet_api`, `collections_api` + family, `collections_inclusion_api`, `collections_invite_api`, `user_sheet_list_api`, `export_to_drive` (Google Drive via `gauth_required`), `upload_sheet_media` (GCS via `GoogleStorageManager`), `sheets_by_ref_api`, `tag_list_api`, `trending_tags_api`.
- **Non-obvious**: The app has **no `models.py`** — sheets are MongoDB documents managed in `sefaria/sheets.py` and `sefaria/model/collection.py`. Permission checks live inline as `can_edit`/`can_add` helpers. Uses `reader.views.menu_page` / `render_template` for the React shell. Drive export and media upload are the only paths that touch external services directly from this app.

### webhooks/

> Source: `webhooks/`, donor recording code in `sefaria/donors/`

- **Purpose**: Inbound webhooks that record "this person donated" on the matching `UserProfile` (`donor_status`, `became_donor_at`). Endpoints: `POST /api/webhooks/classy` (GoFundMe Pro/Classy, delivered by Svix) and `POST /api/webhooks/salesforce` (our own payload from a Salesforce Streamscript). Routed from `sefaria/urls_shared.py`; `webhooks` is in `INSTALLED_APPS`.
- **Key files**: `views.py` (one `receive_webhook` serves every source; the per-source views are `csrf_exempt` + `require_POST`), `webhook_source_adapter.py` (`WebhookSourceAdapter`, the shared types, and the three rejection exceptions the view maps to 503/401/400), `adapters/classy_webhook.py` (allowlisted transaction fields), `adapters/svix_signature.py` (Svix signature check with the standard library; the `svix` package is deliberately not a dependency), `adapters/salesforce_webhook.py` (constant-time shared-secret check, strict payload contract), `adapters/classy_api.py` (OAuth + supporter email lookup, the only outbound call), `dispatcher.py` (`enqueue_event_for_processing`), `tasks.py`, `event_serialization.py` (JSON codec for Celery args). `sefaria/donors/` holds the donor recording code, which makes no HTTP calls and doesn't know about Celery: `types.py` (frozen dataclasses and enums, stdlib-only), `email_resolution.py`, `donor_recording.py`, `event_processing.py`.
- **Pipeline**: adapter (verify the sender BEFORE parsing the body, then parse) -> dispatcher -> Celery task `webhooks.process_event_indicating_person_is_donor` on the `tasks` queue (runs inline when `CELERY_ENABLED` is False) -> `sefaria.donors.event_processing`: resolve the donor's email (Classy events without an address call the Classy API, inside the task so it can retry) -> find the profile -> one atomic `update_one` pipeline (see `docs/agent_docs/model/user_profile.md`). A donor with no Sefaria account is logged and skipped.
- **Responses**: 202 accepted (body includes `processing_mode`: `queued` or `inline`); 200 `ignored` (valid but irrelevant event); 400 malformed payload; 401 bad signature or secret; 503 secret not configured or broker refused the task (so the sender retries); 405 for non-POST.
- **Settings**: `CLASSY_WEBHOOK_SECRET`, `SALESFORCE_WEBHOOK_SECRET`, `CLASSY_API_CLIENT_ID`, `CLASSY_API_CLIENT_SECRET`. All default to `None` (`local_settings_example.py`, `local_settings_ci.py`, helm `local-settings-file.yaml`), read with `getattr` so an older `local_settings.py` still boots. An unset webhook secret makes that endpoint answer 503 `<source>_webhook_not_configured`. The two Classy API credentials are different: unset, the email lookup returns `classy_api_not_configured` and the donor is logged and skipped, with no HTTP error.
- **Non-obvious**: Transient failures (timeouts, connection errors, Classy 5xx/429/408 as `ClassyApiTemporaryFailure`, Mongo `AutoReconnect`, Django `OperationalError`/`InterfaceError` from Postgres) retry up to 5 times (30s doubling, about 15 minutes in total); after that the task logs `donor_event_processing_gave_up` and re-raises. A worker process killed mid-task puts the message back on the queue (`acks_late` plus `reject_on_worker_lost`; `acks_late` alone would acknowledge it). Celery workers don't start Sentry (only gunicorn's `post_fork` and `runserver` do), so that log event is the signal to alert on. Logs never carry bodies, headers, secrets or email addresses. `remove_webhook_secrets_and_payloads` in `sefaria/settings_utils.py` (called from the Sentry `before_send`) strips `x-sefaria-webhook-secret`, `svix-signature` and `webhook-signature` from every event, and drops the body, query string and every frame's local variables for requests whose URL path starts with `/api/webhooks/` (or whose URL isn't a string) and for events from the donor Celery task, which also lose the task's arguments. Celery picks up the task through `autodiscover_tasks` in `sefaria/celery_setup/app.py`.
- **Tests**: pytest in `webhooks/tests/` (`*_test.py`, collected via `pytest.ini`) is local-only and NOT run in CI; `webhooks/conftest.py` blocks network calls and Mongo writes. Playwright: `e2e-tests/tests/strapi-donor-audience.spec.js` (the Strapi donor gate, synthetic payloads) runs in CI. `strapi-donor-webhook-flow.spec.js` (a real webhook POST through to the donor-targeting result, once for Salesforce and once for Classy) is in the CI project too, but each test skips itself unless `MOBILE_APP_KEY` and that source's webhook secret (`SALESFORCE_WEBHOOK_SECRET` / `CLASSY_WEBHOOK_SECRET`) are set for the Playwright run, and `.github/workflows/integration-testing.yaml` does not pass them yet; the sandbox server needs the same secrets. The Classy test sends `member_email_address`, as Classy's real deliveries do; a payload without it makes the task call Classy's production API (there is no sandbox), so that fallback is covered only in pytest.

### social/ (what Sefaria serves for Sefaria Social)

> Source: `social/` (`README.md` there lists every route and module), templates `templates/email/social_room_invitation_*`

- **Purpose**: Everything Sefaria does for Sefaria Social, in one app (`social.apps.SocialConfig`, label `sefaria_social`; routed from `sefaria/urls_shared.py` via `social/urls.py`). Three route shapes: `/api/social/<name>` (browser, session + CSRF), `/api/social/internal/<name>` (Social's server only, `X-Sefaria-Signature` HMAC with `SOCIAL_INTERNAL_SECRET`, `social/signing.py`), and `/.well-known/sefaria-social-jwks.json` (public). Celery tasks are named `social.*`.
- **Token**: `POST /api/social/token` (a signed-in session, CSRF enforced by Django's middleware; or a 5-minute `mcp` token from the AI chatbot's MCP server in `X-Session-ID`, which `SessionIDAuthMiddleware.MCP_ROUTES` accepts on this route and which skips CSRF; any other `X-Session-ID` token, i.e. the chatbot's own, gets 401; 30 per minute per user via a `django.core.cache` counter, the same pattern as `powered_by.developer._reserve_reveal`). Returns `{token, expires_at}` (Unix seconds); 401 signed out, 429 + `Retry-After`, 503 when no key is configured. The token is an RS256 JWT: header `kid`; claims `iss` (`SOCIAL_TOKEN_ISSUER`, else `DOMAIN_MODULES["en"]["library"]`), `aud` `"sefaria-social"`, `sub` = `str(auth_user.id)`, `name`, `picture` (only when the profile has an absolute image URL; from `public_user_data`), `staff`, `iat`, `exp` (`SOCIAL_TOKEN_LIFETIME_SECONDS`, 600), `jti`, and `via: "mcp"` only when minted for an `mcp` token (Social accepts such a token only on its Claude-asset write routes; the MCP's `save_asset` tool uses it). Signed with the installed PyJWT 1.7.1 + `cryptography`. Code: `social/token.py`, `social/views.py`.
- **Keys**: `SOCIAL_TOKEN_PRIVATE_KEYS`, a list of `{kid, pem}` (helm: JSON in the env var of the same name). The first signs; all are published at `GET /.well-known/sefaria-social-jwks.json` (`Cache-Control: public, max-age=300`; Varnish passes it, the language middleware skips `/.well-known/`). An invalid entry (bad PEM, not RSA, under 2048 bits, missing or duplicate kid) disables the whole set rather than publishing a partial one. Nothing generates keys at runtime. Rotation steps are in `local_settings_example.py`.
- **Room invitations by email**: `POST /api/social/internal/room-invites` (`social/room_invites.py`), body `{email, room_id, room_title, inviter_name, lang}`, at most 2 KB, signature checked before parsing. An active account (`get_user` + `is_active`) answers 200 `{user_id}` and nothing is sent (Social notifies in-app). Otherwise 202 `{emailed: true}` and Celery task `social.send_room_invitation_email` sends one email through the site backend (anymail/Mandrill, tag `social-room-invite`) in `lang`, from `DEFAULT_FROM_EMAIL`; the link is built from `DOMAIN_MODULES[lang]["library"]` + `/social/r/<room_id>`, never taken from the request. One email per address a day (a `django.core.cache` key on the address's SHA-256; Social enforces the same rule). Addresses are never logged. 400 malformed, 401 bad signature, 503 `SOCIAL_INTERNAL_SECRET` unset or enqueue failed.
- **Deletion webhook**: `delete_user_account` -> `queue_user_deleted_webhooks(uid)` (`social/user_deleted.py`) -> one Celery task `social.send_user_deleted_webhook` per `USER_DELETED_WEBHOOK_URLS` entry on the `tasks` queue (inline, single attempt, when `CELERY_ENABLED` is False). Body `{"event":"user.deleted","id":<uuid4>,"occurred_at":<ISO UTC Z>,"user_id":<int>}` is serialized once (compact, sorted keys) so retries and URLs get identical bytes; header `X-Sefaria-Signature: sha256=<hex HMAC-SHA256(USER_DELETED_WEBHOOK_SECRET, raw body)>` plus `X-Sefaria-Event-Id`. The secret is read in the worker, never put on the broker. Timeouts (5s connect, 10s read); retries 6 times (30s doubling) on 5xx and network errors only; 4xx gives up at once (`user_deleted_webhook_rejected`); exhaustion logs `user_deleted_webhook_gave_up`. Enqueue errors are logged and swallowed: the deletion never fails because of the webhook.
- **Settings**: defaults (off) in `sefaria/settings.py` before local settings load, so older `local_settings.py` files still boot.
- **Tests**: `social/tests/` (`token_test.py`, `user_deleted_test.py`, `room_invites_test.py`); the `mcp` route boundary is pinned in `sefaria/system/tests/test_middleware.py` (`TestSessionIDAuthMiddlewareUserMCP`).

### experiments/ (Reader Experiments)

> Source: `experiments/` (design: `READER_EXPERIMENTS_ARCHITECTURE.md`; routes: `experiments/README.md`)

- **Purpose**: The Django half of opt-in experiments that run inside the new reader: the `Experiment` catalogue (edited in admin), who may enter, `GET /api/experiments`, the phase 1 writes: `POST /api/experiments/<slug>/enter`, `/exit` (signed in, session + CSRF) and `/feedback` (anyone, CSRF, rate-limited per session and per client address); and phase 2: `POST`/`DELETE /vote` and `GET /data`, `GET`/`PUT`/`DELETE /data/<key>` (signed in and enrolled), the leaderboard stats, purge, export and the account-deletion hook.
- **Key files**: `models.py` (`Experiment`: slug `^[a-z][a-z0-9_]{1,31}$`, en/he copy, `status` draft/live/paused/graduated/retired, `requires_signin`, `stores_data`, same-site `start_path`, `kind`, dates; `save()` runs `full_clean()`), `access.py` (`may_enter` -> `reader_off`, `experiments_off`, `not_live`, `signin` in that order; `visible`), `live.py` (rows + kill switch from the DB, 30s per-process cache), `views.py` (`catalogue` in trending order with the viewer's `enrolled` and `voted`, `stats` from `experiment_stats` with counts under 10 nulled, `new`; `enter`, `exit_experiment`, `feedback`, `vote`, `data_keys`, `data_item`), `store.py` (Mongo `experiment_enrollments`, `experiment_votes`, `experiment_feedback`, `experiment_data`, `experiment_stats`; indexes in `sefaria/system/database.py` `ensure_indices`), `stats.py` (`compute_stats`, Wilson lower bound for `loved`), `ending.py` (`purge`, `purge_retired`, `export_lines`), `tasks.py` (Celery `experiments.compute_stats`, `experiments.purge_retired`), management commands `compute_experiment_stats`, `purge_experiment`, `purge_retired_experiments`, `export_experiment_data` (the Helm CronJobs `experiments-compute-stats` hourly and `experiments-purge-retired` daily run the commands; both off by default), `access.page_linked` (base prop `experimentsPageLinked`: the classic header and account settings link to `/experiments`), migration `0002_sample_reading_time` (the sample, a draft).
- **Non-obvious**: The kill switch `feature.reader.experiments.disabled` (remote_config migration 0006) is deliberately **not** read through `remoteConfigCache`, which reloads only in the saving process; `live.py` reads it from the DB so it reaches every pod within 30s. Unrelated to the legacy `reader.models.UserExperimentSettings` "experiments" flag. There is no Celery beat in the project, so the schedule is the CronJobs, not the tasks. `experiment_data.value` is stored as the JSON text (a string), not a nested document. `sefaria.utils.user.delete_user_account` deletes the user's rows in the four per-user collections (a failure is logged, the deletion goes on). Routing: nginx's `$reader_page` sends a page to the new reader when the `reader_exp` cookie or a non-empty `exp` argument is present, or the path is `/experiments[/…]`.
- **Tests**: `experiments/tests/` (unmarked Django `TestCase`s; `./experiments` is passed to the CI pytest jobs).

### promotions/

> Source: `promotions/`

- **Purpose**: Not a Django app — it's a deploy/staging marker directory. `promotions/staging` is a single-line file containing a chart/app version (currently `6.88.0`) consumed by the CI/CD pipeline (see recent deploy commits).
- **Key files**: `staging` (one line, the pinned version).
- **Non-obvious**: Despite living next to the Django apps, there is no `__init__.py`, `apps.py`, or Python code here. Don't treat it as importable; bumping the version string is what triggers a staging deploy.

## Cross-App Relationships

- `chatbot/` is a thin proxy over `remote_config/`; its admin page edits a single JSON `RemoteConfigEntry`. Other chatbot feature flags also live in `remote_config/keys.py`.
- `django_topics/` is tightly coupled to `sefaria/model/topic.py` — the Mongo `Topic.save`/`delete` path mirrors slug + pool membership into the Postgres `DjangoTopic` row. Pools themselves only exist in Postgres; Mongo topic code calls back through `DjangoTopic.objects` to read them.
- `emailusernames/` globally monkey-patches `django.contrib.auth.models.User` at app-ready time, so every other app (including `sourcesheets/`, `reader/`) sees the email-as-username behavior transparently. Anything looking up users by email should route through `emailusernames.utils.get_user`.
- `api/` and `sourcesheets/` both depend on `sefaria.model` (MongoDB). `api/views.Text` is the newer versioned-text endpoint while `reader/views.py` still hosts the legacy text API.
- `guides/`, `remote_config/`, `django_topics/`, and `chatbot/` are all admin-curation apps: non-engineers edit data in `/admin/`, the frontend reads it via small JSON endpoints (`guides_api`, `remote_config_values`) or via template context populated from `remoteConfigCache`.
- `promotions/staging` is orthogonal — it's referenced only by CI, not by Python code.

## Common Tasks

- **Add a new feature flag**: add a constant to `remote_config/keys.py`, create the `RemoteConfigEntry` via admin or a data migration, read it with `remoteConfigCache.get(KEY, default=...)`. Remember the cache is per-process.
- **Add a new topic pool**: create a `TopicPool` row in `/admin/django_topics/` (or extend `PoolType` if it's a first-class kind), then assign topics via the Topic admin. Pool membership surfaces to Mongo via `DjangoTopic.objects.get_pools_by_topic_slug`.
- **Add a new guide**: extend the `choices` on `Guide.key`, create the `Guide` and its `InfoCard`s in admin, upload videos to the `guides-resources` GCS bucket, and fetch via `GET /api/guides/<key>`.
- **Look up a user by email**: `from emailusernames.utils import get_user; get_user(email)` — never `User.objects.get(username=email)`.
- **Add a new text-API endpoint**: extend `api/views.py` with another class-based view; add structured warnings to `api_warnings.py` with a new `APIWarningCode` enum value.
- **Edit chatbot welcome copy**: `/admin/chatbot/chatbotwelcomemessageproxy/` — it's a proxy over the JSON `RemoteConfigEntry` keyed by `feature.chatbot.welcome_messages`.
- **Add a webhook source**: write an adapter in `webhooks/adapters/` (verify, raising `WebhookSecretNotConfigured` or `SignatureRejected`; then parse into a `sefaria/donors/types.py` event or a `WebhookEventIgnored`, raising `MalformedWebhookPayload`), build a `WebhookSourceAdapter`, add a view and a route in `webhooks/urls.py`; the dispatcher, task and donor recording code are shared.
- **Bump staging deploy version**: edit the single line in `promotions/staging`.
