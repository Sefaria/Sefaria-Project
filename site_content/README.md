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

## Admin item JSON

`serializers.py` converts between models and the hub's item JSON (snake_case fields, nested
`locales`, and `call_to_actions` for products):

- `serialize_item(instance)` returns the item dict.
- `validate_item(Model, data, instance=None)` checks an item without writing and raises
  `ItemValidationError` with errors keyed by path, for example `locales.he.text` or
  `call_to_actions.0.locales.en.url`.
- `save_item(validated, updated_by)` writes it in one transaction; `apply_item` does both.

## Importing from Strapi

```
./manage.py import_strapi_content --snapshot-dir <dir> --media-dir <dir>/media --dry-run
./manage.py import_strapi_content --strapi-url https://<strapi-host> --skip-media
```

The command reads published content only, matches rows on `strapi_document_id` (re-running
updates in place and saves only what changed), and prints counts, every default it applied to a
null or invalid Strapi value, and every row it skipped. `--dry-run` runs the whole import and
rolls it back, uploading nothing. Media files are copied to `SITE_CONTENT_IMAGE_BUCKET` under
`site-content/`; `--skip-media` keeps the Strapi URLs. Hebrew-only team members are skipped,
since the team page lists only members published in English.
