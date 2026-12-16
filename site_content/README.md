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
`{"error": "not_configured"}`; missing or wrong token → 401; missing or non-`@sefaria.org` user → 403. Every refusal is logged as `site_content_admin_refused` (never with the token).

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

The command reads published content only, matches rows on `strapi_document_id` (re-running
updates in place and saves only what changed), and prints counts, every default it applied to a
null or invalid Strapi value, and every row it skipped. `--dry-run` runs the whole import and
rolls it back, uploading nothing. Media files are copied to `SITE_CONTENT_IMAGE_BUCKET` under
`site-content/`; `--skip-media` keeps the Strapi URLs. Hebrew-only team members are skipped,
since the team page lists only members published in English. Job postings missing a start or end date
are imported disabled and listed in the report, since the jobs page shows only postings with both
dates; editors set the dates and switch them on in the hub.
