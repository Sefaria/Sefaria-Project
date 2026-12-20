# site_content

Banners, modals, sidebar ads, team members, job postings and products, stored in Postgres. Editors
work in the Sefaria hub, which writes through the admin API; the website and the apps read through
public endpoints. Django admin is the emergency edit path when the hub is down.

## Models

- `Message` (a banner or a modal, by `kind`) with one `MessageLocale` per language.
- `SidebarAd` with `SidebarAdLocale`.
- `TeamMember` with `TeamMemberLocale`.
- `JobPosting` (English only).
- `Product` with `ProductLocale`, and `ProductCallToAction` with `ProductCallToActionLocale`.
- `ContentChange`: an append-only audit row per write. Rows are never updated or deleted.

Every top-level item has a UUID `id`, `enabled` (the on/off switch), `version` (grows by one on
each save, for optimistic concurrency), `updated_by`, and `strapi_document_id` for rows imported
from Strapi. `document_id` returns `strapi_document_id or str(id)`, so dismissal and join keys
stay the same after the move. A locale row existing means the item exists in that language.

Validation lives in the models (`full_clean()`): URLs must be `https://`, `http://` or start with
a single `/`; colours are `#rgb` or `#rrggbb`; windows end after they start; `show_delay` is 0 to
10; countries are ISO 3166-1 alpha-2 codes (`countries.py`).

## Cache version

`cache.py` keeps an integer in the Django default cache. Read endpoints key cached bodies on
`get_content_version()`. Saving or deleting any content row bumps it once the transaction commits
(`signals.py`); bulk paths call `bump_content_version()` themselves.

## Public read endpoints

No auth, GET only, the same body for every visitor (`views.py`, builders in `public_api.py`):

| Path under `/api/site-content/` | Body                                                                                                                                                                                             | `Cache-Control`                                                     |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------- |
| `promotions`                    | `{"data": {"en_banners", "he_banners", "en_modals", "he_modals", "en_sidebarAds", "he_sidebarAds"}, "meta": {"droppedRowCount": {...}}}`, one row per item and locale, with Strapi's field names | `public, max-age=60, stale-while-revalidate=60, stale-if-error=600` |
| `mobile-message/<en\|he>`       | `{title, text: [...], name, buttonLink, buttonText, schemaVersion: 1}` or `null`                                                                                                                 | `public, max-age=300`                                               |
| `team`                          | `{"data": {"teamMembers": [...]}}`                                                                                                                                                               | `public, max-age=300`                                               |
| `jobs`                          | `{"data": {"jobPostings": [...]}}`                                                                                                                                                               | `public, max-age=300`                                               |
| `products`                      | `{"data": {"published": [...]}}`                                                                                                                                                                 | `public, max-age=300`                                               |
| `health`                        | live items per surface, content version, last change time                                                                                                                                        | `public, max-age=30`                                                |

- **Promotions** returns enabled banners, modals and sidebar ads whose window overlaps the 14 days
  either side of now (now rounded down to the hour), ordered by start, then creation, then id. The
  browser still applies the exact date and audience checks.
- **Mobile message** ports Strapi's `mobile-message` service: enabled, `should_deploy_on_mobile`,
  window containing now (or `?userDateTime=<ISO>`), a modal before any banner, the requested
  locale only, latest start first. The text drops `&nbsp;`, strips markdown exactly like npm
  `remove-markdown` 0.5.2 (`markdown.py`) and becomes one array item per non-blank line.
- **Team, jobs, products** return the shapes the static pages read from Strapi's GraphQL: English
  values at the top level and Hebrew under `localizations`. Only enabled items; jobs only while
  their window (open-ended when blank) contains now; products by rank.

**Caching.** Bodies are cached in the default cache under
`site_content:<endpoint>:v<schema>:<content version>:<time bucket>` for 10 minutes (mobile 1
minute, health 30 seconds). A save bumps the content version, so the next request rebuilds. On a
miss one request builds under a `cache.add` lock while the others wait up to 2 seconds for it. If
the cache is down every request reads the database. `SharedResponseMiddleware` removes the
`Vary: Cookie, Accept-Language` and cookies that session, CSRF and locale middleware add, so
these responses stay shared-cacheable.

**Failures.** A row that fails validation (`clean_fields()` and `clean()`, no queries) is left
out, logged as `site_content_row_dropped` and sent to Sentry; the rest of the response is served.
Promotions count these per content type in `meta.droppedRowCount` (`banners`, `modals`,
`sidebarAds`, outside `data`), so the browser can skip its dismissal cleanup for a type whose
payload is incomplete.
If the endpoint itself fails (database down, unexpected error) the JSON endpoints answer 503 with
`Cache-Control: no-store` and log `site_content_error`: an empty 200 would make browsers forget
every dismissal. The mobile endpoint answers `null` with `no-store` instead, which the app ignores.
Each rebuild logs `site_content_served` with the row counts.

**Expected but empty.** `manage.py check_site_content --base-url https://www.sefaria.org` compares
what the database says is live (enabled, inside its window, started and last saved at least 10
minutes ago) with what the site serves at that URL: `promotions` per surface and locale, and the
app's `/static/mobile/message-<locale>.json`. A live surface served empty, or a failing endpoint,
is checked again after `--confirm-after` seconds (default 120); only a problem seen both times
alerts: an error log `site_content_expected_but_empty`, a Sentry error, and a post to the Slack
webhook in `SITE_CONTENT_ALERT_WEBHOOK_URL` when set. It exits 1 on an alert and does nothing
while `SITE_CONTENT_SOURCE` is not `sefaria` (`--force` overrides). Meant to run every few
minutes as a CronJob; `--dry-run` prints the alert without sending it.

## Admin item JSON

`serializers.py` converts between models and the hub's item JSON (snake_case fields, nested
`locales`, and `call_to_actions` for products):

- `serialize_item(instance)` returns the item dict.
- `validate_item(Model, data, instance=None)` checks an item without writing and raises
  `ItemValidationError` with errors keyed by path, for example `locales.he.text` or
  `call_to_actions.0.locales.en.url`.
- `save_item(validated, updated_by)` writes it in one transaction; `apply_item` does both.

## Admin API (hub only)

The hub writes through `/api/admin/site-content/` (`admin_api.py`, routes in `admin_urls.py`).

Every request needs `Authorization: Bearer <SITE_CONTENT_HUB_TOKEN>` and `X-Hub-User: <editor>@sefaria.org`;
`X-Request-Id` is optional and lands in the audit row. Sessions and cookies are ignored, and CSRF
does not apply. The token is compared in constant time. Responses: token setting unset → 503
`{"error": "not_configured"}`; missing or wrong token → 401; missing or non-`@sefaria.org` user → 403.
These refusals, and every 400 (validation), 409 (stale `version`) and 413 (too large) response, are
logged as `site_content_admin_refused` with the method, path, status and request id; the last three
also name the editor, and 400s list the failing field paths. The token and submitted values are
never logged.

| Request                                                          | Result                                             |
| ---------------------------------------------------------------- | -------------------------------------------------- |
| `GET {collection}/` (`?kind=banner\|modal` for messages)         | `{"items": [...]}`, disabled items included        |
| `POST {collection}/`                                             | 201 item                                           |
| `GET {collection}/{id}`                                          | item                                               |
| `PUT {collection}/{id}` with the full item and `"version": n`    | item at version n+1                                |
| `PATCH {collection}/{id}` with `{"enabled": bool, "version": n}` | item at version n+1                                |
| `DELETE {collection}/{id}?version=n`                             | 204                                                |
| `POST images/` (multipart field `file`)                          | 201 `{"url": ...}`                                 |
| `GET meta/`                                                      | choices and field descriptions for the hub's forms |

Collections are `messages`, `sidebar-ads`, `team-members`, `job-postings` and `products`. Item JSON
is described above; read-only keys (`id`, `version`, timestamps, `updated_by`,
`strapi_document_id`) are ignored on input and unknown keys are refused.

- A stale `version` returns 409 `{"error": "conflict", "current": <stored item>}`. Writes take a
  row lock (`select_for_update`) before comparing, so two concurrent saves cannot both win.
- Validation failures return 400 `{"errors": {"<path>": ["message"]}}` with paths such as
  `locales.he.text` or `call_to_actions.0.locales.en.url`, and `non_field_errors` for the whole
  item. JSON bodies over 1 MB return 413.
- A new or changed message `internal_name` that another message of the same kind already has
  (ignoring case and surrounding spaces) is a 400 on `internal_name`: the name is the visitor's
  dismissal key, so two messages sharing it would share dismissals. An unchanged name saves, so
  pairs imported from Strapi stay editable.
- Each successful write stores `updated_by`, adds a `ContentChange` row (actor, action,
  before/after item, request id), bumps the content cache version and logs
  `site_content_change`, all bound to the same transaction.
- Images: PNG, JPEG, WebP or GIF up to 5 MB and 40 megapixels, checked with Pillow and re-encoded
  without metadata (animation kept), stored as `site-content/<uuid>.<ext>` in
  `SITE_CONTENT_IMAGE_BUCKET` through `GoogleStorageManager`. Bucket unset → 503; storage
  failure → 502.

### Settings

| Setting                     | Where it comes from                                      | Unset                                                 |
| --------------------------- | -------------------------------------------------------- | ----------------------------------------------------- |
| `SITE_CONTENT_HUB_TOKEN`    | env var from the per-environment local-settings secret   | admin API returns 503                                 |
| `SITE_CONTENT_IMAGE_BUCKET` | helm `localSettings.SITE_CONTENT_IMAGE_BUCKET` → env var | image upload returns 503; import needs `--skip-media` |

Locally, export both before `runserver` (`local_settings_example.py` reads them from the
environment). Use a long random token, the same value the hub has as its Sefaria token.

## Importing from Strapi

```
./manage.py import_strapi_content --snapshot-dir <dir> --media-dir <dir>/media --dry-run
./manage.py import_strapi_content --strapi-url https://<strapi-host> --skip-media
```

The command reads published content and, for banners, modals, sidebar ads, products and job
postings, Strapi drafts. A document with no published version is imported switched off, so old
messages can be copied without going live (`drafts_imported_off` in the report). A document that is
published keeps its published version; a locale that exists only as its draft is left out and
listed, since importing it would put it live. Call to actions and team members are read published
only. It matches rows on `strapi_document_id` (re-running
updates in place and saves only what changed), and prints counts, every default it applied to a
null or invalid Strapi value (links to `example.com` placeholders are blanked too), and every row it skipped. `--dry-run` runs the whole import and
rolls it back, uploading nothing. Media files are copied to `SITE_CONTENT_IMAGE_BUCKET` under
`site-content/`; `--skip-media` keeps the Strapi URLs. Hebrew-only team members are skipped,
since the team page lists only members published in English. Job postings missing a start or end date
are imported disabled and listed in the report, since the jobs page shows only postings with both
dates; editors set the dates and switch them on in the hub.

After an import, `./manage.py compare_mobile_message --strapi-url https://<strapi-host>` fetches the
app's interrupting message from Strapi for each locale, builds the same message from this database,
prints both when they differ, and lists every message that qualifies in the new endpoint's order. It
exits 1 on any difference. The shipped apps read whatever `/static/mobile/message-<locale>.json`
serves, so an identical body is what they will see after the switch.
