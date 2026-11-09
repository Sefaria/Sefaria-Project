# Future reader: consolidated architecture and change list

Consolidates every open PR into `reader-next` (as of 2026-10-28) with the spec already on the branch
(`docs/reader-future/`, commit `837d585`). Status words follow the spec: **decided** (a `Decision:` by the owner),
**proposed**, **idea**. Anything not marked decided is still open for discussion.

## Sources

| PR | Date | Topic | Merge state |
|---|---|---|---|
| [#3818](https://github.com/Sefaria/Sefaria-Project/pull/3818) | 10-15 | Performance (LCP/repaints), multi-panel parity, advanced panel management | clean |
| [#3821](https://github.com/Sefaria/Sefaria-Project/pull/3821) | 10-16 | Notice manager (pop-ups/banners); adapter boundary vs. the new backend text model | clean |
| [#3822](https://github.com/Sefaria/Sefaria-Project/pull/3822) | 10-18 | Sidebar control and word lookup; `/api/related` cost; settings → display model | conflicts |
| [#3826](https://github.com/Sefaria/Sefaria-Project/pull/3826) | 10-19 | Interface/content language, version stickiness; reading position and bookmarks | conflicts |
| [#3870](https://github.com/Sefaria/Sefaria-Project/pull/3870) | 10-21 | Sefaria frontend toolkit vs. the reader; embeds | clean |
| [#3907](https://github.com/Sefaria/Sefaria-Project/pull/3907) | 10-28 | **Dark mode (decided)**, **analytics parity (decided)**, **integrations (decided)**, effective preferences | conflicts |
| [#3892](https://github.com/Sefaria/Sefaria-Project/pull/3892) | 10-25 | Learning-workspace POC (code, "do not merge"): drag/resize/stack panels, bookmarks, right-click, definition card, focus mode | n/a |

None of the spec PRs is merged. Each branched from `reader-next` and fills the same "Not discussed yet" sections, so merged in
date order, #3822, #3826 and #3907 conflict (mostly `CROSS_CUTTING.md`, connections, text-display, i18n-a11y, versions).
The conflicts are additive: keep both sides.

---

## 1. Three architectures

"Current architecture" in the spec means **legacy sefaria.org** (`master`). In practice there are three states:

| | Legacy (`master`) | Built (`reader-next/`) | Target (spec) |
|---|---|---|---|
| Rendering | Django builds props → POST to Node `renderToString` → inject; 5 s timeout falls back to client-only. Text not in SSR HTML ("Loading…") | TanStack Start on node pods answers page requests first; text in SSR HTML; Django/Varnish behind a pass-through | Same, plus **budgets** (TTFB, JS, CSS, hydration) and **real-user LCP/INP/CLS monitoring**; target LCP ≤ 2.5 s mobile *(proposed)* |
| State | `ReaderApp` flat `panels` array; sidebar is its own panel; `window.Sefaria` singleton | URL is the state (legacy grammar, byte-exact); `Workspace = {panels, layout tree}`; sidebar is an *aside* of its panel; pure ops; navigation via React context | **TanStack Router is the state layer, URL the source of truth** *(decided)*; reachable from outside React through an **integration command layer** |
| Data | `/api/related` (12 MB for Genesis 1) per section + neighbours; in-memory caches; 9.4 MB `data.js` | TanStack Query + IndexedDB per query; section-granular text cache; `/api/links` per section; still full `/api/related` for Resources | **Adapter boundary** (only `src/lib/*` touches the API) *(idea)*; each UI state loads only what it shows, from **stored per-segment counts** *(idea, backend)* |
| Preferences | Django middleware: profile → cookie → country → browser; profile read/written | Cookies only; no profile read or write; content default always bilingual | **One `resolvePreferences()` → `ReaderPreferences`** (value + source), one `savePreference()` (profile + cookie) *(proposed)* |
| Reading settings | Hard-coded menu, `setOption` special cases, settings via context and cloned props | Typed `ReaderSettings`, one store, menu written by hand, components read raw settings | **`defineSetting` registry → `resolveSettings` → `resolveDisplayModel`** (blocks with slots); `src/ui/**` never reads settings *(proposed)* |
| Theme | light/sepia/dark CSS classes, no control | `light-dark()` tokens, `data-theme` hook unused, ~100 hard-coded hex lines | **Dark mode supported, desktop + mobile; every colour a token** *(decided)* |
| Analytics | `base.html` loads GTM, GA4, data tag (before bundle), Simple Analytics, Sentry, VWO, Hotjar, Unbounce | One module; TS port of data tag attached after hydration; 33/59 events done | **Full parity**: same tags, same `data-anl-*` data tag, every event and page view; launch gate per page type *(decided)* |
| Integrations | `sefaria:bootstrap-url`, `sefaria:settings-updated`, `refresh-editor` BroadcastChannel | None handled | **Parity with every event** + one documented, versioned interface (commands in, state-changed out) *(decided; shape proposed)* |
| Notices | Each pop-up/banner owns its state | Same (cookie notice, translations strip, sign-up modal) | **One notice manager** (descriptor, slots, caps, one dismissal store) *(idea)* |
| User state | `UserHistory` in Mongo incl. `last_place`, cross-device | Four stores from four places; Continue Reading is device-only | **One user-state store**, one "now reading" signal per panel; `ReadingPosition` + rebuilt bookmarks later *(idea)* |
| Embeds | `linker.v3` script | None | Embeds built on the **Sefaria frontend toolkit** (Lit); the reader keeps React SSR and shares tokens + `text-transform` *(idea)* |

### Target architecture, in layers

```
 Other apps (Library Assistant, settings page, sheet editor, embeds)
        │  sefaria:* events · window.sefariaReader (opt.) · postMessage (opt.)
        ▼
 src/lib/integration ── typed commands ──► router.navigate ──► URL (source of truth)
        ▲                                        │
        └── sefaria:state-changed ◄── onResolved ┘
 ─────────────────────────────────────────────────────────────────────────────
 Workspace (layout tree; panel owns its asides; future: splits, drag, floating, inline commentary)
 Per panel: one "now reading" signal ─► URL · history · last place · analytics · (later) position tracker
 ─────────────────────────────────────────────────────────────────────────────
 resolvePreferences(req, stored) ─► ReaderPreferences {value, source}     savePreference() ─► profile + cookie
 defineSetting registry ─► resolveSettings ─► resolveDisplayModel ─► blocks ─► kind→component registry
 Notice manager (slots, caps, dismissals)   ·   Theme tokens (light/dark)   ·   Analytics (data tag + parity)
 ─────────────────────────────────────────────────────────────────────────────
 src/lib adapters (text · versions · connections · catalog · user) ── only layer that sees API shapes
 TanStack Query + IndexedDB (section texts, counts long-lived; multi-MB link rows memory-only)
 ─────────────────────────────────────────────────────────────────────────────
 Node SSR (TanStack Start) ─► Varnish ─► Django APIs (+ new: owner settings GET, per-segment counts, include=)
 RUM: LCP / INP / CLS on load, scroll and click
```

---

## 2. Change list

Columns: **Status** (decided / proposed / idea) · **Where** (RN = `reader-next/` client, BE = Django/Mongo, INF = infra/config,
PD = product decision needed first) · **Size** (S/M/L, complexity not time).

### A. Decided: must be built

**A1. Dark mode** (#3907)

| # | Change | Where | Size |
|---|---|---|---|
| 1 | Replace ~100 literal hex lines in 41 `*.module.css` files with tokens that have light and dark values | RN | M |
| 2 | Theme control in the display menu; `ReaderSettings.color` drives `data-theme` | RN | S |
| 3 | Theme in the server render (cookie) so there is no flash; `theme-color` meta (PLT-010) | RN | S |
| 4 | Storybook stories and a11y/contrast checks in both themes | RN | S |
| 5 | Decide default (system vs explicit), sepia, scope (reader only vs whole site), storage (cookie vs profile), handling of content with its own colours (sheets, images, embeds) | PD | — |
| 6 | Share theme tokens with the native apps | PD/INF | — |

**A2. Analytics parity** (#3907, ANL-PAR-1…7)

| # | Change | Where | Size |
|---|---|---|---|
| 1 | Load VWO, Hotjar and Unbounce like `base.html` (see conflict C1 below) | RN | S |
| 2 | Attach the data tag to server-rendered HTML **before hydration** (or load `analyticsEventTracker.js` itself; open which) | RN | S |
| 3 | Panel `data-anl-batch` (panel_type, panel_number, content_lang, panel_name) on every panel | RN | S |
| 4 | Missing events: Open Connections from Header, `onclick_ToolTipped`/`TrackG4`, Set Translation Language Preference, Set Version Preference, Tools/Prompt Login, Edit Text / Add Translation Click, SidebarSearch Query, Sidebar Search Result Click, search-page result clicks | RN | M |
| 5 | Partial events: auth funnel → `auth_*` names (master moved), Note Save Public, Text Filter in Recent, Add to Sheet "Outside Source" | RN | S |
| 6 | Verify client-side page views: **export the GTM/GA4 container** (not in repo); stop duplicate `config` calls | INF/RN | S |
| 7 | Launch gate: record dataLayer on sefaria.org and diff against `window.__SEFARIA_ANALYTICS__` per page type | RN | M |
| 8 | Decide vestigial events (UA dimensions, Display Option Click, UA JS errors) and `Sefaria.track` timing | PD | — |

**A3. Integration interface** (#3907)

| # | Change | Where | Size |
|---|---|---|---|
| 1 | Make the router and URL defaults reachable outside React (today `go()` and defaults live in `navigation.tsx` context) | RN | M |
| 2 | `src/lib/integration`: typed commands (`openUrl`, `openRef`, `openSidebar`/`closeSidebar`, `setLanguage`, `openTopic`, `search`), validated like the route, resolving on `onResolved`; queue before hydration | RN | M |
| 3 | Legacy adapter: `sefaria:bootstrap-url` (host check + unsaved-changes guard), `sefaria:settings-updated` | RN | S |
| 4 | Outbound `sefaria:state-changed` + `getState()` | RN | S |
| 5 | Mount `<lc-chatbot>` with its attributes (AI-011) | RN | S |
| 6 | Contract test replaying the chatbot's real payloads against sefaria.org's resulting URLs | RN | S |
| 7 | `refresh-editor` BroadcastChannel when add-to-sheet / sheet editor land | RN | S |
| 8 | Decide: `replaceHistory` behaviour vs intent; which panel a ref opens in; `postMessage`/allowlist; who owns the chatbot contract; receiver for `settings-updated` while `/settings` stays Django | PD | — |

**A4. Earlier decisions (2026-10-06)**: legacy URLs byte-exact, citation opens next to its panel, node replaces legacy SSR, SSO
page ported, one analytics module, Adobe Garamond, Dicta merge. All are in `reader-next` already; keep them as regression gates.

### B. Proposed: next to agree, then build

**B1. Performance** (#3818)

| # | Change | Where | Size |
|---|---|---|---|
| 1 | Choose a RUM tool and collect LCP, INP, CLS on load **and** on scroll/click (Sentry rates are 0 in both clients) | PD → RN | S |
| 2 | Commit to targets and a device/network profile (LCP ≤ 2.5 s mobile on the table) | PD | — |
| 3 | CI budgets for JS, CSS and hydration time | RN | S |
| 4 | Run `smoothness.spec.ts` on a phone profile against a production build | RN | S |
| 5 | Route loader: fetch passage + index in parallel; decide on a cross-request server cache or streaming; TTFB budget | RN | M |
| 6 | Font policy: Adobe Fonts stylesheet is blocking with `font-display: auto`; 7 preloads (2 TTF); deep links hide text ≤ 600 ms; size-matched fallbacks | PD → RN | M |
| 7 | Rule for third-party scripts (incl. GTM-injected, page-hiding A/B) | PD | — |
| 8 | Rule that banners/modals cannot move text (reserved space, overlay, or SSR) | PD → RN | S |
| 9 | Less main-thread work per scroll: panel state per verse change and a URL replace per scroll pause; decide on section unloading | RN | M |

**B2. Panels** (#3818)

| # | Change | Where | Size |
|---|---|---|---|
| 1 | Sidebar is a subcomponent of its panel; opening from it closes it and inserts a main panel beside: **already true** | — | — |
| 2 | Decide "beside" = reading order (today: right in English, left in Hebrew) or always left | PD | — |
| 3 | Keep the model extensible: give panels a **stable identity** (POC found panels keyed by position reuse React state) | RN | S |

**B3. Click and selection** (#3822)

| # | Change | Where | Size |
|---|---|---|---|
| 1 | Selection triggers nothing: remove mouse-up → dictionary lookup | RN | S |

**B4. Settings → display model** (#3822)

| # | Change | Where | Size |
|---|---|---|---|
| 1 | `defineSetting({key, scope, codec, default, appliesTo, resolve, layer, requires, control})`; derive `ReaderSettings` type | RN | M |
| 2 | `resolveSettings(stored, url, text)` replaces hand-written overlays in `TextPanel` | RN | S |
| 3 | `resolveDisplayModel(passages, settings, data)` → blocks with `before`/`after`/`inline` slots; kind→component registry; parashah/aliyah headers move into slots | RN | L |
| 4 | Data loading driven by each setting's `requires()` per section | RN | M |
| 5 | Generated menu; import ban on settings in `src/ui/**` (ESLint or a vitest architecture test); one contract test over every entry; one story per setting | RN | M |
| 6 | Decide scope per setting, legacy cookie names, ESLint vs vitest | PD | — |

**B5. Effective preferences** (#3826, #3907)

| # | Change | Where | Size |
|---|---|---|---|
| 1 | `resolvePreferences(req, stored)` in root `beforeLoad`, dehydrated to router context; covers interface, content, translation language, versions by corpus, textual custom, diaspora, display | RN | M |
| 2 | `resolvePanelVersions(prefs, text, url)` with a `fallback` reason (today's `resolveTranslation` + source side) | RN | S |
| 3 | `savePreference(key, value)`: profile POST when signed in + cookie always | RN | S |
| 4 | **JSON GET of the owner's `settings` and `version_preferences_by_corpus`** (`/api/profile/<slug>` omits them) | BE | S |
| 5 | Settings page showing each value's source with change/reset | RN | M |
| 6 | Decide: keep legacy precedence or fix its quirks; profile keys for content language, display/theme, source version, diaspora; sign-in merge; parent-domain cookies | PD | — |

### C. Ideas: leave room now, build later

| # | Change | Where | Size |
|---|---|---|---|
| C-1 | Sidebar has its own open/close control, docks when closed, may start open; segment click stops opening it (#3822) | PD → RN | M |
| C-2 | Word lookup in a pop-up/tooltip at the word with "open in sidebar"; click vs double-click; tap vs tap-and-hold on phones (POC has a definition card) | PD → RN | M |
| C-3 | Stored per-section counts (links by category/book, sheets, topics, manuscripts, media, guides), updated where Varnish is cleared; served with the text or a counts endpoint (#3822) | BE | L |
| C-4 | `/api/related` `include=` param; leaner link rows (books map, drop `ref`); category filter in the Mongo query; sheets as counts | BE | M |
| C-5 | Client loads only what each state shows (nothing with dots off + sidebar closed); stop persisting multi-MB link arrays to IndexedDB | RN | M |
| C-6 | Notice manager: declarative descriptor (slot, priority, audience, cap, autoClose, ssr, category), one dismissal store (cookie / profile), replaces One Tap's selector list; move cookie notice, translations strip, sign-up modal onto it before PRM-010…014 (#3821) | RN (+BE for profile dismissals) | M |
| C-7 | Adapter boundary as a rule; map `RelatedLink` to a reader-owned type; bump cache buster on shape change (#3821) | RN | S |
| C-8 | One "now reading" signal per panel feeding URL, last place, history, back/forward (#3826) | RN | S |
| C-9 | One user-state store in `src/lib/user`; `ReadingPosition {work, ref, anchorId?, structure?, versions?, updatedAt}`; bookmarks share the anchor; LWW sync; obeys "reading history off"; Continue Reading cross-device (#3826; POC has a local bookmark model) | RN + BE | M |
| C-10 | Advanced panels: drag reorder, vertical stacks, resizable dividers, `layout=` URL param (POC implemented all of these), floating panels, saved/shared workspaces (needs BE model + API), inline commentary (new panel content model) (#3818, #3892) | RN (+BE) | L |
| C-11 | Toolkit: fix `VENDOR.md` provenance (now `Sefaria/…`, MIT); upstream the poetry-span and web-pages-null fixes; vendor vs npm; map reader tokens onto the toolkit's 18; daily OpenAPI drift check; request-count tests (#3870) | RN | S |
| C-12 | Embeds and the next linker built on the toolkit; share tokens and `text-transform` with the reader (#3870) | PD | — |
| C-13 | Language: server-side interface resolution (profile → cookie → browser → country, domain pinning); route `/interface` to Django or reimplement with profile save + domain switch; one `interfaceLang` cookie scope; Hebrew content default for a Hebrew interface; menus follow interface (#3826) | PD → RN | M |
| C-14 | Versions: correct or fall back on unknown/title-only `ven`/`vhe` (RTE-028); write the translation-language cookie (VER-001); "read in your language" suggestion (VER-004) (#3826) | RN | S |
| C-15 | Backend text model (Glasner paper): fits as-is for default structures; several structures per work would touch planner, cache keys and URL; needs a decision before it is built (#3821) | PD | — |

### D. Bugs found while mapping (fix regardless)

`reader-next`:
1. `vhe`-only URL swaps back to the default translation (`TextPanel.tsx:84`).
2. Unknown explicit `ven` shows no translation instead of the default (`reader-route.ts:61-66`); API `warnings` unread.
3. Itags never render: `TextColumn` does not pass `itagCommentator` (TXD-027 marked done).
4. `/interface` bypasses Django: no profile save, no domain switch, host-only cookie (RTE-034).
5. Content default ignores a Hebrew interface (SHL-007).
6. Translation-language cookie read but never written (VER-001).
7. Calendars hard-code diaspora and send no textual custom.
8. Data tag attaches after hydration: early clicks lost.
9. Auth analytics uses the old `sign_up_*` names.
10. Multi-click selection guard not ported (TXD-057).
11. Panels keyed by position reuse component state (from the POC).
12. Atlas marks the code does not back: RTE-028, RTE-034, SHL-007, VER-014 (marked done); VER-012 note stale; SHL-014 missing from status.

Backend (`master`):
1. `get_media_for_ref` builds every result from the last media record (`sefaria/model/media.py:68-69`).
2. `/api/related` topics are sorted by interface language, but Varnish keeps one copy for everyone.
3. Publishing a sheet does not invalidate `/api/related`: sheet data up to a day stale.
4. `override_version_with_preference` is a no-op (`reader/views.py:1120-1131`).
5. Web `POST /api/profile` does not bump `attr_time_stamps.settings`, so a later app sync can overwrite it.
6. Version URL correction strips RTL translations and LTR sources on reload.

### E. Conflicts between decisions to resolve

- **C1. Analytics parity vs. performance.** ANL-PAR-1 (decided) requires VWO, which hides `<body>` for up to 2 s, plus Hotjar and
  Unbounce. The performance focus (proposed) names page-hiding A/B snippets as a cause of slow LCP. One needs an explicit exception.
- **C2. Adobe Garamond (decided) vs. font policy (proposed).** The Typekit stylesheet is render-blocking with `font-display: auto`;
  keeping the face may need self-hosting or a different load strategy.
- **C3. Data tag "the same way" vs. SSR.** Loading the legacy file vs. a port with shared tests is still open.

### F. Product decisions that unblock the most work

1. RUM tool + LCP/INP/CLS targets (B1).
2. VWO/Hotjar/Unbounce on reader pages (E-C1).
3. Dark mode default, scope and storage (A1-5).
4. Integration specifics: `replaceHistory`, target panel, cross-origin, contract owner (A3-8).
5. Preference precedence for launch and which new profile keys to add (B5-6).
6. Sidebar model: own control / docked / starts open, and lookup gesture (C-1, C-2): these change click handling, URL state and data loading.
7. Which POC behaviours (#3892) graduate into the spec: stacks + `layout=`, drag, bookmarks-with-layout, right-click menu, focus mode.

### G. Housekeeping

1. Merge the spec PRs in date order, resolving the additive conflicts (#3822, #3826, #3907).
2. Keep #3892 as a reference POC; record its findings (stable panel ids, phone panel switcher, narrow-header overflow menu) in
   reader-shell.
3. Update the atlas marks in D-12 and refresh BASELINE blocks with `tools/seed.py`.
