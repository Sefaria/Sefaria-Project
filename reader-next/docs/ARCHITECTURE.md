# Sefaria Reader (next) — Architecture

A from-scratch web client for the Sefaria library, built with React 19 and TanStack Start.
The feature scope is the **Feature Atlas** (`docs/features/features.json`, 962 features with IDs like `TXD-012`),
extracted from a full read of the current client in `Sefaria-Project`; each feature's rebuild status is in
`docs/features/rebuild-status.json`. Decisions: `docs/DECISIONS.md`; deployment: `docs/DEPLOYMENT.md`.

## Tenets

1. **The local library cache is the product's backbone.** Anything already fetched is never fetched again
   unless it might have changed, and it survives reloads. Reading must feel instant on revisit and work offline for
   anything seen before. See _Library cache_ below.
2. **No clever client/server sync.** The server (Sefaria API) is the source of truth. Reads are cached;
   writes are plain requests followed by invalidating the affected cache entries. No optimistic CRDTs, no live sync.
3. **The URL is the reader state.** Every panel, ref, version, language and sidebar mode is encoded in the URL using
   Sefaria's existing scheme (`/Genesis.1.1?lang=bi&with=Rashi&ven=...`), so old links keep working and
   back/forward is free. See `docs/features/inv_01_urls_routing.md`.
   Panels and side panels: a workspace of panels arranged by a layout tree, each panel owning its side panels,
   encoded in the old `p2=`/`w2=` grammar. See `docs/WORKSPACE.md`.
4. **Every book type is a first-class citizen.** Tanakh, Talmud (daf/amud), Yerushalmi, Mishnah, commentary,
   complex schemas (Siddur, Haggadah), dictionaries, alternate structures. Behaviour is driven by index metadata
   (`textDepth`, `addressTypes`, `sectionNames`, `alts`, schema nodes), never by hard-coded titles, except where the
   old client deliberately special-cases a title and the atlas records it. See `docs/BOOK_TYPES.md`.
5. **One component per job.** The component library in `src/ui` is catalogued in Storybook. Before adding a
   component, find it in Storybook; prefer a variant over a near-duplicate. Design tokens are in `src/ui/tokens/`.
6. **Everything is tested, and tests point at features.** Tests and stories reference atlas IDs
   (`// @feature TXD-012`). `npm run features:coverage` reports which atlas features have coverage.
7. **Server-rendered first paint.** Text pages render on the server (SEO, first paint), then hydrate. The server
   render seeds the client cache, so hydration never refetches.

## Layers

```
src/
  routes/            TanStack Router file routes (thin: parse URL → load via cache → render feature)
  features/          Feature modules (reader, book, library, search, topics, auth, user-history, …): composition of ui + data hooks
  server/            Server-only code: pass-through of Django's pages (pass-through.ts), route manifest, cache headers
  start.ts           Request entry: decides per request whether this client renders or Django answers
  ui/                Component library (tokens, primitives, layout, domain components) — Storybook-catalogued
  lib/
    api/             Typed Sefaria API access (vendored toolkit client) + query option factories
    cache/           Library cache: persistence, policies, section store, prefetch
    ref/             Ref ⇄ URL encoding, Hebrew numerals, daf/amud, ref arithmetic helpers
    layout/          Generic layout tree (rows/columns of leaves) for panels and side panels
    workspace/       Workspace model, pure operations, legacy sizing, URL codec (docs/WORKSPACE.md)
    i18n/            Interface strings (English/Hebrew), direction helpers
    routing/         Which paths are Django's (django-paths.ts: DJANGO_PREFIXES, LIBRARY_ONLY_PREFIXES)
    …                one folder per domain (text, connections, versions, search, topics, auth, user, analytics, …)
vendor/sefaria-toolkit/   Vendored snapshot of sefaria-frontend-toolkit (now Sefaria/sefaria-frontend-toolkit; licence: docs/VENDOR.md): API client + text-transform
fixtures/api/        Recorded real API responses per book type (unit tests never hit the network)
```

### Enforced rules

`test/architecture/architecture.test.ts` checks these on every unit run (rules in `test/architecture/rules.ts`). Violations that
existed when a rule was added are listed in `test/architecture/baseline.json` and tolerated; a new one fails, and a fixed one must
leave the baseline (`node scripts/architecture-baseline.mjs`), so the list only shrinks.

| Rule                    | What it means                                                                                          |
| ----------------------- | ------------------------------------------------------------------------------------------------------ |
| `adapter-boundary`      | Only `src/lib` adapters see API response shapes; features, routes and `src/ui` get the reader's types. |
| `ui-boundary`           | `src/ui` never reads settings, the router, config, analytics, the API or features: it receives props.  |
| `url-through-router`    | Every URL change goes through the router, never `history.replaceState`/`pushState`.                    |
| `literal-colours`       | Every colour is a token with light and dark values (`src/ui/tokens/tokens.css`).                       |
| `writes-through-helper` | Every write to Django goes through `src/lib/auth/http.ts` (session cookie and CSRF).                   |
| `lang-with-dir`         | An element that sets `lang` sets `dir` too (`src/ui/LangText`).                                        |
| `surface-boundary`      | Only `src/lib/surfaces`, `src/features/surfaces` and the shell (`__root.tsx`, `/social` routes) import surface code or `contract/`. |
| `reader-state-core-pure` | `src/lib/reader-state/core` imports nothing from `~/`, React, the router or vendored code, nor outside itself. |

### Surfaces

Another app can run inside the reader's page as a **surface**, loaded at run time; the first is the social app, behind the `social`
lab (`src/lib/labs.ts`, remote config `feature.reader.labs.social`, off by default). The contract is
`contract/surface-host.v1.ts` (what the surface exports, and the `SurfaceHost` the reader hands it: location and navigation through
the router, the reader state API, the workspace commands, the reserved `ctx`, the viewer and its identity token, the interface
language, config, reporting). `src/lib/surfaces/load.ts` fetches the release manifest (`contract/surface-manifest.v1.ts` and its
generated JSON Schema) from an allowlisted origin, links every file with its integrity hash and imports the entry; a failure is
reported and leaves the reader as it was. A surface never sees the reader's markup: it draws beside segments through
`reader.segments.layer` (`segments.ts`), marks words through `reader.segments.ranges` (`ranges.ts`) and learns the viewer's selection
through `reader.selection` (`selection.ts`), the last two as positions in one version's text (`positions.ts`). The page mount renders under `/social/*`, the persistent mount beside `<main>`
(`src/features/surfaces/SurfaceMount.tsx`). The reserved `ctx` query parameter (`src/lib/reader/ctx.ts`) is kept through the
reader's own address rewrites and left out of the canonical link, snapshots and share links. Settings: `PUBLIC_SOCIAL_*` in
`src/lib/config.ts`. Tests: `src/lib/surfaces/*.test.ts`, `src/lib/reader/ctx.test.ts`, `e2e/social-surface.spec.ts` (the reference
surface in `e2e/fixtures/social-surface`).

## Library cache

The cache engine is TanStack Query. On top of it sits a small domain layer (`src/lib/cache`).

| Layer        | What                               | Notes                                                                                      |
| ------------ | ---------------------------------- | ------------------------------------------------------------------------------------------ |
| L0 in-flight | Query deduplication                | Two components asking for the same section share one request                               |
| L1 memory    | Query cache                        | `gcTime` long (hours) so navigating back is instant                                        |
| L2 disk      | IndexedDB, **per-query** persister | Survives reloads; each entry stored separately so large libraries don't serialise one blob |
| L3 network   | Sefaria public API                 | `fetch` via the vendored, validated client (its own memory cache disabled)                 |
| SSR seed     | Dehydrated queries                 | Server-render fills L1 on the client; no refetch on hydrate                                |

**Data classes and policies** (`src/lib/cache/policies.ts`):

| Class       | Examples                                | staleTime         | Kept on disk  |
| ----------- | --------------------------------------- | ----------------- | ------------- |
| catalog     | TOC, index, shape, versions list        | 1 hour            | 30 days       |
| text        | v3 texts by section + version selection | 1 hour (staff: 0) | 30 days       |
| connections | related, links, link counts             | 1 hour            | not persisted |
| reference   | lexicon, dictionary entries             | 30 days           | 90 days       |
| search      | search results, autocomplete            | 5 min             | not persisted |
| user        | profile, saved, history, notes          | 0                 | not persisted |

Connections are memory-only (a chapter's links are megabytes).

Stale data is shown immediately and revalidated in the background (stale-while-revalidate). Freshness is D-7 (`docs/DECISIONS.md`,
2026-11-09): text and catalog are asked again at most an hour after they were fetched; staff and moderators always ask again for text.
After a write this client makes, or a return from a Django editor (`/edit/`, `/translate/`, `/add/`, `/admin/reset/`, found by the
page's referrer), the affected queries are invalidated in memory and their disk entries deleted (`src/lib/cache/invalidate.ts`). A cache _buster_
(app schema version) invalidates disk entries when response shapes change.

**Section granularity.** Texts are always fetched and cached by _section_ (e.g. `Genesis 1`, `Berakhot 2a`), never
by segment. A request for `Genesis 1:3` or `Genesis 1:3-5` resolves to its section and the segments are derived
locally. A ranged ref that spans sections is assembled from the section entries. An alias table (requested ref → section key)
is cached too, so a ref string seen once never needs the network to resolve again.

**Prefetch.** When a section renders, its `next`/`prev` sections and their link counts are prefetched at idle
priority. Hovering a table-of-contents entry prefetches that section.

## Testing

| Level       | Tool                                                                  | Scope                                                                                                |
| ----------- | --------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| Unit        | Vitest (jsdom)                                                        | `lib/*` pure logic: refs, numerals, cache policies, section derivation                               |
| Component   | Storybook stories run as Vitest browser tests (Chromium) + a11y addon | every `ui` component's states                                                                        |
| Integration | Vitest + Testing Library + MSW serving `fixtures/api`                 | routes/features against every book type                                                              |
| E2E         | Playwright (`e2e/*.spec.ts`, 76 specs; desktop and `@mobile` Pixel 7) | journeys against the dev server; API answers through the cassette proxy (`scripts/api-cassette.mjs`) |

Every book type in `fixtures/api/manifest.json` must render through the reader without errors (book-type matrix test).
