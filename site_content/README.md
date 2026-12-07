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
