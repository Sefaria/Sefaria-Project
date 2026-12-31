# reader-next: inventory of backend HTTP endpoints

Read-only inventory of every backend endpoint the `reader-next` app calls, written to design replacement read APIs on the relational
text model.

- **Source read:** worktree `<repo>`, branch `feature/reader-next-on-text-model`, commit
  `f9be5ff39f`. All `file:line` are relative to `reader-next/` (so `src/lib/text/queries.ts:58` is
  `reader-next/src/lib/text/queries.ts:58`).
- **Scope:** production source under `src/` and `server/`. Tests, stories, e2e and fixtures were read only for response shapes and
  to name dependent tests.
- **Method:** grep for `/api/`, `fetch(`, `postJson(`, `postForm(`, `deleteRequest(` and the vendored client's operations, then
  each call site was read. Nothing was run against a live API.
- **Verified / inferred:** everything is read from code unless marked _inferred_. "Fields never read" means no reader was found by
  grep outside the declaring type; it is cheap evidence, not proof.
- An earlier report on an older commit exists beside this one (`reader_next_data_needs.md`, commit `c1e706e850`). This report was
  rebuilt from the current code; where line numbers differ, this one is current.

"Moved" follows the brief: texts, versions, version state, navigation, index records and schemas, categories, terms, refs and name
resolution, links, topics and ref-topic links, lexicon, web pages / media / manuscripts, notes, text history. Not moved: sheets,
user profiles/history/sync, auth, search, calendars, CMS, notifications, linker spans, assistant.

---

## 1. Summary table

Call sites = places in production code where the request URL is built (reads unless stated). Server = runs in the Node process
(SSR route loaders, server functions, request middleware). Client = runs in the browser. A route loader runs on the server for the
first page and in the browser on in-app navigation, so loader calls are "both".

| #   | Endpoint family                                                                                                                                                                                                                                                                                    | Moved?                                                                    | Server / client                     | Normalized model seam                                                                                           | Call sites                                                 |
| --- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------- | ----------------------------------- | --------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- |
| 1   | `GET /api/v3/texts/{ref}` (reader passage)                                                                                                                                                                                                                                                         | Moved                                                                     | Both                                | `TextPassage` + `Segment` + `VersionMeta`, `src/lib/text/model.ts:15,101,115`; built by `normaliseTexts` `:239` | 1 builder (`queries.ts:58`) + URL twin `:54`; 12 consumers |
| 2   | `GET /api/v3/texts/{ref}?version=translation\|all`                                                                                                                                                                                                                                                 | Moved                                                                     | Client                              | `TranslationVersion[]`, `src/lib/versions/translations.ts:18`                                                   | 1                                                          |
| 3   | `GET /api/texts/{ref}` (v1): neighbours of an empty section                                                                                                                                                                                                                                        | Moved                                                                     | Both                                | `SectionNeighbours`, `src/lib/text/queries.ts:145`                                                              | 1                                                          |
| 4   | `GET /api/texts/{ref}` (v1): Compare page                                                                                                                                                                                                                                                          | Moved                                                                     | Both                                | `CompareSetup` `compare/queries.ts:28`; `string[]` per version                                                  | 1 builder (`:76`), 2 uses                                  |
| 5   | `GET /api/ref/{ref}`                                                                                                                                                                                                                                                                               | Moved                                                                     | Both                                | `string \| null` (first available section), `queries.ts:99`                                                     | 1                                                          |
| 6   | `GET /api/name/{q}`                                                                                                                                                                                                                                                                                | Mixed (ref resolution moved; topic/category/term/user completion not all) | Both                                | `NameResponse` `search/autocomplete.ts:36`; `boolean` in route manifest                                         | 6                                                          |
| 7   | `GET /api/index` (library TOC)                                                                                                                                                                                                                                                                     | Moved                                                                     | Both (server keeps one shared copy) | `Catalog` / `TocNode`, `src/lib/catalog/toc.ts:15,39,59`                                                        | 1                                                          |
| 8   | `GET /api/v2/raw/index/{title}`                                                                                                                                                                                                                                                                    | Moved                                                                     | Both                                | `CommentaryMeta`, `src/lib/text/commentary.ts:21`                                                               | 1 (+1 write)                                               |
| 9   | `GET /api/v2/index/{title}?with_content_counts=1&with_related_topics=1`                                                                                                                                                                                                                            | Moved                                                                     | Both                                | `IndexDetails` `catalog/index-details.ts:27`; `TocIndexRecord` to `TocStructure[]` `toc/model.ts:41,74`         | 1 (+1 delete)                                              |
| 10  | `GET /api/shape/{title}`                                                                                                                                                                                                                                                                           | Moved                                                                     | Both                                | none (`ShapeNode`, `compare/queries.ts:61`)                                                                     | 1                                                          |
| 11  | `GET /api/texts/versions/{ref}`                                                                                                                                                                                                                                                                    | Moved                                                                     | Both                                | `VersionMeta[]`, `src/lib/text/model.ts:15`                                                                     | 1                                                          |
| 12  | `GET /api/texts/translations/{lang}`                                                                                                                                                                                                                                                               | Moved                                                                     | Server only                         | `TranslationsPageModel`, `translations/translations-page.ts:135`                                                | 1                                                          |
| 13  | `GET /api/texts/random`                                                                                                                                                                                                                                                                            | Moved                                                                     | Server only                         | none (reads the `Location` header)                                                                              | 1                                                          |
| 14  | `GET /api/links/{ref}`                                                                                                                                                                                                                                                                             | Moved (sheet links mixed in by `with_sheet_links=1`)                      | Client                              | `RelatedLink[]` `connections/links.ts:11`; `CategorySummary[]` `summary.ts`                                     | 1 (+2 writes)                                              |
| 15  | `GET /api/related/{ref}?with_links=0&sheets=count`                                                                                                                                                                                                                                                 | Mixed: topics, manuscripts, media moved; sheets not; guides unclear       | Client                              | `SectionResources`, `connections/related.ts:30`                                                                 | 1                                                          |
| 16  | `GET /api/related/{ref}?private=1`                                                                                                                                                                                                                                                                 | Not moved (the reader's own sheets)                                       | Client                              | `ByRef<RelatedSheet>`, `related.ts:28`                                                                          | 1                                                          |
| 17  | `GET /api/related/{ref}/websites`                                                                                                                                                                                                                                                                  | Moved                                                                     | Client                              | `WebPageItem[]`, `connections/webpages.ts:14`                                                                   | 1                                                          |
| 18  | `GET /api/v2/topics/{slug}`                                                                                                                                                                                                                                                                        | Moved                                                                     | Both (topic page: server function)  | `EntityAnswer` `connections/entity.ts:23`; `TopicPageModel` `topics/topic-page.ts`                              | 3 (one has no caller)                                      |
| 19  | `GET /api/topics?limit=0`                                                                                                                                                                                                                                                                          | Moved                                                                     | Both                                | `TopicListItem[]`, `topics/topic-model.ts:29`                                                                   | 2                                                          |
| 20  | `GET /api/topics-toc`, `/api/topics/library-count`                                                                                                                                                                                                                                                 | Moved                                                                     | Both                                | `TopicTocNode[]`, `topics/topic-toc.ts:12`                                                                      | 3                                                          |
| 21  | `GET /api/topics/pools/{pool}`, `/api/topics/trending`, `/_api/topics/featured-topic`                                                                                                                                                                                                              | Topics moved; pools and featured topic are Django-managed (_inferred_)    | Both                                | `TopicSummary[]`, `topic-model.ts:20`                                                                           | 3                                                          |
| 22  | `GET /api/bulktext/{refs}`                                                                                                                                                                                                                                                                         | Moved                                                                     | Both                                | `Record<string, SourceText>`, `topics/topic-page-source.ts:322`                                                 | 1                                                          |
| 23  | `POST /api/ref-topic-links/...`, `POST /api/topics/generate-prompts/{slug}`, `POST /api/topic/new`                                                                                                                                                                                                 | Moved (writes; no GET is used)                                            | Client                              | n/a                                                                                                             | 4                                                          |
| 24  | `GET /api/words/{word}`, `GET /api/words/completion/{word}[/{lexicon}]`                                                                                                                                                                                                                            | Moved                                                                     | Client                              | `LexiconEntryData[]` `lexicon/lookup.ts:47`; `Completion[]` `completion.ts:14`                                  | 2                                                          |
| 25  | `GET/POST/PUT /api/lexicon-entry/...`                                                                                                                                                                                                                                                              | Moved                                                                     | Client                              | `LexiconEntryResponse`, `lexicon/admin.ts`                                                                      | 3                                                          |
| 26  | `GET /api/notes/{ref}?private=1`, `GET /api/notes/all?private=1`, `POST /api/notes/`, `DELETE /api/notes/{id}`                                                                                                                                                                                     | Moved                                                                     | Client                              | `Note`, `user/notes.ts:19`                                                                                      | 4                                                          |
| 27  | `GET /api/activity/{ref}/{lang}/{version}`                                                                                                                                                                                                                                                         | Moved (text history)                                                      | Server only                         | `SegmentHistory`, `activity/segment-history.ts:50`                                                              | 1                                                          |
| 28  | `GET /data.js` (terms and topic TOC fallback)                                                                                                                                                                                                                                                      | Moved (terms)                                                             | Server only                         | `Terms`, `translations/terms.ts:9`                                                                              | 2                                                          |
| 29  | Writes to moved domains: `POST /api/texts/{ref}`, `DELETE /api/texts/{title}`, `POST /api/version/flags/...`, `POST /api/v2/raw/index/{title}`, `DELETE /api/v2/index/{title}`, `POST/DELETE /api/category/...`, `GET/POST /api/terms/{name}`, `POST/DELETE /api/links/...`, `GET /api/async/{id}` | Moved                                                                     | Client                              | n/a                                                                                                             | 12                                                         |
| 30  | Search: `POST /api/search-wrapper/es8`, `/api/search-path-filter/{title}`, `/api/search-autocorrect`, `/api/entity-search`                                                                                                                                                                         | Not moved                                                                 | Both                                | search types                                                                                                    | 6                                                          |
| 31  | Calendars: `/api/calendars`, `/api/calendars/next-read/{parasha}`, `/api/calendars/topics/{parasha\|holiday}`                                                                                                                                                                                      | Not moved                                                                 | Both                                | calendar types                                                                                                  | 4                                                          |
| 32  | User and platform: profile, history, sync, sheets, notifications, updates, stats, auth, subscribe, feedback, remote config, CMS, assistant, social, img-gen, portals, static pages                                                                                                                 | Not moved                                                                 | Both                                | n/a                                                                                                             | about 40                                                   |

Endpoints from the brief's list that the app **does not call**: `GET /api/ref-topic-links/{ref}` (only POST), `GET /api/category/...`
(only POST/DELETE), `/api/link-summary`, `/api/manuscripts`, `/api/passages`, `/api/index/titles`, `/api/counts`. `GET /api/terms/{name}`
is called only as an existence check in the index editor (`src/lib/book/index-editor.ts:194`).

---

## 2. Shared infrastructure (applies to every family)

### 2.1 The central client

`src/lib/api/client.ts`:

- `SEFARIA_API_ORIGIN` (`:11`) is `API_ORIGIN` from `src/lib/config.ts:217`.
- `getSefariaClient()` (`:29`) wraps the vendored toolkit client: `createSefariaClient({ baseUrl, cache: false, fetch: unavailableAware, validate: Boolean(import.meta.env?.DEV) })`. Response validation against zod contracts is **on in development and tests, off in production** (`:30-32`).
- `unwrap()` (`:74`) and `apiJson()` (`:59`) share one error model: non-2xx, a non-JSON body, and a 200 with `{"error": "..."}` all throw `SefariaApiError` (`:37`) with `status` and `payload`.
- HTTP 502/503/504 throw "temporarily unavailable" (`:19-27`).

### 2.2 Cache policy

`src/lib/cache/policies.ts:19-30`, applied by `withPolicy(dataClass, options)` (`src/lib/cache/query-options.ts:9`):

| Class       | staleTime | gcTime | On disk (IndexedDB) |
| ----------- | --------- | ------ | ------------------- |
| catalog     | 1 h       | 6 h    | 30 d                |
| text        | 1 h       | 6 h    | 30 d                |
| connections | 1 h       | 30 min | no                  |
| reference   | 30 d      | 6 h    | 90 d                |
| search      | 5 min     | 30 min | no                  |
| user        | 0         | 5 min  | no                  |

- Staff: text and catalog are never fresh (`staleTimeFor`, `policies.ts:47`).
- An answer carrying API `warnings` is treated as stale at once and kept off disk (`query-options.ts:16`).
- `CACHE_BUSTER = "2026-10-29.2"` (`policies.ts:35`): disk entries under another buster are discarded. **A new response shape that changes a cached model needs a bump.**
- `src/server/cache-policy.ts` is not an API cache. It only sets `Vary` and `Cache-Control` on the HTML pages this server renders (`:13-26`). There is no server-side cache policy for API reads there.
- Server-side in-process caches of API answers do exist, each in its own module:
  - library TOC, 10 min (`src/lib/catalog/toc.ts:88-99`);
  - name check per title, 1 h, 5000 entries (`src/server/route-manifest.ts:22-24`);
  - translations page model, 10 min, failures 1 min (`src/lib/translations/translations-page.ts:192-219`);
  - topic TOC, topic list, library topic count, 1 h (`src/lib/topics/toc-source.ts:24,97-116`);
  - terms from `/data.js`, 1 h (`src/lib/translations/terms.ts:22-38`).

### 2.3 Server-side fetch behaviour

`src/server/internal-fetch.ts`: on the server `globalThis.fetch` is patched (`:47`). Every GET/HEAD gets a deadline of
`SEFARIA_API_TIMEOUT_MS` (default 8 s, `:18`); a caller may pass `deadlineMs` (`:45`). When `SEFARIA_API_ORIGIN` is plain http and
`SEFARIA_API_HOST` is set, requests carry that `Host` and `x-forwarded-proto: https` (`:76-85`). A 5xx, 408 or 429 marks the page
request as "upstream failed" so the page answers 503 (`:67`).

---

## 3. Endpoint families (moved or mixed domains)

### 3.1 `GET /api/v3/texts/{ref}`: the reader's passage

**1. URL and parameters.** Built at `src/lib/text/queries.ts:58-63` (toolkit `text.getV3Texts`), query from `passageQuery` `:38-43`:

```
/api/v3/texts/{encodeURIComponent(ref)}?version=<primary>&version=<translation>&fill_in_missing_segments=1&return_format=wrap_all_entities
```

- `version` is sent twice. Each value is `primary` / `translation` (defaults, `versionParams` `:30`) or `"<languageFamilyName>|<versionTitle>"` (`toApiVersion`, `src/lib/versions/preferences.ts:65`).
- `passageUrl` (`:50-55`) rebuilds the same URL byte for byte against the public origin for `<link rel="preload" as="fetch">`; a test keeps the two in step.
- `{ref}` is a human ref ("Genesis 1", "Rashi on Genesis 1:1", "Genesis 1:30-2:3"), percent-encoded, not the dotted URL form.

**2. Where and how cached.** Both sides. Key `["text", ref, "<primary>~<translation>"]` (`textQueryKey` `:71`, `selectionKey` `:34`), class `text`.

Consumers:

| Where                                                                                | Purpose                                                                                           |
| ------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------- |
| `src/features/reader/reader-route.ts:98` (via `loadReaderPassage`, `queries.ts:125`) | route loader: server on first page, browser on navigation                                         |
| `src/lib/text/queries.ts:204, 224, 273`                                              | planning a cold book, asking the server, loading up to 4 sections (`MAX_INITIAL_SECTIONS` `:320`) |
| `src/lib/text/queries.ts:325`                                                        | prefetch `next` and `prev`                                                                        |
| `src/features/reader/TextPanel.tsx:108`                                              | suspense queries for the loaded sections                                                          |
| `src/features/reader/TextPanel.tsx:299`                                              | last section of a range                                                                           |
| `src/features/reader/TextColumn.tsx:198`                                             | version swap of loaded sections                                                                   |
| `src/features/reader/TextColumn.tsx:226`                                             | next section on scroll                                                                            |
| `src/features/reader/ConnectionsPane.tsx:240`                                        | one request per distinct linked section, always default versions (`textQueryOptions(r, {})`)      |
| `src/features/reader/ConnectionsPane.tsx:362`                                        | preview of a source version                                                                       |
| `src/features/shared/useDictionarySearch.ts:19`                                      | checks a dictionary entry exists                                                                  |

**3. Declared type and fields read.** `RawTextsResponse`, `src/lib/text/model.ts:46-84` (a hand-written subset; the toolkit's zod contract is `zCoreV3TextsResponse`, `vendor/sefaria-toolkit/client/generated/zod.gen.ts:2579`).

Top-level fields read:

| Field                                       | Use                                                                                                  | Where                                                                                        |
| ------------------------------------------- | ---------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| `ref`                                       | canonical ref; redirect target; section identity; query key for links                                | `model.ts:271`; `queries.ts:227,252`; `TextColumn.tsx:445`                                   |
| `heRef`                                     | Hebrew title of the section and page title                                                           | `model.ts:272`; `src/lib/reader/page-title.ts:81-90`                                         |
| `sectionRef`, `heSectionRef`                | section heading; Hebrew segment labels                                                               | `model.ts:273-275`; `src/lib/connections/topics.ts:48-51`                                    |
| `sections`, `toSections`                    | start address for flattening; detect a span                                                          | `model.ts:203-215`; `queries.ts:307-309`                                                     |
| `isSpanning`                                | "daf without amud" becomes a range of sections                                                       | `queries.ts:307`                                                                             |
| `firstAvailableSectionRef`                  | where a ref above section level opens                                                                | `queries.ts:245-247`                                                                         |
| `next`, `prev`                              | scroll loading, prefetch, preload links                                                              | `queries.ts:325`; `reader-route.ts:137-146`                                                  |
| `book`                                      | title used to build every segment ref; planner compares it with the ref's title                      | `model.ts:249-251`; `src/lib/text/plan.ts:65`                                                |
| `indexTitle`, `heIndexTitle`                | book identity for index, versions, analytics; heading                                                | `reader-route.ts:127,136`; `ConnectionsPane.tsx:320`                                         |
| `categories`                                | parasha headers (`categories[1]`, `[2]`), attribution, colours, lexicon filter, dictionary detection | `src/lib/reader/parashah.ts:19-21`; `src/lib/reader/header.ts:40`; `ConnectionsPane.tsx:348` |
| `primary_category`                          | colour and settings (as `primaryCategory`)                                                           | `model.ts:280`                                                                               |
| `isComplex`                                 | book-shape cache, section heading                                                                    | `queries.ts:89`                                                                              |
| `isDependant`                               | suppress parasha headers on commentaries                                                             | `parashah.ts:20`                                                                             |
| `collectiveTitle`                           | kept on the passage                                                                                  | `model.ts:284`                                                                               |
| `textDepth`, `addressTypes`, `sectionNames` | flatten addresses; planner; range arithmetic; section heading                                        | `model.ts:201-202`; `plan.ts:66-74`; `queries.ts:82-90`                                      |
| `index_offsets_by_depth`                    | numbering offsets (Zohar-style continued numbering)                                                  | `model.ts:190-195`                                                                           |
| `alts`                                      | parasha / aliyah markers attached to segments                                                        | `model.ts:261-267`; `parashah.ts:23-48`                                                      |
| `versions[]`                                | the two shown versions: text and metadata                                                            | `model.ts:233-259`                                                                           |
| `available_versions[]`                      | version resolution, redirects, About box                                                             | `preferences.ts:87-143`; `reader-route.ts:112`; `src/lib/versions/about.ts:42`               |
| `warnings`                                  | marks the answer stale and unpersisted                                                               | `query-options.ts:16`                                                                        |

Declared but not read by any consumer found: `title`, `heTitle`, `type`, `heSectionNames`, `lengths`, `spanningRefs`, `heCollectiveTitle`.

Present in the recorded response but not declared (`fixtures/api/genesis-1/v3-texts.json`): `heTitleVariants`, `titleVariants`, `length`, `order`.

Per-version fields (`VersionMeta`, `model.ts:15-37`; `RawVersion` adds `text` `:41`):

| Field                                                                                                                                                                                               | Use                                                              | Where                                                                          |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| `text`                                                                                                                                                                                              | nested arrays of HTML strings, flattened to segments             | `model.ts:258-259`                                                             |
| `isPrimary`, `isSource`                                                                                                                                                                             | pick the two slots; split translations from sources              | `model.ts:233-237`; `preferences.ts:88,136`; `about.ts:43-44`                  |
| `versionTitle`                                                                                                                                                                                      | version identity (with a language)                               | `preferences.ts:65,92,96,134`                                                  |
| `languageFamilyName`                                                                                                                                                                                | first half of the API version selector; header language          | `preferences.ts:65`; `header.ts:66`                                            |
| `language`                                                                                                                                                                                          | language bucket ("[xx]" title suffix wins)                       | `src/lib/versions/translations.ts:36`; `about.ts:49`                           |
| `actualLanguage`                                                                                                                                                                                    | `lang` attribute of rendered text                                | `ConnectionsPane.tsx:260-261`                                                  |
| `direction`                                                                                                                                                                                         | text direction; version normalization by direction               | `preferences.ts:135-137`                                                       |
| `priority`                                                                                                                                                                                          | highest-priority translation in a language                       | `preferences.ts:67-73`                                                         |
| `shortVersionTitle`                                                                                                                                                                                 | header label of the translation                                  | `header.ts:75`                                                                 |
| `versionTitleInHebrew`, `shortVersionTitleInHebrew`, `versionSource`, `versionNotes`, `versionNotesInHebrew`, `license`, `digitizedBySefaria`, `purchaseInformationURL`, `purchaseInformationImage` | version blocks in About, Translations, book page, version editor | `src/ui/VersionInfo`, `src/ui/AboutView`, `src/ui/BookPage/BookVersionRow.tsx` |
| `status`                                                                                                                                                                                            | "locked" hides editing                                           | `ConnectionsPane.tsx`                                                          |

Declared, no reader found: `formatAsPoetry`.

`alts` leaf fields read (`AltMarker`, `model.ts:87-97`): `en[0]`, `he[0]`, `whole`, `aliyah_en`, `aliyah_he`, `parasha_en`, `parasha_he` (`parashah.ts:23-48`).

**4. Normalized model (the seam).** `normaliseTexts(raw): TextPassage` (`model.ts:239`). Components see only:

- `TextPassage` (`model.ts:115-144`);
- `Segment { ref, address[], sectionRef, primary?, translation?, alt? }` (`:101-113`), where `primary` / `translation` are raw HTML strings;
- `VersionMeta` (`:15`).

A new API that returns a flat list of addressed segments plugs in at `fetchPassage` (`queries.ts:57-69`): keep `TextPassage`, replace `normaliseTexts`. `metaFromPassage` (`queries.ts:82`) feeds the book-shape cache (`BookMeta`, `plan.ts:17`), so `book`, `indexTitle`, `textDepth`, `addressTypes`, `sectionNames`, `isComplex` must still be derivable.

**5. Domain.** Moved.

**6. Fixtures and tests.** 43 request entries in `fixtures/api/requests.json`; 38 `v3-texts.json` files (one per book type) plus `genesis-1/v3-texts-koren.json`, `section-next.json`, `section-first.json`, `section-1-31.json`. Recorded by `scripts/record-fixtures.mjs:186-196`. Tests: `src/lib/text/model.test.ts`, `queries.test.ts`, `book-types.test.ts`, `prepare.test.ts`, `segments-in-ref.test.ts`, `src/lib/reader/parashah.test.ts`, `src/lib/versions/about.test.ts`, `src/features/reader/reader-route.test.ts`.

### 3.2 `GET /api/v3/texts/{ref}?version=translation|all`: every translation of a passage

1. `src/lib/versions/translations.ts:126`: `version=translation|all`, `fill_in_missing_segments=0`. No `return_format`.
2. Client only (`ConnectionsPane.tsx:309`, enabled in the Translations views). Key `["translations", ref]`, class `text`.
3. Reads only `versions[]` filtered to `!isSource` (`:127`). `TranslationVersion` (`:18-33`): `versionTitle`, `versionTitleInHebrew`, `shortVersionTitle`, `shortVersionTitleInHebrew`, `language`, `languageFamilyName`, `direction`, `isSource`, `versionSource`, `digitizedBySefaria`, `license`, `purchaseInformationURL`, `text`. `text` is joined to one HTML string by `previewHtml` (`:66-70`).
4. Seam: `TranslationVersion[]`, then `bucketTranslations` (`:39`) to `Record<languageCode, TranslationVersion[]>`.
5. Moved.
6. Fixture `fixtures/api/genesis-1/v3-translations-all-1-1.json` (read directly by tests and stories; not in `requests.json`).

### 3.3 `GET /api/texts/{ref}` (v1): two unrelated uses

**(a) Neighbours of an address with no text.** `src/lib/text/queries.ts:161`: `?commentary=0&pad=0`, raw `fetch`.

- Both sides (inside `loadReaderPassage`). Key `["section-neighbours", ref]`, class `text` (`:173`).
- Fields read (`:165-170`): `sectionRef`, `prev`, `next`, and only whether `text` or `he` holds any non-empty string (`anyText` `:153`). A 200 with `error` means "address unknown".
- Seam: `SectionNeighbours { known, sectionRef, hasText, prev, next }` (`:145`). Used by `sectionToOpenInstead` (`:183`).
- It is called only after v3 answered 404 with a message matching `/We have no text/` (`isEmptySection`, `:317`).

**(b) Compare page.** `src/lib/compare/queries.ts:76`:

```
/api/texts/{dotted ref}?[ven|vhe=<title with _ for spaces>&]commentary=0&context=0&pad=0&wrapLinks=0&multiple=0&stripItags=0&transLangPref=&firstAvailableRef=1&fallbackOnDefaultVersion=1
```

- Both sides (`src/features/compare/compare-route.ts:25,30`; `ComparePage.tsx:25,84`). Keys `["compare","setup",ref]` (class `catalog`) and `["compare","text",ref,lang,versionTitle]` (class `text`).
- Fields read: `ref`, `sectionRef`, `sections.length`, `textDepth`, `isSpanning`, `spanningRefs`, `next` (`:106-127`); `he` or `text` as the list of segment strings (`:148-150`).
- Seam: `CompareSetup` (`:28`) and `string[]`.

Both moved. Fixtures: none in `requests.json` for v1 texts. `src/lib/text/queries.test.ts` stubs the neighbours call with an inline answer `{sectionRef, prev, next, text, he}` (`:103`, `:310`).

### 3.4 `GET /api/ref/{ref}`

1. `src/lib/text/queries.ts:100`, raw `fetch`, no parameters.
2. Both sides. Key `["first-section", ref]`, class `text` (`:107`). Called only for a ref with no sections that the planner cannot place (`:258-265`).
3. Fields read: `is_ref`, `navigation_refs.first_available_section_ref` (`:103-104`). Nothing else.
4. Seam: `string | null`.
5. Moved.
6. No fixture.

### 3.5 `GET /api/name/{q}`

| Call site                                    | Parameters                                                                                         | Side                                                                        | Fields read                                                                                                                 |
| -------------------------------------------- | -------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| `src/server/route-manifest.ts:56`            | `ref_only=1&limit=0`, 3 s timeout                                                                  | Server only, per first path segment that is not a catalog title; cached 1 h | `is_ref`                                                                                                                    |
| `src/lib/compare/queries.ts:71` (used `:95`) | `ref_only=1&limit=0`                                                                               | Both                                                                        | `is_ref`, `ref`, `is_book`, `sections.length`, `internalSections`, `index`                                                  |
| `src/lib/compare/queries.ts:168`             | `ref_only=1`                                                                                       | Client, before a write                                                      | `is_segment`, `url`                                                                                                         |
| `src/lib/search/autocomplete.ts:60`          | repeated `type=` (default `Topic`, `ref`, `TocCategory`, `Term`), `topic_pool=library` unless null | Client                                                                      | `is_ref`, `is_book`, `ref`, `type`, `key`, `topic_slug`, `completions`, `completion_objects[{title,key,type}]` (`:103-163`) |
| `src/lib/topics/topics-api.ts:152`           | `limit=20&type=Topic&topic_pool=library&exact_continuations=1&order_by_matched_length=1`           | Client                                                                      | `completion_objects[{key,title,type}]`                                                                                      |
| `src/lib/topics/topic-page-source.ts:219`    | `limit=50&type=Topic&topic_pool=library`                                                           | Server (fallback when the topic has no `pools`)                             | `completion_objects[].key`                                                                                                  |

- `nameQueryOptions` callers: header search (`src/features/shell/useHeaderSearch.ts:35,42,47`), moderator topic search with `["Topic"]` and no pool (`ConnectionsPane.tsx:463`), ref check in the lexicon editor (`ConnectionsPane.tsx:786`), index editor author and topic checks with `["AuthorTopic"]` / `["Topic"]` (`src/features/book/BookRoute.tsx:136,147`).
- Cache: key `["name", text, types, pool]`, class `search`, staleTime 10 min (`autocomplete.ts:57-64`).
- Declared: `NameResponse` (`autocomplete.ts:36-46`), `Completion` (`:28-35`); `is_primary`, `order`, `topic_pools` are declared and not read.
- Domain: mixed. Ref recognition (`is_ref`, `ref`, `url`, `is_book`, `is_segment`, `sections`, `internalSections`, `index`) is moved. Completion over topics, categories, terms is moved data served by an autocompleter. The header also handles `Collection` and `User` suggestion types (`SuggestionType`, `:68`), which are not moved.
- Fixtures: 7 `fixtures/api/search/name-*.json`. Test: `src/lib/search/autocomplete.test.ts`; `src/server/route-manifest.test.ts`.

### 3.6 `GET /api/index`: the library table of contents

1. `src/lib/catalog/toc.ts:80` (toolkit `index.getIndex`), no parameters.
2. Both.
   - Server: one shared copy for 10 min, `serverCatalogTree` (`:88-99`). Used by the route manifest (`route-manifest.ts:29`), the translations page (`translations-page.ts:243`) and the topic page (`topic-page-source.ts:245`).
   - Browser: `tocQueryOptions` (`:102`), key `["catalog","toc"]`, class `catalog`. The raw tree is stored; `buildCatalog` runs as `select`.
   - Library pages put only a slice in the HTML (`src/lib/library/catalog-slice.ts:11`, key `["catalog","slice",path]`).
   - Browser consumers: `ConnectionsPane.tsx:189`, `SearchRoute.tsx:65`, `LibraryRoute.tsx:37,49`, `BookRoute.tsx:49,57`, `UserHistoryRoute.tsx:85`, `UpdatesRoute.tsx:33`, `NotificationsRoute.tsx:34`, `TorahTrackerRoute.tsx:45`.
3. Declared: `TocBook` (`:15-37`), `TocCategory` (`:39-54`). Fields read:
   - Book: `title` (map key; route ownership), `heTitle`, `categories`, `primary_category`, `order`, `enShortDesc`, `heShortDesc`, `enDesc`, `heDesc` (link summary descriptions, `src/lib/connections/summary.ts:121-126`), `corpus`, `dependence`, `base_text_titles`, `base_text_mapping`, `collectiveTitle`, `heCollectiveTitle` (`src/routes/$.tsx:55`), `hidden`, `base_text_order`, `isCollection`, `slug` (category pages, `src/lib/library/category-model.ts`).
   - Category: `category`, `heCategory`, `enShortDesc`, `heShortDesc`, `enDesc`, `heDesc`, `isPrimary`, `searchRoot` (`src/lib/search/search-page.ts`), `order`, `base_text_order`, `contents`.
4. Seam: `Catalog { topCategories, books: Map<title, TocBook>, tree }` (`:59-65`), built by `buildCatalog` (`:67`).
5. Moved.
6. Fixture `fixtures/api/_toc/toc.json`. Tests: `src/lib/catalog/toc.test.ts`, `src/lib/library/catalog-slice.test.ts`, `category-model.test.ts`, `src/lib/connections/terms.test.ts`, `connections.test.ts`, `src/lib/search/search-page.test.ts`, `src/lib/translations/translations-page.test.ts`, `src/lib/topics/toc-source.test.ts`.

### 3.7 `GET /api/v2/raw/index/{title}`

1. `src/lib/text/commentary.ts:66` (toolkit `index.getV2Index`), no parameters.
2. Both. Key `["catalog","index",title]`, class `catalog`. Callers: `reader-route.ts:127,136` (every text page load), `TextPanel.tsx:607`, `src/features/workspace/open-ref.ts:20`, `src/features/workspace/links.tsx:311`.
3. Declared `CommentaryMeta` (`:21-32`). Fields read:
   - `corpora[0]`: key of the version-preference cookie (`reader-route.ts:127,136`; `TextPanel.tsx:607`).
   - `title`, `dependence`, `base_text_titles`, `base_text_mapping`, `collective_title`: commentary-to-base conversion (`commentary.ts:34-57`) and linked panels (`src/lib/text/link-map.ts:28-58`).
   - Zod contract: `zRawIndexJson`, `zod.gen.ts:1516`.
4. Seam: `CommentaryMeta`.
5. Moved.
6. Fixtures `genesis-1/index.json`, `rashi-on-genesis-1/index.json`. No test names the file directly (_by grep_).

The same URL is the target of the index editor's `POST` (`src/lib/book/index-editor.ts:161`), whose payload type is `IndexRecord` (`:20-35`).

### 3.8 `GET /api/v2/index/{title}?with_content_counts=1&with_related_topics=1`

1. `src/lib/catalog/index-details.ts:53` (toolkit `index.getIndexV2`).
2. Both. Key `["catalog","index-details",title]`, class `catalog`. Callers: `src/features/book/book-route.ts:30` (loader: decides "is this URL a book page?"), `BookRoute.tsx:47`, `ConnectionsPane.tsx:349` (About, Navigation, sidebar search, lexicon edit).
3. Two overlapping declared types read the same answer.

   `IndexDetails` (`index-details.ts:27-46`):

   | Field                                                                                           | Use                                                   | Where                                                 |
   | ----------------------------------------------------------------------------------------------- | ----------------------------------------------------- | ----------------------------------------------------- |
   | `title`                                                                                         | canonical title; 301 when the URL spells it otherwise | `book-route.ts:34-38`                                 |
   | `heTitle`, `enDesc`, `heDesc`, `heShortDesc`                                                    | page head and About                                   | `book-route.ts:41-42`; `src/lib/versions/about.ts:28` |
   | `categories`                                                                                    | category label and link                               | `src/lib/book/book-page.ts:21-38`                     |
   | `authors[{en,he,slug}]`                                                                         | author line                                           | `about.ts:13-16`                                      |
   | `compPlaceString`, `compDateString`, `pubPlaceString`, `pubDateString`, `compPlace`, `pubPlace` | "Composed:" line                                      | `about.ts:19-25`                                      |
   | `relatedTopics[{slug,title}]`                                                                   | About and book page                                   | `src/ui/AboutView/AboutView.tsx`, `BookRoute.tsx`     |
   | `lexiconName`, `schema.lexiconName`, `schema.nodes`                                             | dictionary search box                                 | `ConnectionsPane.tsx:350`                             |
   | undeclared, read through a cast: `firstSectionRef`, `dedication{en,he}`, `dependence`           | Start Reading, dedication, category label             | `BookRoute.tsx:47`                                    |

   `TocIndexRecord` / `TocNodeRecord` (`src/lib/toc/model.ts:19-48`), read by `tocStructures` (`:284`):

   | Level | Fields                                                                                                                                                                                                                                                                                                                             |
   | ----- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
   | Index | `title`, `schema`, `alts{name: node}`, `default_struct`, `exclude_structs`                                                                                                                                                                                                                                                         |
   | Node  | `nodeType` (`JaggedArrayNode`, `ArrayMapNode`, `DictionaryNode`), `title`, `heTitle`, `default`, `includeSections`, `depth`, `addressTypes`, `sectionNames`, `content_counts`, `lengths[0]`, `index_offsets_by_depth["1"]`, `toc_zoom`, `refs[]`, `wholeRef`, `offset`, `addresses`, `skipped_addresses`, `headwordMap`, `nodes[]` |

   `displayFixedTitleSubSections` is set by the client, not read from the API (`toc/model.ts:247`). Declared and not read: `categories` on `TocIndexRecord`. Zod contract: `zCoreIndexResponse` (`zod.gen.ts:2864`).

4. Seam: `TocStructure[]` of `TocItem` (`toc/model.ts:50-79`) for the table of contents; `IndexDetails` for About and the book page. A new API could return the TOC tree already resolved (labels, refs, emptiness) and replace `tocStructures`.
5. Moved.
6. Fixtures: 7 `index-contracted.json` (Genesis, Berakhot, Jastrow, Mishneh Torah, Pesach Haggadah, Rashi on Genesis, Zohar). Tests: `src/lib/toc/model.test.ts`, `src/lib/versions/about.test.ts`.

### 3.9 `GET /api/shape/{title}`

1. `src/lib/compare/queries.ts:115`, raw `fetch`, no parameters. Called only when the Compare ref is above section level.
2. Both (inside `fetchCompareSetup`, cached under `["compare","setup",ref]`).
3. Fields read: `title`, `chapters` (nested counts), walked by `subrefCount` (`:80-87`).
4. No model; yields `refArray: string[]`.
5. Moved.
6. Recorded by the script (`record-fixtures.mjs:205`) but not kept (`scripts/fixtures/keep.txt` has no `shape.json`).

### 3.10 `GET /api/texts/versions/{ref}`

1. `src/lib/versions/book-versions.ts:17` (toolkit `text.getTextVersions`), no parameters. `{ref}` is a book title or a segment ref.
2. Both. Key `["versions", ref]`, class `catalog`. Callers: `book-route.ts:40`, `BookRoute.tsx:48`, `src/routes/$.tsx:75` (old `/{ref}/{lang}/{version}` URL: finds `languageFamilyName` by `versionTitle`), `compare-route.ts:29`, `ComparePage.tsx:66`, `ConnectionsPane.tsx:281` (count of translations of the selected verse), `ConnectionsPane.tsx:358` (About).
3. Declared as `VersionMeta[]` (`model.ts:15`). The answer may be an array or an object keyed by language; both are accepted (`book-versions.ts:19`). Fields read: `isSource` (translation count, `ConnectionsPane.tsx:282`), `versionTitle`, `language`, `languageFamilyName`, `actualLanguage`, `priority`, `isPrimary`, plus the display fields listed in 3.1 (`src/ui/BookPage/BookVersionRow.tsx`, `version-order.ts`, `src/ui/DownloadVersions/DownloadVersions.tsx`). Compare buckets by `versionTitle` suffix or `language` (`compare/queries.ts:139-143`).
4. Seam: `VersionMeta[]`.
5. Moved.
6. Fixtures `versions.json` for Genesis, Berakhot, Rashi on Genesis. Tests: `src/ui/BookPage/version-order.test.ts`, `src/ui/DownloadVersions/DownloadVersions.test.tsx`.

### 3.11 `GET /api/texts/translations/{lang}`

1. `src/lib/translations/translations-page.ts:187`, raw `fetch`.
2. Server only (server function `loadOnServer` `:239-246`; model shared 10 min). The browser asks the server function. Query key `["translations","page",slug]`, class `catalog`, no retry (`:252-259`).
3. `RawTranslations = Record<corpus, Record<category, RawTranslationItem[]>>` (`:105-115`). Fields read: `title`, `url` (a reader URL or a `/texts/...` category URL, parsed at `:157-160`), `order[0]`. Declared and not read: `versionTitle`, `rtlLanguage`.
4. Seam: `TranslationsPageModel` (`:135-138`), built by `buildTranslationsPage` (`:149`) from this answer, the library TOC and the terms.
5. Moved.
6. Fixtures `fixtures/api/_translations/{ar,de,en}.json`. Test: `src/lib/translations/translations-page.test.ts`.

### 3.12 `GET /api/texts/random`

`src/server/redirects.ts:54`, server only, `redirect: "manual"`. Reads only the `Location` header and turns `/api/texts/<ref>` into a 302 to `/<ref>` for `/random/link`. Moved. No fixture. Test: `src/server/redirects.test.ts`.

### 3.13 `GET /api/links/{ref}`

**1. URL.** `src/lib/connections/queries.ts:19` (toolkit `related.getLinks`): `?with_text=0&with_sheet_links=1`. `{ref}` is always a display section ref.

**2. Where and cache.** Client only (`useQuery` / `useQueries`; not fetched during SSR, _inferred from TanStack Query behaviour_; the source comment at `TextColumn.tsx:444` says "fetched after hydration"). Key `["links", sectionRef]`, class `connections` (memory only). Callers: `TextColumn.tsx:445` (one per loaded section, for the dots), `ConnectionsPane.tsx:190`, `src/features/workspace/links.tsx:300` (linked panels).

**3. Declared type and fields read.** `RelatedLink`, `src/lib/connections/links.ts:11-35`. Zod contract `zCoreLinkResponse` (`zod.gen.ts:2738`).

| Field                                                   | Use                                                                                   | Where                                                                 |
| ------------------------------------------------------- | ------------------------------------------------------------------------------------- | --------------------------------------------------------------------- |
| `_id`                                                   | dedupe per segment for counts; list key                                               | `queries.ts:45`; `ConnectionsPane.tsx:256`                            |
| `anchorRefExpanded[]`                                   | which segments a link attaches to: dots, selection filter, base-to-commentary mapping | `queries.ts:44`; `links.ts:47,111`; `src/lib/text/link-map.ts:69`     |
| `anchorRef`                                             | dedupe key; fallback anchor                                                           | `links.ts:40`; `link-map.ts:69`                                       |
| `sourceRef`                                             | the linked text: which section to fetch, what to cut out, link target, sort key       | `ConnectionsPane.tsx:239-259`; `links.ts:103`; `link-map.ts:71-78`    |
| `sourceHeRef`                                           | Hebrew citation; Hebrew sort key                                                      | `ConnectionsPane.tsx:258`; `links.ts:103`                             |
| `category`                                              | summary groups; filter; commentary numbering                                          | `summary.ts:150`; `links.ts:88-91`; `ConnectionsPane.tsx:262`         |
| `type`                                                  | drop `essay` from counts and summary; dedupe key                                      | `queries.ts:43`; `links.ts:40,51,90`                                  |
| `collectiveTitle.en`, `.he`                             | book row name; filter name                                                            | `summary.ts:118,128`; `links.ts:66,91`; `ConnectionsPane.tsx:874-907` |
| `index_title`                                           | look the book up in the TOC; same-book sort                                           | `summary.ts:121,132`; `links.ts:102`                                  |
| `sourceHasEn`                                           | "has English" flag per category and book                                              | `summary.ts:152,155`                                                  |
| `anchorVerse`                                           | primary sort key; number beside a comment                                             | `links.ts:101`; `ConnectionsPane.tsx:262`                             |
| `commentaryNum`                                         | order within one book; first comment for linked panels                                | `links.ts:102`; `link-map.ts:80`                                      |
| `displayedText{en,he}`, `anchorVersion{language,title}` | essays shown for the version on screen ("ALL", "NONE" or a title)                     | `summary.ts:199-210`; `links.ts:90`                                   |

Declared, no reader found: `ref`, `heTitle`, `compDate`, `inline_reference`, `isSheet`. Present in the recorded response and not declared: `sourceVersion`.

**4. Seams.**

- `RelatedLink[]` is used directly by the pane.
- `linkCountsBySegment(links, filter, lookup): Record<segmentRef, number>` (`queries.ts:39`) for the dots.
- `linkSummary(...)`: `CategorySummary[]` with `BookSummary[]` (`summary.ts:113-181`).
- `LinkedTextItem` (`src/ui/ConnectionsPanel/TextList.tsx:24`) for the list, assembled at `ConnectionsPane.tsx:246-265` from a link row plus a separately fetched `TextPassage`.

A new API could serve three smaller things: per-segment counts, a summary by category and book, and a page of link rows with their text.

**5. Domain.** Moved. `with_sheet_links=1` mixes in sheet links from library collections (`queries.ts:11-13`), which is sheet data.

**6. Fixtures and tests.** `fixtures/api/genesis-1/links.json` (681 rows). Tests: `src/lib/connections/queries.test.ts`, `connections.test.ts`.

Writes on the same path: `POST /api/links/` with `json={refs,type}` (`src/lib/user/sheets.ts:80`), `DELETE /api/links/{id}` (`:74`).

### 3.14 `GET /api/related/{ref}`

**(a) Section resources.** `src/lib/connections/related.ts:107` (toolkit `related.getRelated`): `?with_links=0&sheets=count`.

- Client only. Key `["resources", sectionRef]`, class `connections`. Enabled only in the Resources, Topics, Manuscripts and Torah Readings views (`ConnectionsPane.tsx:276`). The abort signal is deliberately not passed (`related.ts:137-150`).
- The exact URLs are pinned in `fixtures/varnish/related-client-urls.json`, checked by `related.test.ts` and by Django's `reader/tests/related_api_test.py` against the Varnish ban pattern. **A change of URL must keep that pair in step.**
- Fields read (`RawRelated`, `:98-104`); every list is regrouped per segment by `groupByRef` (`:49-56`) using `anchorRefExpanded`, else `expandRange(anchorRef)`:

| List            | Fields read                                                                                                                                 | Where                                                                                 |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| `sheets[]`      | `id`, `anchorRef`, `anchorRefExpanded` (count of distinct ids only)                                                                         | `related.ts:85,111`                                                                   |
| `topics[]`      | `topic` (slug), `title{en,he}`, `order.pr`, `description{en,he}`, `dataSource{en,he}`, anchors                                              | `src/lib/connections/topics.ts:26-38`                                                 |
| `manuscripts[]` | `manuscript_slug`, `page_id`, `image_url`, `thumbnail_url`, `manuscript{title,he_title,description,he_description,license,source}`, anchors | `src/lib/connections/media.ts:10-23,55`; `src/ui/ManuscriptsView/ManuscriptsView.tsx` |
| `media[]`       | `media_url`, `start_time`, `end_time`, `source`, `source_he`, `source_site`, `license`, `description`, `description_he`, `anchorRef`        | `media.ts:25-37,58`                                                                   |
| `guides[]`      | anchors only, for a count                                                                                                                   | `related.ts:93`                                                                       |

- Not read: `links`, `notes`, and on topic rows `class`, `descriptions`, `is_sheet`, `linkType`, `pools`, `shouldDisplay`, `titleIsTransliteration` (present in the fixture).
- Seam: `SectionResources` (`related.ts:30-36`) and `ResourceCounts` (`:60-69`).
- Domain: mixed. Topics, manuscripts and media are moved; sheets are not; guides are a Django-managed app (_inferred from the project guide; no guide fields are read here_).
- Fixture `fixtures/api/genesis-1/related.json`, mapped from both `?with_sheet_links=1` and `?with_links=0&sheets=count`. Tests: `src/lib/connections/related.test.ts`, `topics.test.ts`, `media.test.ts`.

**(b) The reader's own sheets.** `related.ts:127`: `/api/related/{dotted ref}?private=1`, raw same-origin `fetch` with the session cookie. Key `["user","related-private",uid,sectionRef]`, staleTime 30 s. Reads `sheets[{id,anchorRef,anchorRefExpanded}]`. Not moved.

### 3.15 `GET /api/related/{ref}/websites`

1. `src/lib/connections/webpages.ts:35` (toolkit `related.getRelatedWebsites`), no parameters. `{ref}` is a segment ref (one request per selected segment, `ConnectionsPane.tsx:384`).
2. Client only. Key `["webpages", ref]`, class `connections`. The Resources row shows a count only if the pages are already cached (`ConnectionsPane.tsx:279`, `enabled: false`).
3. `WebPageItem` (`:14-28`); the body may be an array or `{webpages: [...]}` (`:37`). Fields read: `url`, `title`, `description`, `linkerHits`, `siteName`, `favicon`, `authors`, `articleSource{title,related_parts}`, `anchorRef`, `anchorRefExpanded.length` (`:54-103`; `src/ui/WebPagesView/WebPagesView.tsx:72`). Declared, no reader found: `domain`.
4. Seam: `WebPageItem[]`, then `sortPages`, `mergePages`, `sitesOf` (`:54-96`).
5. Moved.
6. Fixture `fixtures/api/berakhot-2a/websites-2a-1.json`. Test: `src/lib/connections/webpages.test.ts`.

### 3.16 `GET /api/v2/topics/{slug}`

| Call site                                              | Parameters                                                                                                                                                                                                                                   | Side and cache                                                                                 | Fields read                                                                                              |
| ------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| `src/lib/connections/entity.ts:34`                     | `annotate_time_period=1&with_html=0&with_links=0&annotate_links=0&with_refs=0&group_related=0&with_indexes=0`                                                                                                                                | Client. Key `["entity", slug]`, class `reference`                                              | `slug`, `primaryTitle{en,he}`, `description`, `timePeriod{name,yearRange}`, `possibilities[]` (`:17-41`) |
| `src/lib/topics/topic-page-source.ts:96` (used `:248`) | `annotate_time_period=1&ref_link_type_filters=<about\|popular-writing-of or popular-writing-of>&with_html=1&with_links=1&annotate_links=1&with_refs=1&group_related=1&with_indexes=1`; cookie `interfaceLang=english\|hebrew`; 30 s deadline | Server function only. Key `["topics","page",slug,lang]`, class `search`, no retry (`:264-272`) | see below                                                                                                |
| `topic-page-source.ts:400`                             | same URL, both filters, with credentials                                                                                                                                                                                                     | Client, staff only, before a write                                                             | `refs.about.refs[]` whole rows                                                                           |
| `src/lib/topics/topics-api.ts:132`                     | same as the page but `with_html=0`                                                                                                                                                                                                           | no caller found in production code                                                             | n/a                                                                                                      |

Topic page fields read (`ApiTopic`, `topic-page-source.ts:69-89`; mapped by `topicPageModel` `:150-206`):

- `slug`, `primaryTitle`, `description`, `image{image_uri,image_caption}`, `ref{en,he,url}`, `parasha`, `portal_slug`, `properties[key].value`, `timePeriod`, `numSources`, `shouldDisplay`, `data_source`, `pools`, `isAmbiguous`.
- `links{type: {title, pluralTitle, shouldDisplay, links[{topic,title,order.tfidf,shouldDisplay,pools,isCategory}]}}`.
- `refs{linkType: {refs[{ref,is_sheet,order,descriptions{en,he}{title,prompt,ai_title,ai_context,published,review_state}}]}}`.
- `indexes[{url,title,description}]`.

The server function also uses the topic TOC, the A-Z list and the library TOC to add category, siblings and each source's book (`:245-260`). The book of a source is found by longest known title prefix of its `ref` (`bookOfRef`, `:127-133`).

Seam: `TopicPageModel` (declared in `src/lib/topics/topic-page.ts`; built at `topic-page-source.ts:150`). Domain: moved. Fixtures: none in `fixtures/api`. Tests in `src/lib/topics/`: `topic-page.test.ts`, `topic-model.test.ts`, `topic-toc.test.ts`, `toc-source.test.ts` (there is no `topic-page-source.test.ts`; which of these assert on the raw topic shape was not checked).

### 3.17 Other topic reads

| Endpoint                                          | Built at                                                                                                                                                                      | Side, cache                                               | Fields read                                                                                                                                              |
| ------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/topics?limit=0`                         | `toc-source.ts:91` (server, 1 h, 30 s deadline); `topics-api.ts:117` (browser, key `["topics","list"]`, 1 h)                                                                  | Both                                                      | `TopicListItem`: `slug`, `primaryTitle`, `titles[{text,lang,primary}]`, `description`, `shouldDisplay`, `displayOrder`, `pools` (`topic-model.ts:20-31`) |
| `GET /api/topics-toc`                             | `toc-source.ts:60` (server, 1 h; falls back to parsing `topic_toc:` out of `/data.js`, `:34-66`); `topic-toc.ts:50` (browser, key `["catalog","topic-toc"]`, class `catalog`) | Both                                                      | tree of `{slug, primaryTitle, children, shouldDisplay, displayOrder, pools, description, categoryDescription}` (`topic-toc.ts:12-22`)                    |
| `GET /api/topics/library-count`                   | `toc-source.ts:77` (falls back to scraping `"numLibraryTopics": N` from `/topics` HTML, `:82-83`)                                                                             | Server                                                    | `count`                                                                                                                                                  |
| `GET /api/topics/pools/{pool}?n=`                 | `topics-api.ts:33`                                                                                                                                                            | key `["topics","pool",pool,n]`, never refetched, gcTime 0 | `TopicSummary[]`                                                                                                                                         |
| `GET /api/topics/trending?n=&pool=general_<lang>` | `topics-api.ts:44`                                                                                                                                                            | class `search`, staleTime 1 day                           | `TopicSummary[]`                                                                                                                                         |
| `GET /_api/topics/featured-topic?lang=`           | `topics-api.ts:60`                                                                                                                                                            | class `search`, staleTime 1 day                           | `topic{...TopicSummary, secondary_image_uri, image}`                                                                                                     |

Server functions slice these for the browser: `readTopicTocPage`, `readTopicTocIndex`, `readNumLibraryTopics`, `readAzSlice` (`toc-source.ts:150-183`). Domain: topics moved; pools and the featured topic are managed in Django's Postgres apps (_inferred from the project guide, not from this code_). Fixtures: none. Test: `src/lib/topics/toc-source.test.ts`.

### 3.18 `GET /api/bulktext/{refs}`

1. `src/lib/topics/topic-page-source.ts:302-308`: `/api/bulktext/{refs joined by "|", encoded}?asSizedString=true&minChar=500&maxChar=600[&transLangPref=<lang>]`. Refs are split so each URL stays under about 3800 characters (`partitionForUrl`, `:280-299`); the page asks 70 refs at a time (per the module comment `:9`).
2. Both (`src/features/topics/TopicPageRoute.tsx:78` in the loader; `:344` in the browser). Key `["topics","bulktext",transLangPref,...refs]`, class `text` (`:322-338`).
3. `ApiBulkText` (`:313-319`): map of ref to `{ref, heRef, en, he, error}`. `en` and `he` are HTML, sanitized keeping `span[class]`.
4. Seam: `Record<string, SourceText>`.
5. Moved.
6. No fixture.

This is the only caller of bulktext. The sidebar's linked texts do **not** use it; they fetch whole sections through v3 (3.13).

### 3.19 `GET /api/words/{word}` and completion

- **Lookup.** `src/lib/lexicon/lookup.ts:129-134` (toolkit `lexicon.getWords`): `?always_consonants=1&never_split=1[&lookup_ref=<segment ref>]`; the word is NFC-normalized. Client only (`ConnectionsPane.tsx:372`). Key `["lexicon","v2",word,ref]`, class `reference` (30 days fresh, 90 days on disk).
- Declared `LexiconEntryData` (`:47-75`), `EntrySense` (`:27-40`). Fields read: `headword`, `parent_lexicon`, `alt_headwords`, `content{senses[], definition, alternative, notes, grammar.verbal_stem, morphology, ...}`, `language_code`, `language_reference`, `notes`, `derivatives`, the BDB fields, `parent_lexicon_details{name,to_language,text_categories,index_title,source,source_url,attribution,attribution_url}`.
  - `text_categories` is compared with the passage's `categories.join(", ")` (`:88-95`).
  - `index_title` plus `headword` builds a ref "`<index_title>, <headword>`" (`src/ui/LexiconEntry/LexiconEntry.tsx:151`).
  - `normalizeEntry` (`:117`) makes every HTML field a string (Ben Yehuda sends arrays).
- **Completion.** `src/lib/lexicon/completion.ts:20`, raw `fetch`, `/api/words/completion/{word}[/{lexicon}]`. Answer `[[headword, form], ...]`. Key `["lexicon-completion",lexicon,term]`, class `search`. Caller `src/features/shared/useDictionarySearch.ts:13`.
- Seams: `LexiconEntryData[]`, `Completion[]`. Moved.
- Fixtures `genesis-1/words-bereshit.json`, `jastrow-abba-1/words.json`. Tests: `src/lib/lexicon/lookup.test.ts`, `completion.test.ts`, `src/ui/LexiconView/LexiconView.test.tsx`.
- **Moderator entry editing.** `GET /api/lexicon-entry/{lexicon}/{headword}` (`src/lib/lexicon/admin.ts:63`, with credentials, key `["user","lexicon-entry",...]`), and writes at `:87` and `:91`.

### 3.20 Notes

| Call                                    | Built at                                | Notes                                                                                                      |
| --------------------------------------- | --------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `GET /api/notes/{dotted ref}?private=1` | `src/lib/user/notes.ts:34`              | one request per selected segment; same-origin with cookie; key `["user","notes",uid,refs]`, staleTime 30 s |
| `GET /api/notes/all?private=1`          | `src/lib/user/user-history-page.ts:117` | key `["user","all-notes",uid]`, staleTime 0                                                                |
| `POST /api/notes/`                      | `notes.ts:58`                           | form field `json={text, refs[], type:"note", public:false[, _id]}`                                         |
| `DELETE /api/notes/{id}`                | `notes.ts:66`                           | CSRF header                                                                                                |

Fields read: `_id`, `text`, `anchorRef` (an edited note keeps its own `anchorRef`, `notes.ts:53-54`), and on the notes page `ref` and `text` (`src/features/user-history/UserHistoryRoute.tsx:172`). `Note` (`notes.ts:19-26`) also declares `public`, `owner`, `ownerName`. Client only. Moved per the brief. No fixtures.

### 3.21 `GET /api/activity/{ref}/{lang}/{version}?page=&type=`: text history

1. `src/lib/activity/segment-history.ts:242`. The ref is in dotted URL form, each path part encoded.
2. Server function only (`readSegmentHistory`, `:238-254`), forwarding the reader's cookie, 30 s deadline. 401/403 becomes "signed out", 404 becomes null. Key `["activity",ref,lang,version,page,type]`, class `search`, no retry. Callers: `src/routes/activity.$.tsx:24`, `src/features/activity/RevisionHistoryRoute.tsx:20`.
3. `SegmentHistory` (`:50-61`) and `ActivityItem` (`:27-48`) are taken as the API sends them (no adapter). Items carry `rev_type`, `date`, `user{name,profileUrl}`, `ref{en,he,url}`, `title`, `version`, `versionHe`, `language`, `diff_html`, `history_url`, `summary`, `updates_count`, `linkRefs`, `noteRef`, `new`, `old`, and so on.
4. Seam: the response type is the model.
5. Moved (text history). The module comment says this endpoint exists only on this branch's Django (`:3-5`).
6. No fixture in `fixtures/api`. Test: `src/lib/activity/segment-history.test.ts`.

### 3.22 Terms

- There is no live `GET /api/terms` read for display. Hebrew names of link categories are a hard-coded table (`src/lib/connections/terms.ts:8-24`); section-name terms are in `src/lib/toc/labels.ts` (`hebrewTerm`).
- The whole terms dictionary is parsed out of `/data.js` on the server: the line `terms: {...}` (`src/lib/translations/terms.ts:12-38`, 1 h). It is used only by the translations page (`translations-page.ts:243`).
- `GET /api/terms/{name}` is an existence check before the index editor creates a collective-title term (`src/lib/book/index-editor.ts:192-199`).
- Moved. A terms endpoint would remove the `/data.js` scrape (about 9 MB, per the comment at `terms.ts:4`).

### 3.23 Writes to moved domains (for completeness; not read APIs)

| Call                                                                                                              | Built at                                                                    | Body                                                                                  |
| ----------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| `POST /api/texts/{url ref}`                                                                                       | `src/lib/compare/queries.ts:173`                                            | form `json={versionTitle, language, text}`                                            |
| `DELETE /api/texts/{title}?ven=\|vhe=<versionTitle>`                                                              | `src/lib/versions/admin.ts:56`                                              | n/a                                                                                   |
| `POST /api/version/flags/{title}/{lang}/{versionTitle}`                                                           | `src/lib/versions/admin.ts:48`                                              | version metadata                                                                      |
| `POST /api/v2/raw/index/{title}`                                                                                  | `src/lib/book/index-editor.ts:161`                                          | form `json=<index record>`                                                            |
| `DELETE /api/v2/index/{title}`                                                                                    | `src/lib/book/index-editor.ts:184`                                          | n/a                                                                                   |
| `GET /api/async/{taskId}`                                                                                         | `src/lib/book/index-editor.ts:172`                                          | polls a title change                                                                  |
| `POST /api/terms/{name}`                                                                                          | `src/lib/book/index-editor.ts:199`                                          | form `json=<term>`                                                                    |
| `POST /api/category/{path}[?update=1][&reorder=1]`, `DELETE /api/category/{path}`, `POST /api/category?reorder=1` | `src/lib/catalog/category-editor.ts:67,81,84`                               | category JSON                                                                         |
| `POST /api/links/`, `DELETE /api/links/{id}`                                                                      | `src/lib/user/sheets.ts:80,74`                                              | form `json={refs,type}`                                                               |
| `POST /api/ref-topic-links/{dotted ref}`                                                                          | `src/lib/user/topic-links.ts:49`; `src/lib/topics/topic-page-source.ts:428` | `{topic, interface_lang}`; or `{topic, is_new, new_ref, interface_lang, description}` |
| `POST /api/ref-topic-links/bulk`                                                                                  | `topic-page-source.ts:419`                                                  | whole link rows                                                                       |
| `POST /api/topics/generate-prompts/{slug}`                                                                        | `topic-page-source.ts:408`                                                  | `{ref_topic_links}`                                                                   |
| `POST /api/topic/new`                                                                                             | `src/lib/topics/topic-editor.ts:76`                                         | form `json=<topic>`                                                                   |
| `PUT/POST /api/lexicon-entry/...`                                                                                 | `src/lib/lexicon/admin.ts:87,91`                                            | entry content / new headword                                                          |

The answer to `POST /api/ref-topic-links/{ref}` is inserted straight into the cached `/api/related` topics (`topic-links.ts:56-63`), so it must have the same row shape as a related topic.

---

## 4. Endpoints in domains that did not move (brief)

| Endpoint                                                                                      | Built at                                                                                                              | Side                 |
| --------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- | -------------------- |
| `POST /api/search-wrapper/es8`                                                                | `src/lib/search/text-search.ts:79`; `src/lib/search/search-page.ts:104`                                               | Both                 |
| `GET /api/search-path-filter/{title}`                                                         | `text-search.ts:72`                                                                                                   | Client               |
| `GET /api/search-autocorrect?q=`                                                              | `src/lib/search/autocorrect.ts:22`                                                                                    | Both                 |
| `GET /api/entity-search?q=&type=&start=&sort=`                                                | `src/lib/search/entity-search.ts:50,74`                                                                               | Both                 |
| Dicta `POST {DICTA_ORIGIN}/search`, `/books`                                                  | `src/lib/search/dicta.ts:78,89`                                                                                       | Both (external)      |
| `GET /api/calendars?diaspora=[&custom=]`                                                      | `src/lib/library/calendars.ts:62`; `src/server/calendar-shortcuts.ts:29`                                              | Both                 |
| `GET /api/calendars/next-read/{parasha}`                                                      | `topic-page-source.ts:354`                                                                                            | Both                 |
| `GET /api/calendars/topics/{parasha\|holiday}?lang=`                                          | `topics-api.ts:100`                                                                                                   | Both                 |
| `GET /api/portals/{slug}`                                                                     | `topic-page-source.ts:385`                                                                                            | Both                 |
| `GET /api/profile/user_history?...`                                                           | `src/lib/library/recently-viewed.ts:27`; `src/lib/user/user-history-page.ts:53`; `src/lib/user/history.ts:98`         | Both                 |
| `POST /api/profile/sync?no_return=1[&annotate=1]`                                             | `src/lib/user/history.ts:81,87`                                                                                       | Client               |
| `GET /api/profile/{slug}`                                                                     | `user-history-page.ts:95`; `src/lib/user/textual-custom.ts:31`                                                        | Client               |
| `GET /api/user_stats/{id}[?quick=1]`, `GET /api/site_stats`                                   | `src/lib/auth/session.ts:18`; `src/lib/torahtracker/stats.ts:59,68`                                                   | Both                 |
| `GET /api/sheets/user/{uid}/date/0/0`, `POST /api/sheets/`, `POST /api/sheets/{id}/add`       | `src/lib/user/sheets.ts:36,65,58`                                                                                     | Client               |
| `GET /api/notifications?page=&scope=`, `POST /api/notifications/read`                         | `src/lib/notifications/notifications.ts:68,110`                                                                       | Client               |
| `GET/POST/DELETE /api/updates`                                                                | `src/lib/updates/updates.ts:22,80,89`                                                                                 | Both                 |
| `GET /api/remote-config`                                                                      | `src/lib/shell/remote-config.ts:10`                                                                                   | Both                 |
| `POST /api/strapi/graphql-cache`                                                              | `src/lib/cms/cms.ts:20,37`                                                                                            | Both                 |
| `GET /api/library-assistant`, `/api/social/token`, `/api/reader-choice`                       | `src/lib/assistant/access.ts:14`; `src/lib/surfaces/identity.ts:11`; `src/features/shell/reader-choice.ts:22`         | Client               |
| `/api/auth/*`, `/register`, password reset                                                    | `src/features/auth/views.tsx:130,243,319`; `use-provider-triggers.tsx:162,208`; `src/lib/auth/utils.ts:14`            | Client               |
| `POST /api/subscribe/{email}`, `/api/subscribe/steinsaltz/{email}`, `POST /api/send_feedback` | `src/lib/user/newsletter.ts:23`; `topics-api.ts:167`; `TopicPageRoute.tsx:293-294`; `src/lib/feedback/feedback.ts:51` | Client               |
| `/api/img-gen/...` (image URLs only, never fetched)                                           | `src/routes/$page.tsx:60`; `translations.$slug.tsx:38`; `calendars.tsx:28`                                            | n/a                  |
| `GET /{page}?format=json&lang=` (static pages)                                                | `src/lib/static-page/content.ts:108`                                                                                  | Server               |
| Chat service findings; Social `claude-assets`                                                 | `src/lib/connections/findings.ts:111`; `src/lib/connections/assets.ts:38`; `src/features/assets/source.ts:95`         | Client (other hosts) |

Points where these touch moved data:

- User history items are annotated by the server with refs and versions (`annotate=1`); the client stores `versions{en,he}` by version title in history items (`src/lib/user/history.ts`). If version identity changes, history payloads are affected.
- "Add to sheet" sends `{refs, "version-he", "version-en"}` (`src/lib/user/sheets.ts:5,58`): version titles keyed by `he` / `en`.
- Search hits carry `ref`, `heRef`, `version`, `lang` and are opened in the reader by ref and version title (`src/lib/search/text-search.ts`).

---

## 5. Cross-cutting

### 5.1 API base URL, host and running against a local Django

Configuration is read at run time in `src/lib/config.ts` (header comment `:1-41`):

| Variable                          | Meaning                                                                                  | Default                                    |
| --------------------------------- | ---------------------------------------------------------------------------------------- | ------------------------------------------ |
| `SEFARIA_API_ORIGIN`              | the API as the Node server reaches it                                                    | falls back to `PUBLIC_API_ORIGIN` (`:217`) |
| `SEFARIA_API_HOST`                | `Host` header for those internal requests; only valid with `SEFARIA_API_ORIGIN` (`:259`) | unset                                      |
| `PUBLIC_API_ORIGIN`               | the API as the browser reaches it; `""` means the page's own origin                      | `https://www.sefaria.org` (`:145,173`)     |
| `PUBLIC_SITE_ORIGIN`              | where links to Django-rendered pages go                                                  | `https://www.sefaria.org`                  |
| `SEFARIA_API_TIMEOUT_MS`          | server read deadline                                                                     | 8000 (`src/server/internal-fetch.ts:18`)   |
| `SEFARIA_PASS_THROUGH=1`          | pass paths this client does not render to Django                                         | off (`src/server/pass-through.ts:17`)      |
| `SEFARIA_PASS_THROUGH_TIMEOUT_MS` | deadline for passed-through pages                                                        | 30000 (`pass-through.ts:42`)               |
| `PORT`                            | dev server port                                                                          | 3100 (`vite.config.ts:8`)                  |

- The server writes the public values into the page as `window.__SEFARIA_CONFIG__` (`config.ts:236`).
- `serverConfigProblems` (`config.ts:243`) rejects a server with no absolute API origin.
- There is **no Vite dev proxy** (`vite.config.ts` has only `server.port`). In development the browser calls the API origin directly, cross-origin.
- Requests that use `sameOrigin(...)` with cookies (notes, private related, history, sheets, writes) go to the page's own origin, so they need pass-through or a same-origin deployment (`sameOrigin`, `src/lib/auth/http.ts:19`, resolves the path against `window.location`).
- `src/server/pass-through.ts:53-78` forwards unrendered pages and every non-GET request to `API_ORIGIN`, keeping headers and cookies.

Running locally against Django on `localhost:8000` (from `README.md:21-37`; the exact command line is assembled from that text, not quoted from it, and was not run):

```bash
cd reader-next
npm ci                      # Node 22.12 or later
PUBLIC_API_ORIGIN=http://localhost:8000 SEFARIA_API_ORIGIN=http://localhost:8000 SEFARIA_PASS_THROUGH=1 npm run dev
# http://localhost:3100
```

The README says: "Point both at a local Django to work against your own data" and "`SEFARIA_PASS_THROUGH=1`: pass paths this client does not render on to Django". Cross-origin browser calls from `:3100` to `:8000` need Django to allow them (_inferred; not checked in Django settings_).

To run against recordings instead (`README.md:41-46`): `node scripts/cassette/bundle.mjs fetch`, then `E2E_API_MODE=replay node scripts/api-cassette.mjs &`, then `PUBLIC_API_ORIGIN=http://localhost:3998 npm run dev`. A new API can be developed against the same cassette proxy in `auto` mode.

### 5.2 Places that bypass the central client

"Central client" here means the toolkit client from `getSefariaClient()`. Only **nine** call sites use it:

| Operation                    | Site                                                                 |
| ---------------------------- | -------------------------------------------------------------------- |
| `text.getV3Texts`            | `src/lib/text/queries.ts:58`; `src/lib/versions/translations.ts:126` |
| `text.getTextVersions`       | `src/lib/versions/book-versions.ts:17`                               |
| `index.getIndex`             | `src/lib/catalog/toc.ts:80`                                          |
| `index.getV2Index`           | `src/lib/text/commentary.ts:66`                                      |
| `index.getIndexV2`           | `src/lib/catalog/index-details.ts:53`                                |
| `related.getLinks`           | `src/lib/connections/queries.ts:19`                                  |
| `related.getRelated`         | `src/lib/connections/related.ts:107`                                 |
| `related.getRelatedWebsites` | `src/lib/connections/webpages.ts:35`                                 |
| `lexicon.getWords`           | `src/lib/lexicon/lookup.ts:129`                                      |

Everything else is a raw `fetch` to `${SEFARIA_API_ORIGIN}/api/...`, usually through `apiJson` for the error model. Raw fetches in moved domains:

- `src/lib/text/queries.ts:100` (`/api/ref`), `:161` (`/api/texts`);
- `src/lib/compare/queries.ts:71,76,115,168` (`/api/name`, `/api/texts`, `/api/shape`);
- `src/server/route-manifest.ts:56` (`/api/name`; does not use `apiJson`);
- `src/server/redirects.ts:54` (`/api/texts/random`);
- `src/lib/search/autocomplete.ts:60` (`/api/name`);
- `src/lib/connections/entity.ts:34` (`/api/v2/topics`);
- `src/lib/connections/related.ts:127` (`/api/related?private=1`, same-origin, no `apiJson`);
- `src/lib/lexicon/completion.ts:21`, `src/lib/lexicon/admin.ts:63`;
- `src/lib/topics/topic-page-source.ts:219,248,327,400`, `topics-api.ts:27,60,100`, `toc-source.ts:60,64,77,82,91`, `topic-toc.ts:50`;
- `src/lib/translations/translations-page.ts:187`, `src/lib/translations/terms.ts:27` (`/data.js`);
- `src/lib/activity/segment-history.ts:245`;
- `src/lib/user/notes.ts:34,66`, `src/lib/user/user-history-page.ts:117`.

Writes go through `postJson` / `postForm` / `deleteRequest` in `src/lib/auth/http.ts` (same-origin, CSRF).

Where the toolkit client is used, the app often passes query parameters the contract does not declare, cast with `as never` (`queries.ts:19` `with_sheet_links`; `related.ts:107` `with_links`, `sheets`), and casts every result with `as unknown as <own type>`. So the generated types are not what the app compiles against; the hand-written types listed above are.

### 5.3 Generated client and contract usage

- `@hey-api/client-fetch` (`package.json:42`) is imported only inside the vendored toolkit: `vendor/sefaria-toolkit/client/client.ts:6` and `vendor/sefaria-toolkit/client/generated/sdk.gen.ts:9`. No file under `src/` imports it.
- The toolkit is a vendored copy (`vendor/sefaria-toolkit/UPSTREAM_COMMIT` = `6d7f259fbb18346fce13acdca1f4b538c9d5a044`) with local patches listed in `vendor/sefaria-toolkit/LOCAL_PATCHES.md`. Its `generated/*.gen.ts` files were produced by `@hey-api/openapi-ts 0.99.0` from Sefaria's OpenAPI document: `sdk.gen.ts` has 60 operations, `zod.gen.ts` the response schemas, `types.gen.ts` the types.
- The app imports from `vendor/sefaria-toolkit/client/runtime.ts`, a local entry without the zod schemas. Validators load lazily and only when the client is created with `validate: true`, which is development and tests (`src/lib/api/client.ts:32`). `zod` is a direct dependency (`package.json:60`).
- The toolkit's own response cache is disabled (`cache: false`).
- `vendor/sefaria-toolkit/text-transform/*` (the HTML sanitizer and normalizer) is the other half of the toolkit in use (`src/lib/text/prepare.ts:25-30`).
- `reader-next/contract/` holds `surface-host.v1.ts` and `surface-manifest.v1.*`: the contract with the social surface, not an API contract.
- There is no OpenAPI document or generation step in `reader-next` itself (no `openapi` script in `package.json`, _by grep_). New endpoints would need either a regenerated toolkit or hand-written adapters like the existing raw-fetch ones.

### 5.4 Reliance on Mongo-shaped quirks of the current API

**A. Ref strings parsed on the client to get book, section and segment.**

- Pure syntax parser: `parseHumanRef`, `parseUrlRef`, `parseSectionString` (`src/lib/ref/url.ts:19-68`). Title = everything before the trailing run of `\d+[a-d]?` parts.
- Section of a segment = drop the last address level: `sectionOf` (`src/lib/text/model.ts:229`), `containingSectionRef` / `loadRefFor` (`src/lib/text/segments-in-ref.ts:17-33`), `sectionOf` (`src/lib/text/link-map.ts:83-88`), `zoomOutRef` (`src/lib/toc/refs.ts:34-38`).
- Segment refs are built by string concatenation `"<book> <a>:<b>"` (`joinAddress`, `model.ts:148`); the API sends no per-segment ref.
- Range enumeration and containment by address arithmetic: `enumerateSections` and `isHighlighted` (`src/lib/text/plan.ts:44-60,93-105`), `addressToNumber` / `nextAddress` for Talmud and Folio (`src/lib/ref/address.ts:13-39`), `refContains` (`src/lib/toc/refs.ts:15-31`), `expandRange` regex (`src/lib/connections/related.ts:39-46`), `splitSpanningRefNaive` (`toc/refs.ts:41`).
- Book of a ref by longest title prefix: `bookOfRef` (`src/lib/topics/topic-page-source.ts:127-133`).
- Commentary to base text by title and dropping a level when `base_text_mapping` starts with `many_to_one`: `commentaryToBase` (`src/lib/text/commentary.ts:44-58`), `dependentToBase` (`link-map.ts:52-59`).
- Hebrew segment refs built from the section's `heRef` plus Hebrew numerals: `hebrewRefOf` (`src/lib/reader/page-title.ts:81-90`), `localizedRef` (`src/lib/connections/topics.ts:48-52`).
- Dictionary entry ref built as `"<title>, <word>"` (`src/lib/lexicon/completion.ts:27`; `src/ui/LexiconEntry/LexiconEntry.tsx:151`); current dictionary letter by `substring(0, lastIndexOf(",") + 3)` (`src/lib/toc/model.ts:224`).
- TOC link refs built from counts and labels: `` `${refPath}:${label.en}`.replace(":", " ") + refPathTerminal(count) `` (`toc/model.ts:153`).
- Selection range built by common-prefix string comparison: `selectionRange` (`src/lib/user/topic-links.ts:36-45`).
- Route ownership parses the first URL segment as a title (`src/server/route-manifest.ts:71-76`).

**B. Jagged arrays.**

- v3 `versions[].text` and `alts` are nested arrays whose depth depends on the book and on the request; `flatten`, `leavesOf`, `sectionsFixed`, `segmentStarts` (`src/lib/text/model.ts:165-226`) rebuild addresses from `sections`, `toSections`, `textDepth`, `addressTypes`, `index_offsets_by_depth`. The Talmud start default `"2a"` is hard-coded (`:175`).
- v1 `he` / `text` jagged arrays in Compare (`src/lib/compare/queries.ts:148-150`) and in the empty-section probe (`src/lib/text/queries.ts:153,170`).
- Translation preview joins a nested `text` (`src/lib/versions/translations.ts:66-70`).
- TOC from `content_counts` (nested counts), `lengths`, `index_offsets_by_depth`, `skipped_addresses`, `addresses`, `offset` (`src/lib/toc/model.ts:84-106,120-219`).
- `/api/shape` `chapters` nested counts (`compare/queries.ts:80-87`).

**C. Version identity is `versionTitle` + language.**

- API selector `"<languageFamilyName>|<versionTitle>"` (`src/lib/versions/preferences.ts:65`); URL `ven` / `vhe` in the same form (`src/features/reader/reader-route.ts:60-86`).
- Sidebar key `"<versionTitle>|<language>"` (`translations.ts:56-63`).
- Same-version test by `versionTitle` and `language` (`src/lib/versions/about.ts:49`).
- Language bucket from a `[xx]` suffix on the title, else `language`, deliberately not `actualLanguage` (`translations.ts:36`; duplicated at `compare/queries.ts:139`).
- Roles from `isPrimary` / `isSource` and from `direction` (`model.ts:233-237`; `preferences.ts:127-143`, a port of Django's `_get_normalized_versions`).
- Preferences cookie stores a title under key `"en"` whatever the language (`preferences.ts:12-13,58-60,94`).
- v1 parameters `ven=` / `vhe=` with underscores for spaces (`compare/queries.ts:75`); `DELETE /api/texts/{title}?ven|vhe=` (`src/lib/versions/admin.ts:56`); version flags URL keyed by title, `en|he`, version title (`admin.ts:48`).
- History URL keyed by `{lang}/{version title}` (`src/lib/activity/segment-history.ts:242`); download URL `"/download/version/<title> - <language> - <versionTitle>.<format>"` (`src/ui/DownloadVersions/DownloadVersions.tsx:58`).

**D. Link row naming and shape.**

- `anchorRef` / `anchorRefExpanded` / `sourceRef` / `sourceHeRef` naming is relied on throughout (3.13).
- The whole design of counts and selection depends on `anchorRefExpanded` (`src/lib/connections/queries.ts:44`; `links.ts:47,111`; `related.ts:53`; `webpages.ts:58`; `link-map.ts:69`).
- Server-computed sort helpers `anchorVerse` and `commentaryNum` (`links.ts:99-105`).
- `category` strings such as "Commentary", "Quoting Commentary", "Essay", "Targum" drive filters and ordering (`links.ts:80-93`; `summary.ts:171-181,218-240`).
- Dedupe key `anchorRef|sourceRef|type` exists because one link appears once per anchor segment of a spanning ref (`links.ts:37-42`).
- Essays match on `anchorVersion.title` equal to "ALL", "NONE" or a version title (`summary.ts:199-210`).
- The filter recognizes a commentator by looking the name up in the TOC or by a link's `collectiveTitle` (`links.ts:63-70,85-86`).
- `/api/related` lists and `/api/related/.../websites` rows use the same `anchorRef` / `anchorRefExpanded` pair.

**E. HTML with inline markup parsed from strings.** The request asks for `return_format=wrap_all_entities` (`src/lib/text/queries.ts:42`). Then, per segment at render time, `prepareSegmentHtml` (`src/lib/text/prepare.ts:110`):

- repairs mis-nested tags with an HTML5 parser (`src/lib/html/repair.ts:15-29`);
- sanitizes and pulls footnotes out (`normalizeText`, vendored `text-transform/normalize.ts`);
- rewrites footnote markers, ref links, named-entity links (`data-slug`, `prepare.ts:130`), page overlays (`:147-148`), commentary itags by `data-commentator` (`:151-155`);
- detects a segment that is exactly one `<img>` by regex (`isFullSegmentImage`, `:82`);
- strips Talmud punctuation by regex (`:41-42`) and applies vocalization on the HTML (`:114`).

Bulk text and lexicon definitions are also HTML strings (`topic-page-source.ts:331`; `src/lib/lexicon/lookup.ts:97-120`). History diffs arrive as `diff_html` (`segment-history.ts:37`).

**F. Error semantics by message text and status.**

- "Empty section" is a 404 whose message matches `/We have no text/` (`src/lib/text/queries.ts:317`).
- Unknown address is a 200 with `error` on v1 texts (`:164-169`).
- Any other 4xx except 408 and 429 becomes "not found" (`src/features/reader/reader-route.ts:101-103`).

**G. Structure knowledge hard-coded on the client.**

- Parasha headers only when `categories[1] === "Torah" && !isDependant` or `categories[2] === "Onkelos"` (`src/lib/reader/parashah.ts:19-21`).
- Torah books by title list (`src/lib/toc/model.ts:280-281`).
- Bavli attribution by `categories[0..1]` (`src/lib/book/book-page.ts:41-46`; `src/lib/reader/header.ts:34-40`).
- Category path rules for book pages (`book-page.ts:21-38`).
- `alts` in the text response carries markers for one structure only (_inferred: the client reads one `alts` array and has no structure parameter_).

**H. Several calls stitched for one screen.**

- Opening a text: v3 texts (one to four sections, more for a cold book or a version rewrite) plus `/api/v2/raw/index` only for `corpora[0]` (`reader-route.ts:127,136`).
- Sidebar list: `/api/links` for the section plus one v3 request per distinct linked section, paged (`ConnectionsPane.tsx:230-244`).
- Resources counts: `/api/related` + `/api/texts/versions/{segment}` + `/api/related?private=1` + cached web pages (`ConnectionsPane.tsx:276-288`).
- Book page: `/api/v2/index` + `/api/texts/versions` + library TOC.
- Compare setup: `/api/name` + `/api/texts` + `/api/shape` (`compare/queries.ts:90-128`).
- Topic page: topic + topic TOC + topic list + library TOC + name API fallback + bulktext chunks.

### 5.5 Recorded fixtures

- `fixtures/api/requests.json` maps 71 request URLs to files; `test/msw/fixtures.ts` serves them to unit tests by normalized URL (`normaliseRequestKey`). Only files in `scripts/fixtures/keep.txt` (87 lines) are kept.
- `scripts/record-fixtures.mjs` records, per book type: `v3-texts.json`, `v3-texts-default.json`, `index.json` (raw index), `index-contracted.json`, `shape.json`, `related.json`, `links.json`, `versions.json`, `name.json` (`:186-209`), plus `/api/index` and `/api/calendars` (`:233-234`). It is a ready harness to record a new API's answers for the same 38 book-type sections and compare models.
- The e2e suite uses a separate cassette (`scripts/api-cassette.mjs`, `e2e/.cassette/`, pinned by `e2e/cassette.lock`), keyed by request URL. New URLs mean new recordings.
- The comparison point with the least noise is the normalized model: for each fixture, `normaliseTexts(old)` should equal the model built from the new answer. `src/lib/text/book-types.test.ts` and `model.test.ts` already assert on the model, not the raw response.
