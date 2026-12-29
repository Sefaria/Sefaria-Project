# Library assets: moving saved assets into Sefaria

**Status:** 2026-12-29. Phases 1–3 and the reader's part of phase 4 are built on branches for review. Social's part is a
proposed spec, and the copy of existing assets is not built. Nothing is merged, deployed or switched on.

An asset is an interactive HTML page about a Jewish text, usually made in Claude with the `sefaria-linked-asset` skill and
saved with the MCP's `save_asset` tool. Today Sefaria Social stores them (its specs 060–064). This plan makes them library
data: Sefaria-Project owns them, next to source sheets, and Social only refers to them.

## Decisions

| #   | Decision                                                                                        | From                                                                         |
| --- | ----------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| 1   | Publishing to a Voices profile does not need the blue check. Only the reader's sidebar does.    | Akiva, 2026-12-29                                                            |
| 2   | Not in Mongo.                                                                                   | Akiva, 2026-12-29                                                            |
| 3   | Next user-facing step: assets on the user's Voices profile.                                     | Akiva, 2026-12-29                                                            |
| 4   | Records in the main Django Postgres (`library_assets` app); HTML files in their own GCS bucket. | Recommended in the conversation; Akiva then said to write and build the plan |

### Defaults not yet confirmed (each is easy to change)

| #   | Default                                                                                                                     | Why                                                                                                              |
| --- | --------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| a   | A new asset is **unlisted**.                                                                                                | How a save works today, and the default for a new sheet.                                                         |
| b   | "Verified" is a row in `VerifiedAuthor`, set by staff in Django admin.                                                      | Social's check lives on Social profiles; Sefaria cannot read it today. Social can read this one later.           |
| c   | The profile shows an asset's **current** version. The sidebar shows the version the author listed, until they list another. | A profile behaves like a sheet; the sidebar keeps Social's rule that a listed version does not change by itself. |
| d   | Limits: 5 MB a file, 20 saves a day, 2,000 segments, 100 refs.                                                              | Social's limits, unchanged.                                                                                      |
| e   | Everything is off until `LIBRARY_ASSETS_ENABLED` is true.                                                                   | Merging changes nothing in production.                                                                           |
| f   | No import from a URL.                                                                                                       | It lets a user make our server fetch addresses. Upload and the MCP cover the need.                               |

## Data model (`library_assets`, main Postgres)

| Table            | Holds                                                                                                                                |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| `Asset`          | id (UUID), owner, title, description, lang, source_url, visibility, hidden (staff takedown), current_version, sidebar_version, times |
| `AssetVersion`   | id (UUID), asset, n, sha256, storage_key, bytes, manifest (JSON), time. Never changed after saving.                                  |
| `AssetSave`      | user, time: counts saves for the daily limit, and outlives a deleted asset.                                                          |
| `AssetRef`       | asset, segment_ref, section_ref, position. Rows only for the version listed in the sidebar.                                          |
| `VerifiedAuthor` | user, who verified, when                                                                                                             |

- Ids are UUIDs as in Social, so existing assets can move with the same ids.
- Two separate settings: `visibility` (`private`, `unlisted`, `public`), open to everyone; `sidebar_version`, only for a
  verified author's public asset. Leaving `public` takes the asset out of the sidebar.
- Refs are strings, since the texts stay in Mongo. A book's rename rewrites them (`sefaria/model/dependencies.py`).
- Deleting an asset, or its owner's account, deletes the rows by cascade and the files after the commit.

## Files and serving

- `ASSETS_BUCKET` names the GCS bucket. It must **not** be public: files are read only through Django. Without it, files go to
  `ASSETS_DIR`, for development and tests.
- The files run code, so they are served only from `ASSETS_CONTENT_ORIGIN`: a separate registrable domain, never under
  `sefaria.org`. A middleware answers that host before sessions and cookies are touched, and serves nothing else there. On
  every other host the content route does not exist. With no origin set, no content is served.
- Every file gets `Content-Security-Policy: sandbox allow-scripts` that blocks loading or fetching anything, and may be framed only by the
  origins in `ASSETS_FRAME_ANCESTORS`.
- A page can still **send its own frame or tab elsewhere**; no policy on the file can stop that. The reader should limit where
  its frames may go with `frame-src`, which it does not do yet, and a shared link can lead to a page that redirects.
- Files that are not private may be cached for five minutes, so a takedown can take that long to reach everyone.
- A private asset's file needs a signed address that lasts ten minutes, given only to its owner.

## API

| Route                        | Who                                                                 |
| ---------------------------- | ------------------------------------------------------------------- |
| `GET /api/assets`            | the signed-in user's own                                            |
| `POST /api/assets`           | signed in, or an MCP token: `{html, assetId?, sourceUrl?, dryRun?}` |
| `GET /api/assets/<id>`       | anyone, unless private or hidden                                    |
| `PATCH /api/assets/<id>`     | owner: `{visibility?, sidebar?}`                                    |
| `DELETE /api/assets/<id>`    | owner                                                               |
| `GET /api/assets/<id>/open`  | redirects to the file; the link to share                            |
| `GET /api/assets/user/<uid>` | a profile's list: everything for its owner, public ones for others  |
| `GET /api/assets/ref/<ref>`  | the reader's sidebar                                                |

The answers keep the shape of Social's `/api/v1/claude-assets`, so the MCP and the reader change only the address they call.

## Phases

1. **Backend** (this repository, from `master`): the app, storage, serving, API, admin, rename and deletion.
2. **MCP** (`ai-chatbot`): `save_asset` saves to Sefaria when `SAVE_ASSETS_TO=sefaria`; it stays on Social until then.
3. **Voices profile** (this repository): an Assets tab. Owners change visibility, list in the sidebar if verified, and delete.
4. **Reader and Social:**
   - `reader-next` reads the sidebar and stored assets from Sefaria when `PUBLIC_ASSETS_SOURCE=sefaria`.
   - Social keeps shiur pins and post embeds, pointing at Sefaria's asset ids. It needs an approved spec before any code:
     sefaria-social spec 114 is the proposal.
   - Existing assets are copied with their ids, then Social's asset tables are retired. Spec 114 covers the export; the import
     command here is **not built**, since it depends on the export's agreed format.

### Order for switching on

The MCP must not move to Sefaria before Social can attach a Sefaria asset to a shiur, unless it is acceptable for newly saved
assets to be missing from shiurim for a while. Phases 1 and 3 can go live before that.

1. The product team adds the strings below in Weblate. Until then the tab would show their ids.
1. Merge and deploy phases 1 and 3, off. Create the bucket and content domain. Turn on `LIBRARY_ASSETS_ENABLED` in staging.
1. Social's side of phase 4, then copy the existing assets.
1. Switch the reader and the MCP to Sefaria together.

## For a person to do

- Apply the migration **before or with** the code, even while the feature is off: deleting or merging accounts reads the new
  tables. A book's rename also uses them, but only logs `library_assets_book_rename_failed` if it cannot; repeat it with
  `manage.py rename_book_in_library_assets <old> <new>`.

- A private GCS bucket per environment, with read, write and delete for the web pods' service account.
- A content domain with TLS, routed to the web pods with its `Host` header kept. nginx must not replace the app's
  `Content-Security-Policy`, and must not add CORS headers on that host.
- Settings: `LIBRARY_ASSETS_ENABLED`, `ASSETS_BUCKET`, `ASSETS_CONTENT_ORIGIN`, `ASSETS_FRAME_ANCESTORS`.
- The content domain in Django's `ALLOWED_HOSTS`, and `sweep_library_assets --delete` as a nightly job.
- A security review of the content host before real users.
- Decide default (b): is Django admin the home of the blue check, or does Social stay its owner?

## Not solved here

- **Open network access in a shiur.** Social gives a shiur's asset a looser policy through a grant it signs. Sefaria's content
  host has only the closed policy. The Social spec must say whether shiurim still need the open one.
- **Script CDNs.** Social can allow a list of trusted CDNs (`ASSET_TRUSTED_CDNS_ENABLED`). Sefaria's policy allows none, so if
  that is on in Social, check existing assets for CDN scripts before copying them.
- **A link straight to the tab.** `?tab=assets` opens on Sheets. So does `?tab=collections` today, so it is not new.
- **Refused files and dry runs are not rate limited.** Each is bounded by the limits above, but a signed-in user can repeat
  them. Add a request limit if it is abused.
- **Old versions.** Anyone who can open an asset can open its earlier versions, as in Social. An author who wants an old
  version gone must delete the asset.

## Strings to add in Weblate

UI strings are added only in Weblate (AGENTS.md, convention 11). English drafts, all under `user_profile.`:

| Id                            | English                                                               |
| ----------------------------- | --------------------------------------------------------------------- |
| `assets`                      | Assets                                                                |
| `no_assets_yet`               | Interactive pages you save to Sefaria will appear here.               |
| `hasnt_shared_any_assets_yet` | " hasn't shared any assets yet." (starts with a space, after a name)  |
| `assets_load_failed`          | The assets could not be loaded. Please try again.                     |
| `asset_visibility`            | Who can open it                                                       |
| `asset_private`               | Only me                                                               |
| `asset_unlisted`              | Anyone with the link                                                  |
| `asset_public`                | Everyone, on my profile                                               |
| `asset_in_sidebar`            | Show in the reader's sidebar                                          |
| `asset_update_sidebar`        | Show the latest version in the sidebar                                |
| `asset_copy_link`             | Copy link                                                             |
| `asset_link_copied`           | Link copied                                                           |
| `asset_delete_confirm`        | Delete this asset? Its link will stop working. This cannot be undone. |
| `asset_taken_down`            | Taken down by Sefaria                                                 |
| `asset_change_failed`         | That did not work. Please try again.                                  |
