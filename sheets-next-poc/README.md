# Sheets, rebuilt: a proof of concept

A TipTap source sheet editor, a one-time converter from the current `sources[]` format, and a server-rendered sheet page.
It runs on its own and touches neither the site's code nor its database.

    npm install
    npm run load -- --public        # or sheet ids; or SHEETS_MONGO=... npm run load -- --mongo <ids>
    npm run dev                     # http://localhost:4747/sheets/<id> and /sheets/<id>/edit
    npm test && npm run test:browser
    node scripts/compare-live.ts    # raw HTML against voices.sefaria.org: search tags, words, links, size
    npm run verify                  # every loaded sheet; add `-- --mongo` for every public sheet in a local Mongo

## How it fits together

| File                              | What it does                                                                                              |
| --------------------------------- | --------------------------------------------------------------------------------------------------------- |
| `src/shared/schema.ts`            | The document format. One definition for editor, server and converter.                                     |
| `src/shared/convert.ts`           | Old sheet to new. Also cleans pasted HTML and newly added sources, so there is one way in.                |
| `src/shared/dir.ts`               | Decides right-to-left or left-to-right for each paragraph, list and table, for both page and editor.      |
| `src/server/render.ts`, `page.ts` | Sheet to HTML string. No React, no DOM, and the page runs no script.                                      |
| `src/server/store.ts`             | Saves with a revision number, refuses stale saves, keeps every revision. Files here; Mongo in production. |
| `scripts/verify.ts`               | Rebuilds what today's reader shows, and compares letters, formatting, links and structure block by block. |

## On a cauldron

Set `sheetsNext.enabled: true` in the cauldron's Helm values, with the chart and the node, asset and web images built from
this branch. Then open `https://<cauldron>/sheets-next/` on its `www` or `voices` host. It is off everywhere by default.

- Sheets and library texts come from the cauldron's own Django, with the visitor's own login, so it has the sheets that
  cauldron has.
- Anyone who can open the cauldron can read and edit, with no login, and everyone sees the edits. Only staff see the
  list of edited sheets: the server asks Django's staff-only `/api/admin/topic-prompts`.
- Edits are files on the pod, never Mongo, and are lost when the pod restarts. Run one pod only.
- `npm run build && node test/deployed.mjs` checks this setup locally with stand-ins for nginx and Django.

## Rules the format keeps

- Every block keeps its `node` number, so `/sheets/123.4` still lands on the same block.
- Whatever has no place in the new format is stored in the block's `legacy` field.
- Markup today's reader already strips is not carried over. The backup is the only copy of it.

## What readers will notice

- The page keeps today's title, description, canonical link, robots rule and breadcrumbs, and adds an h1 and Article data.
- Library footnotes open from their marker. Today their text runs on inside the source.
- Each paragraph and list gets its own direction. Today a whole block gets one.
- A source saved without a Hebrew citation shows the English one instead of nothing.
- A source with a saved side-by-side layout is shown that way. Today's reader ignores the setting.

## Not in the prototype

Sheet ownership and permissions (anyone can edit any sheet), image upload, likes, collections and "add to sheet", the connections panel, assignments, printing
options, Hebrew interface text, table editing beyond typing in cells, search indexing and topic updates on save, view counts.
