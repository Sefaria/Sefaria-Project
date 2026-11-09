# Reader-next architecture and code review — Claude handoff

**Reviewed:** October 29, 2026. **Branch:** `reader-next` (the branch called “next-reader” in the request). **Commit:** `d6387d3ae09d60c177fb613b2298e45564b6b4a2`.

**Verdict: retain the architecture; address the six P1 findings before expanding rollout.** The rebuild has a credible foundation, substantial tests, real server-rendered text, and useful separation from the legacy client. The remaining risk is concentrated where navigation, component lifetime, asynchronous requests, persistence, and Django meet. Passing the present suites does not establish those contracts.

This is an independent follow-up to `docs/reader-future/CODE_REVIEW_2026-10-28.md`, including verification of its October 29 fix claims. It is not a restatement of that review. Fourteen actionable findings follow: **six P1, eight P2**. Separate sections cover architectural judgment, decided work still outstanding, documentation conflicts, and implementation order.

## Scope, sources, and evidence standard

The attached workspace was on `feature/admin-mcp-topic-prompts`, with unrelated local changes. The actual reader branch was found at `/Users/akiva/Sefaria/dev/Sefaria-Project-reader-next`. Tests and experiments ran in an isolated copy at `/private/tmp/reader-next-review-20261029`; no application fixes were made to either checkout. During the review, unrelated changes appeared in the reader checkout's `reader/views.py`, `sefaria/urls_shared.py`, and a library-assistant test. Those concurrent edits are outside this review. The reader client copied for testing corresponds to the reviewed branch.

Sources used:

- The 29-area specification under `docs/reader-future/`, including its product/architecture distinctions, `DECISIONS.md`, `CROSS_CUTTING.md`, and `TARGET_ARCHITECTURE.md`. The generated atlas baselines are historical inventories, not current proof of implementation.
- Reader implementation documents: `ARCHITECTURE`, `WORKSPACE`, `MULTIPANEL_PLAN`, `HANDOFF`, phase plans, deployment notes, feature inventories/statuses, and relevant code/test references.
- GitHub descriptions and discussions of [#3818](https://github.com/Sefaria/Sefaria-Project/pull/3818), [#3821](https://github.com/Sefaria/Sefaria-Project/pull/3821), [#3822](https://github.com/Sefaria/Sefaria-Project/pull/3822), [#3826](https://github.com/Sefaria/Sefaria-Project/pull/3826), [#3870](https://github.com/Sefaria/Sefaria-Project/pull/3870), [#3907](https://github.com/Sefaria/Sefaria-Project/pull/3907), [#3916](https://github.com/Sefaria/Sefaria-Project/pull/3916), and [#3892](https://github.com/Sefaria/Sefaria-Project/pull/3892). The six digest PRs were closed in favor of the consolidation; #3916 is merged. The learning-workspace POC remains explicitly “do not merge.” Closure of a digest is not rejection of its contents.
- Curated wiki-derived library material: *Reader, Sheets & Web Front End (full rebuild)*, *Library, Reader & Sheets — Product*, and *Design & UX*. These provide historical constraints and distinguish separate experiments. They do not substitute for current branch code.
- Reader frontend, Node middleware/proxy, relevant Django note/reset contracts, Helm/nginx rollout wiring, cache/data adapters, authentication, analytics, localization, and test infrastructure.

**Wiki reviewed directly:** the local clone at `/Users/akiva/Sefaria/sefaria-wiki`, clean at `f04c3ee7b1903591d004bd18c37d0ada53159d05`, was included after the user identified it. The reader project index, October 6 and October 8 strategy discussions, October 28 standup reader passage, pre-deploy checklist, sidebar behavior reference, scroll-incident investigation, NG render seam, Library Next and Learning Workspace project pages, testing strategy, and relevant July audit findings were consulted. Section 9 reconciles these sources with the current review. Original Slack threads, linked recordings, and the full raw meeting transcripts were not independently read; wiki summaries retain their own provenance and uncertainty.

**Review depth:** broad architecture review and targeted code-path review of the implemented reader and its boundaries, with executable checks for the highest-risk interactions. This is not a claim that every line of the legacy application, every atlas feature, every browser, or every production configuration was exercised.

Evidence labels below:

- **Browser reproduced:** production build in Chromium against recorded/synthetic local fixtures; no live-service mutation.
- **Test reproduced:** a targeted temporary test establishes the behavior. The supplied evidence tests assert the current defect; reverse the assertion when implementing a fix.
- **Code traced:** connected caller/callee behavior is established from source; the full deployed flow was not executed.
- **Known delivery gap:** a decided requirement is not implemented; kept separate from newly discovered bugs.

All source paths below are relative to the reviewed repository. For portable line references, prepend `https://github.com/Sefaria/Sefaria-Project/blob/d6387d3ae09d60c177fb613b2298e45564b6b4a2/` and append `#L<number>`.

## 1. Prioritized findings

| ID | Priority | Finding | Evidence |
|---|---|---|---|
| F01 | P1 | Editing a note can move it to another passage | Component test + Django contract |
| F02 | P1 | Opening/closing a sidebar destroys and recreates the reading column | Production browser |
| F03 | P1 | Section windowing retains the opening section and blocks eviction behind it | Production browser + source |
| F04 | P1 | A late edge request inserts the old version after a version change | Controlled async component test |
| F05 | P1 | Search POST reads escape the upstream deadline | Transport test + SSR loader |
| F06 | P1 | Expired reset-link resend loses the token needed by the new backend check | End-to-end code trace |
| F07 | P2 | Sidebar view navigation drops stable panel keys | Production browser/history inspection |
| F08 | P2 | nginx does not intercept reader-generated 503s for the documented fallback | Configuration + nginx contract |
| F09 | P2 | Cold range resolution downloads the complete range before applying the cap | Fixture-backed query test |
| F10 | P2 | Linked ranges are still truncated to one containing section | Adapter/caller trace |
| F11 | P2 | Save/history record requested versions instead of the resolved versions shown | Data-flow trace |
| F12 | P2 | Ref-index disk stores remain outside garbage collection and the byte budget | Storage trace |
| F13 | P2 | CI's recording cache is not a deterministic end-to-end test fixture | Workflow/proxy trace |
| F14 | P2 | HTTP 408/429 are not marked as upstream failures for 503 mapping | Transport test + middleware trace |

### F01 — [P1] Keep a note's original anchor while it is being edited

**Sources:** `reader-next/src/ui/NotesView/NotesView.tsx:38,61`; `reader-next/src/features/reader/ConnectionsPane.tsx:450`; `reader-next/src/lib/user/notes.ts` (`saveNote`); `reader/views.py:2554` (`notes_api`).

The note editor retains `editing` and `text` when its `notes` prop changes. Its save callback, however, uses the current `notesRefs`. If a reader edits a note on verse A, then changes the main-text selection to verse B while leaving Notes open, Save submits the old note ID with B's refs. Django turns the submitted refs into the note's `ref` and updates that record. This can silently relocate an existing private note.

The temporary component test enters edit mode for `old-note`, rerenders with the next selection's empty notes, and confirms Save still submits that ID and text. The server mutation behavior is established from source; no real note was changed.

**Fix:** bind an edit session to `{noteId, originalRefs, draft}`. An edit must preserve its original anchor unless an explicit move operation is requested. A selection change should either retain a clearly labeled anchored draft or prompt before discarding it. Keying the component by selection alone would prevent relocation but can silently discard unsaved text, so that is not a complete fix.

**Regression gate:** edit A, select/scroll to B, save; verify A retains the note and B receives none. Also test a new draft, navigation away, and a failed save.

### F02 — [P1] Preserve the main column's React ancestry when the sidebar toggles

**Sources:** `reader-next/src/features/reader/TextPanel.tsx:514-518`; `reader-next/src/ui/SplitView/SplitView.tsx:37` onward. Related earlier finding: R-24.

The panel frame changes from `leaf(main)` without a sidebar to a row split containing `main` and the sidebar. `SplitView` renders these as different component ancestry. The existing `TextColumn` is unmounted and a new one is mounted. A stable key deeper in the tree cannot preserve a component whose parent structure was replaced.

In the production browser experiment, a marker attached to the existing scroller disappeared when a segment click opened the sidebar. This was reproduced after first confirming that closing the preceding workspace panel preserved the scroller. The workspace-level one-child-row repair therefore does not solve the same problem inside each panel.

Consequences include losing loaded sections, open footnotes, DOM selection, and the live scroll engine/anchor. A freshly mounted column may reposition to the URL and make a simple screenshot appear correct while the continuity contract is still broken.

**Fix:** render a stable panel frame and stable main slot in both states, with the optional sidebar as a sibling. Apply the existing workspace stabilization principle at the inner frame too. Avoid using tree normalization to change the main content's React ancestry.

**Regression gate:** mark the scroller, open a footnote, load neighboring chapters, select text, toggle the sidebar, then close it. The element and retained section state must survive in desktop and phone layouts.

### F03 — [P1] Remove the opening-section dependency from windowing

**Sources:** `reader-next/src/features/reader/TextColumn.tsx:282-324`; `TextPanel.tsx` (`heldByColumn`). Related earlier finding: R-25.

The trimming loop walks from the beginning and breaks as soon as `keep(p.ref)` is true. `keep` always includes the original sections. During ordinary forward reading, the original first section remains the first element forever, so the loop stops before removing any old section behind the reader. Walking in reverse has the analogous problem for ordinary backward reading.

A production-build fixture experiment loaded Genesis 1 through 13, moving to the bottom between loads and waiting beyond the 400 ms idle interval. All 13 sections remained. A second run marked reading intent and confirmed that the URL advanced to Genesis 18:29, yet all 19 loaded sections remained after repeated 650 ms pauses. This is a structural failure of the bound, not a proposed optimization based on an unmeasured memory threshold. Synthetic later chapters were used to isolate the algorithm; the result is not a live-library memory benchmark.

**Fix:** separate a column's navigation identity from the sections it retains. An arrival ref should not have to remain mounted to prove this is the same column. Maintain a contiguous window around the current anchor, preserve the anchor/offset while trimming, and keep enough boundary metadata to fetch in either direction. Merely changing `break` to `continue` risks gaps and broken neighbor loading.

**Regression gate:** traverse at least 30 sections forward, backward, and across the starting point. Assert a bounded section/segment count, correct adjacent refs, stable anchor offsets, and correct Back behavior after trimming.

### F04 — [P1] Reject obsolete edge-load results after a version change

**Sources:** `reader-next/src/features/reader/TextColumn.tsx:166-220`. Related earlier finding: R-26.

The version-swap effect guards its own results with `cancelled`, but the independent `load(direction)` closure has no generation/version guard. It captures the versions from when it started and later appends its result unconditionally.

Reproduced ordering:

1. Genesis 1 is displayed in OLD.
2. Begin loading Genesis 2 in OLD and hold the response.
3. Change to NEW; Genesis 1 successfully swaps to NEW.
4. Release the Genesis 2 response.

The column then contains Genesis 1 NEW and Genesis 2 OLD. The NEW swap already ran and did not include the later section. No subsequent version-key change repairs it. The temporary component test verifies the mixed result.

**Fix:** give column loads a generation containing the resolved version selection. Before committing any edge result, compare it with the current generation; discard or reload obsolete results. Store version identity alongside each section, so a failed swap can also be represented honestly rather than silently retaining mixed editions.

**Regression gate:** cover the ordering above, rapid A→B→C changes, both edge directions, and failures. Verify the rendered text's edition as well as the header/URL.

### F05 — [P1] Give search reads a deadline even though their HTTP method is POST

**Sources:** `reader-next/src/server/internal-fetch.ts:49-56`; `reader-next/src/lib/search/search-page.ts` (`fetchSearch`); `reader-next/src/lib/search/text-search.ts`; `reader-next/src/lib/search/dicta.ts` (`fetchDictaSearch`); `reader-next/src/routes/search.tsx`.

The global transport only adds a timeout to GET and HEAD. Search-wrapper and Dicta search are semantically reads implemented as POST. The search route awaits them before its loader finishes. TanStack's cancellation signal is not itself a deadline; absent cancellation, a stalled POST can hold the render until an outer infrastructure timeout. Dicta books has its own timer, but Dicta search does not.

A temporary transport test confirms that an ordinary search POST is passed through without an added signal while a GET receives a deadline. This remains a gap in R-05's “every server-side read” claim.

**Fix:** classify calls by operation semantics. Explicit read helpers must accept a deadline regardless of method, combined with caller cancellation. Preserve the deliberate policy for actual writes separately. Add a page-level render deadline as a final bound on serial work and fan-out.

**Regression gate:** a POST search upstream that never responds must terminate within the configured read/render budget. Test Sefaria search and Dicta separately, plus partial fallback behavior.

### F06 — [P1] Preserve authenticated resend proof across an expired reset-link redirect

**Sources:** `reader-next/src/server/pass-through.ts:94-101`; `sefaria/views.py:179-218`; `reader-next/src/features/auth/views.tsx:400-408`; `reader/tests/password_reset_confirm_view_test.py:74` onward.

The new resend hardening correctly refuses to email an arbitrary UID. But it needs a cryptographically valid expired token. The Node flow loses that proof:

1. Reader visits `/password/reset/confirm/<uid>/<expired-real-token>/`.
2. Django rejects the expired link. Unlike the valid-token redirect path, this does not place the expired token in the reset session.
3. `passResetLink` replaces the invalid-link HTML with a redirect to `<uid>/set-password/`, dropping the original token.
4. The expired-link UI POSTs `{action: "resend"}` to the sentinel URL.
5. `_expired_token_of_user` looks in the session for the missing token and returns false. The response is deliberately a uniform 200, so the UI reports success although no email was sent.

This is a connected code-path finding, not a full Django execution in this environment. The backend test posts directly to the original expired-token URL, bypassing the redirect that creates the problem. Frontend tests mock the sentinel POST as successful. Neither tests the composed flow.

**Fix:** retain server-side, bounded resend proof after verifying the expired token, or route the user into the ordinary email-address reset request flow. Preserve token privacy and the enumeration/rate-limit safeguards. Do not restore UID-only resends.

**Regression gate:** an expired real email link through Node → Django → sentinel UI → resend sends one email. Forged links, missing users, used tokens, and rate-limited clients retain uniform responses and send none.

### F07 — [P2] Route sidebar view changes through the commands that preserve panel keys

**Sources:** `reader-next/src/features/reader/TextPanel.tsx:237-243`; `reader-next/src/lib/workspace/commands.ts` (`go`, `panelKeysOf`, `withPanelKeys`). Related earlier finding: R-24.

`goSidebarView` calls `router.navigate` directly with only `{nav, panel}`. It omits the `panelKeys` that `commands.go` adds. After a panel has been renumbered, its stable key differs from its positional ID. Changing a sidebar view then drops that identity and remounts the whole panel.

Production-browser proof: open two panels, close the first, open the retained panel's sidebar, mark its panel and scroller DOM nodes, and choose Translations. Before navigation, history state contained `panelKeys: ['p2']`; afterward it contained no `panelKeys`. Both DOM markers disappeared. This is independent of F02: the sidebar was already open when its view changed.

**Fix:** make this a workspace operation through the same command interface as other reader actions. A minimal state-preservation patch helps, but maintaining multiple navigation paths will repeat the problem when more history fields are added.

**Regression gate:** after closing/reordering a preceding panel, navigate through sidebar views and Back/Forward without remounting the retained panel or losing its scroll/selection.

### F08 — [P2] Enable and test the intended nginx fallback for upstream response errors

**Sources:** `helm-chart/sefaria/conf/nginx.template.conf.tpl:198-246`; `reader-next/src/start.ts` (`upstreamStatus`); deployment runbook.

The reader location declares `error_page 502 503 504 = @varnish`, but there is no `proxy_intercept_errors on` in the template. nginx defaults interception to off, so a 503 response returned by the running Node server is forwarded to the browser rather than redirected to the named fallback. Connection failures and reader-generated error responses must be tested separately. See the [nginx directive contract](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_intercept_errors).

**Fix:** explicitly implement the intended response-error interception in the appropriate page location, with a decision about which methods are safe to retry and which responses must pass unchanged. Do not blanket-replay a state-changing request after an ambiguous upstream failure.

**Regression gate:** render the actual Helm configuration and test reader connection failure, reader-returned 503, reader 404, a healthy Django page, and a failed POST. Unit-testing `upstreamUnavailable()` cannot verify this deployment behavior.

### F09 — [P2] Apply the initial-section budget before fetching an unknown range

**Sources:** `reader-next/src/lib/text/queries.ts:109-140`; `reader-next/src/lib/text/plan.ts`; existing long-range test in `queries.test.ts`. Related earlier finding: R-05.

For an unknown book/node, the first request is `textQueryOptions(ref, sel)` for the entire requested ref. The four-section slice is applied only after that response has been downloaded, normalized, and cached. Thus a cold large range still requests the full range and can seed its whole payload into query cache/dehydration/persistence, followed by section requests.

The temporary cold-range fixture test starts with an empty `RefIndex`, requests Genesis 1:1–10:5, and confirms that the first request is the full range and that a range query containing over 100 normalized segments remains cached. The existing “long range loads only its first sections” test primes Genesis metadata before making its range request, so it misses this path.

**Fix:** resolve canonical metadata/shape separately from fetching all text, then request only budgeted sections. Remove temporary resolver payloads from dehydration/persistence when they duplicate section data. Include payload bytes and parsing cost in the budget, not only the final number of section requests.

**Regression gate:** empty browser and fresh Node process; long biblical, Talmud, and complex-commentary ranges; no full-range text request and no hidden aggregate range payload in HTML or IndexedDB.

### F10 — [P2] Assemble every section covered by a connected range

**Sources:** `reader-next/src/lib/text/segments-in-ref.ts:17-22`; `reader-next/src/features/reader/ConnectionsPane.tsx:191-211`. Related earlier finding: R-22.

`containingSectionRef` removes the last address component from the range's start and discards its end. The connected-text list then fetches only that one ref. For a link spanning Genesis 1:31–2:3, it fetches Genesis 1 and filters those segments; chapter 2 cannot appear because it was never fetched. The helper also guesses section depth from the ref's syntax, rather than using book metadata.

**Fix:** obtain a section plan for the complete linked ref using the shared planner/index metadata, fetch a bounded page of required sections, and assemble the selected segments. Keep the recent pagination/deduplication improvement.

**Regression gate:** a cross-chapter link, a commentary range crossing base verses/chapters, an already-section-level ref, and a depth-one dictionary entry. Check content at both endpoints.

### F11 — [P2] Save the versions actually resolved and displayed

**Sources:** `reader-next/src/features/reader/TextPanel.tsx:87,488-500`; `reader-next/src/features/reader/reader-route.ts` (`shownVersions`); `reader-next/src/lib/user/history.ts`.

The panel renders `panelVersionsShown(panel.versions, data)`, but constructs its Save/history record with `legacyVersions(panel.versions)`. A corpus preference resolved by the loader, such as Koren with no explicit `ven`, is therefore omitted from the saved record. A source-only URL is another case: it may display a resolved preferred translation while saving no translation. Requested and resolved state have been separated for rendering but not for persistence.

**Fix:** define the saved-place contract explicitly and use the effective/resolved selection when the promise is “save this passage in these versions.” Match saved-state lookup to that same representation. Avoid recording a newly requested version before its text has actually arrived.

**Regression gate:** saved corpus preference, source-only URL, explicit two-version URL, fallback from an unavailable translation, and in-flight version change. Reopening the saved item should display the intended edition.

### F12 — [P2] Include ref metadata and aliases in the disk budget

**Sources:** `reader-next/src/lib/cache/ref-index.ts:44-77`; `reader-next/src/lib/cache/storage.ts:118` onward; `reader-next/src/lib/cache/persisters.ts`. Related earlier findings: R-11/R-19.

The query-data garbage collector operates on `sefaria-reader` and its metadata database. `RefIndex` uses separate `sefaria-reader-refs-meta` and `sefaria-reader-refs-alias` databases. Expired/busted entries are ignored on read but never deleted, and there is no physical sweep or byte budget for these stores. The LRU limits apply only to the in-memory maps.

The fixes prevent unbounded server memory and stale reads, but they do not bound browser disk usage across distinct aliases, renamed works, and schema generations. The storage metadata also uses one timestamp for access and age; keep source freshness/expiry separate from LRU recency when revising it.

**Fix:** give all persisted stores a common accounting/eviction interface, or periodically sweep and cap the ref stores explicitly. Garbage collection should be repeatable during a long session, not rely solely on a later page visit or quota failure.

**Regression gate:** write many aliases, advance beyond TTL/change buster, run collection, and verify physical row/byte counts fall in every database.

### F13 — [P2] Separate deterministic CI replay from live API recording

**Sources:** `.github/workflows/reader-next-client.yaml:61-72`; `reader-next/scripts/api-cassette.mjs`; `reader-next/playwright.config.ts`.

CI uses `E2E_API_MODE: auto`. Missing recordings are fetched live. Recordings are unversioned GitHub Actions cache entries, keyed by e2e TypeScript files; there is also a broad restore prefix. Consequently the same revision can test against different API snapshots depending on cache availability, retention, and which branch populated it. A changed application request can silently record a new live response without an intentional fixture update. Dicta uses a separate hard-coded origin and is not routed through this cassette, so Hebrew search is not fully replayed either.

This improves repeated local runs, but it does not deliver the deterministic fixture gate claimed by the earlier fix plan.

**Fix:** publish a versioned/checksummed fixture bundle, run required CI in replay mode, fail on every unrecorded request, and make fixture refresh a separate reviewed operation. Cover external read providers as well. Keep a separate scheduled live contract/drift suite. Add a production-build and phone-profile job; the present e2e workflow runs desktop against Vite dev.

**Regression gate:** delete caches, disable outbound network, and run twice from a clean checkout. Results and fixture digest must match.

### F14 — [P2] Map upstream throttling/timeouts to the declared unavailable response

**Sources:** `reader-next/src/server/internal-fetch.ts:58-64`; `reader-next/src/features/reader/reader-route.ts:45-51`; `reader-next/src/start.ts` (`upstreamStatus`).

The reader loader intentionally rethrows API 408 and 429 so they can become 503 rather than 404. But the request health flag is set only for thrown transport errors or HTTP status ≥500. An HTTP 429/408 response therefore reaches the router error path without `health.failed`, and the middleware's condition for rewriting a 500 to 503 does not hold.

A temporary transport test confirms that a 429 response leaves `health.failed` false. The response middleware mismatch is established from source.

**Fix:** use a typed unavailable/retryable error classification in the error-to-response layer, including 408/429 and the desired `Retry-After` behavior. Avoid relying only on a broad mutable “some upstream failed” flag: an unrelated optional call should not relabel a genuine application bug.

**Regression gate:** upstream 404, 408, 429 with Retry-After, 500, timeout, malformed JSON, and an actual application exception each produce their intended HTTP status and fallback behavior.

## 2. Architecture assessment

### Keep the central direction

**React 19 + TanStack Start/Router/Query is a reasonable stack for this reader.** Nothing found justifies another rewrite. Text in the SSR HTML, a request-scoped QueryClient, one URL authority, section caching, pure workspace operations, logical RTL styling, and a real Storybook library are substantial improvements worth preserving.

**A sidebar owned by its text panel is the right domain model.** It removes the legacy need to synchronize a separate top-level connections panel with a neighboring text panel. Preserve the legacy numbering at the serialization boundary without recreating the legacy internal ownership model.

**Keep segment-and-offset anchoring.** The wiki's legacy failure history argues for anchoring to a concrete segment instead of a stale percentage; the new scroll engine follows that principle. F02–F04 are lifetime/concurrency failures around that engine, not a reason to return to the old percentage logic. (*Reader, Sheets & Web Front End (full rebuild)*, pp. 17–18.)

**Keep React UI separate from the Lit embed toolkit.** The specification's distinction is sound: share text transformation, contracts, and compatible tokens where useful; do not introduce a second rendering/cache lifecycle into the site's SSR reader merely because the toolkit is available.

**Keep the recent limits and enforcement improvements.** Link rows are no longer persisted; SSR-seeded query persistence exists; the full catalog is excluded from query dehydration; metadata/alias memory is bounded; client-only preference reads avoid a server call per scroll update; error scripts are bootstrapped once; architecture tests and CI now exist. Those changes should receive credit rather than being reported as absent again.

### Strengthen these seams before adding more behavior

**1. One navigation command path, with a real panel identity.**

The new `commands.ts` is useful, but UI actions still construct navigations independently. Distinguish three concepts in types: stable panel identity, legacy URL slot, and history-entry identity. Today position IDs still identify panel callbacks and saved positions, while `key` is bolted on for React. That split is easy to misuse, as F07 proves. Keep URL slots at the codec boundary; make state/commands/history use stable identities. Define navigation completion, cancellation, and error results once.

Do not persist every ephemeral fact in the URL. Durable view state belongs there; DOM selection, pending drafts, fetch generations, measured offsets, and drag-in-progress state have different lifetimes. “URL is state” should not force those into legacy query parameters.

**2. A reader lifecycle that separates navigation, loading, and window retention.**

The column currently decides whether a navigation is new by comparing arrival sections with the set it still holds. That forces initial sections to remain mounted and causes F03. Establish an explicit column/session identity and a typed navigation reason. The section window can then be evicted independently. A load result should carry `{sessionId, versionSelection, sectionRef}` and be accepted only into the matching generation.

A single per-panel reading signal can feed URL settlement, history, Continue Reading, and analytics. It should distinguish current focus, settled reading, and explicit selection. Use selective subscriptions only where measurements show a benefit; a new global store is not required merely to replace every local state variable.

**3. An explicit API transport and HTTP policy layer.**

The global fetch patch, query-client method overrides, request-health side channel, and proxy behavior distribute ownership across too many places. Centralize operation kind, credentials/request context, host/language policy, deadlines, retry classification, response status mapping, and observability behind an injected transport. Keep network reads, safe POST reads, and actual mutations distinct.

Avoid casually sharing viewer-dependent server data across requests. The request-scoped QueryClient is correct. A shared public catalog cache is reasonable, provided its host/site/language dependencies and invalidation are explicit. Historical SSR user-cache bleed is a reason to test alternating/concurrent users, not to reproduce the legacy singleton workaround. (*Reader, Sheets & Web Front End (full rebuild)*, pp. 4, 7, 24.)

**4. Counts-first connections remain the largest unresolved data-contract opportunity.**

Memory-only links solve a disk problem; they do not make the response small. The column still requests complete section links for dots, and Resources requests related data containing overlapping information. The branch's recorded measurements show multi-megabyte responses; those are historical measurements, not new benchmarks from this review.

Prioritize the already-proposed backend per-segment counts and selective related-data endpoint before polishing more client caching. Introduce them behind adapters, preserve sheet-link/essay/filter counting semantics, and update counts through the model/tracker/invalidation lifecycle. Query caching should not conceal a heavy payload contract. The wiki specifically identifies duplication, counts-first loading, and text rendering independently of connections as review criteria. (*Reader, Sheets & Web Front End (full rebuild)*, p. 14.)

**5. Cache freshness is a correctness contract, not just a TTL choice.**

The current seven-day text stale time and long catalog/reference retention need an explicit correction/invalidation policy. Varnish invalidation does not invalidate an already-fresh IndexedDB entry. Define expected behavior after a text correction, title/schema change, removed version, and user mutation. Prefer a library/edition generation or conditional revalidation contract over ad hoc cache-buster changes.

Offline promises also need scope: IndexedDB alone cannot boot a completely offline document navigation. No app-shell/service-worker strategy was identified in this client. Decide whether the product promises fast revisits, offline use within an already-open page, or cold offline launch. The original architecture document promises more than the current delivery can establish; the previous review explicitly questions whether offline reading is a product goal.

**6. Implement the display-model proposal incrementally.**

The settings registry and display slots can reduce repeated applicability/loading/rendering rules, especially for inline commentary. Build the smallest typed setting descriptor that unifies codec, scope, applicability, and control. Move one existing setting through it first. Prove that a new setting requires one declaration rather than changes across five layers before expanding the framework.

`TextPanel` and `ConnectionsPane` remain large orchestration units. Extract pure actions and separate sidebar view/data modules before adding more branches. Avoid replacing an if-chain with a registry whose entries still import the entire monolith. Keep adapters responsible for mapping actual API data, not merely casting generated shapes into reader-owned type names.

**7. Keep runtime validation where it proves a contract.**

Skipping the large generated validators in production is a defensible performance tradeoff if adapters check essential discriminants/errors and fixture/live contract tests catch drift. It is not equivalent to having a production-validated client. Document that distinction. Sanitization remains mandatory for untrusted HTML regardless of response-schema validation.

**8. Treat deployment and coexistence as part of the feature.**

The opt-in architecture is useful for controlled rollout, but test the entire nginx → Node → Varnish → Django chain and the reverse journey. Include cookie domain/order, account preferences, language/domain redirects, auth reset, editor refresh, analytics continuity, Node failure, and rollback. A set of passing frontend modules cannot prove that chain.

## 3. Decided requirements still missing or partial

These are **delivery gates**, not fourteen additional new bugs. They must be tracked against current decisions rather than reported as completed because infrastructure exists.

| Contract | Current state on this branch | Required next step |
|---|---|---|
| F1: legacy URL authority | Strong structured codec/golden tests, but alternate title-only versions and some older URL forms remain incomplete; multiple action paths remain | Round-trip/behavior matrix for all supported parameters and legacy deep links; make all actions use commands |
| F2 / D4: assistant and settings events | No `sefaria:bootstrap-url` / `sefaria:settings-updated` listener or public integration adapter found; assistant not mounted | Implement real-payload contract tests and queued command adapter; preserve replaceHistory semantics |
| F4: analytics parity | Auth naming/bootstrap fixes are present; panel `data-anl-batch` is absent; collector attaches after hydration; full stream parity has not been demonstrated | Replay matching journeys against the legacy stream; preserve early SSR interactions and dimensions |
| D1: field/lab performance | No web-vitals runtime collector or Pixel 7 throttled production budget in required CI | Add the agreed field metrics through existing GA4 configuration, plus production phone regression budgets |
| D2: runtime-controlled vendor scripts | New client reads config for a banner/Sentry; no unified registry for VWO/Hotjar/Unbounce; backend cache still process-local | Fix config propagation, typed client exposure, and per-page vendor gating in both clients |
| F5 / D3: dark mode | Root is deliberately pinned light; no Light/Dark/System feature-flag control; dark component suite fails | Complete tokens and control/storage/first-paint resolution; keep flag off until contrast gates pass |
| D5: preference precedence | Cookies only for key preferences; no owner preference GET/profile merge; host-only writers; Hebrew-interface defaults differ | Implement the decided profile/cookie resolver and save path, with source provenance and domain scope |
| `/interface` coexistence | Node still answers its own cookie-only route; Django profile save and domain switch are bypassed | Prefer the documented short-term Django pass-through unless an equivalent Node implementation is complete |
| D7: workspace | Stable React keys partly implemented, with F07; stacks/layout URL, resizing, keyboard drag/switcher remain future work | Stabilize identity first, then port approved capabilities without merging the experimental POC wholesale |
| User state | History/Save/notes implemented; Continue Reading remains device-local; browser position store ignores history-off preference | Preserve legacy cross-device behavior or explicitly gate/defer it; unify privacy/identity rules before new bookmark sync |
| Add-to-sheet integration | Mutation exists; `refresh-editor` BroadcastChannel notification absent | Restore cross-tab refresh while the legacy editor remains; do not wait for a new editor to ship |
| SEO metadata | SSR text/title/neighbor links exist; equivalent canonical/alternate/description metadata not found in reader routes | Define and test SEO parity for each newly served page type |

The historical strategy discussion explicitly did not settle rebuild scope or rollout, and it warns that a smaller implementation can look cleaner simply because behaviors were omitted. Use the later dated owner decisions to establish requirements; use the older discussion to identify migration risks. (*Reader, Sheets & Web Front End (full rebuild)*, p. 13; *Library, Reader & Sheets — Product*, p. 7.)

Likewise, NG Mobile and Library Next are separate experiments. Their React 16 constraints, overlay behavior, pinned commentary, or client-only rendering are not automatically requirements for this React 19/TanStack reader. The learning-workspace POC's right-click/definition/focus experiments remain distinct from the capabilities adopted by D7.

## 4. Coverage across the 29 specification areas

This table records the architectural disposition reviewed, not a claim of complete feature parity.

| Area | Review conclusion |
|---|---|
| Reader shell | Correct ownership model; fix frame identity, command bypass, and column lifecycle before advanced layout |
| Text display | Segment anchoring is worth retaining; windowing/concurrency are incorrect; settings/display proposal is still a proposal |
| Text types | Metadata-driven intent is sound; linked-text section guessing contradicts it; retain the book-type fixture matrix |
| Connections | Counts-first backend contract remains necessary; ranges and failed linked loads need explicit handling |
| Versions | Loader resolution improves first paint; async generations and persistence must use resolved versions consistently |
| Library navigation | Catalog slices/shared server catalog improve payloads; verify remaining client catalog cost and cache invalidation |
| Book pages | Continue Reading is device-only; preserve identity/version semantics when connecting it to user state |
| Topics | Largely Django-owned; preserve routing, language, and moderator boundaries during future port |
| Calendars | Diaspora key/memory-only retention improvements exist; date/custom/context refresh still need a unified preference contract |
| Search | Significant implemented surface; safe-POST deadlines, external-provider replay, and production mobile gates remain |
| Sheets viewing | Django pass-through is an intentional coexistence strategy; test redirects/module context instead of counting all unported UI as defects |
| Sheets editing | Keep out of this launch's accidental scope; preserve add-to-sheet/editor refresh and conflict behavior now |
| Collections | Django-owned; future permissions/owner guards require backend authority |
| Profiles/social | Django-owned; module routing and preference continuity are the present reader responsibilities |
| Saved/history/notes | F01 and F11 affect real user data; position/history/privacy contracts remain split |
| Notifications | Django-owned; preserve route/session context |
| Global UI | Good reusable primitives; large UI boundary baseline remains; central notices are not implemented |
| Accounts | Auth port is substantial; expired-link composition fails; test real backend flows rather than mocked success alone |
| Promotions/CMS | Notice-manager proposal is appropriate; new banner work should not recreate separate dismissal/priority rules |
| Static pages | Pass-through should remain until each page's routing/SEO/header contract is ported |
| Language/accessibility | Light English/RTL suites pass; domain/profile defaults remain incomplete; dark is not ready |
| AI | Integration contract is a decided missing capability, independent of how chatbot UI is mounted |
| URLs/routing | Golden URLs are useful; distinguish grammar parity from state/history/lifetime parity |
| Platform/SEO | SSR is a major improvement; operational deadlines/fallbacks and SEO parity need deployment evidence |
| API/data | Good adapter seam, but actual payload/freshness/validation contracts need stronger ownership |
| Linker/embeds | Keep toolkit/embed scope separate; share transformation/tokens intentionally |
| Admin tools | Retain Django authority; do not copy authentication/permission decisions into client visibility flags |
| Analytics | Same IDs and helper functions do not prove same event stream; early interactions and panel context are missing |
| Legacy pages | Inventory is a map for safe pass-through; explicit ownership and rollback tests should gate each removal |

## 5. Documentation and decision reconciliation

The records currently mix historical state, ratified decisions, proposed mechanisms, and completed-work claims. This directly affects implementation by an agent reading only one document.

1. **`WORKSPACE.md` contradicts the decided numbering.** It still describes sequential text-panel numbering and calls sidebar-induced gaps a legacy quirk not written. The current codec and `MULTIPANEL_PLAN` correctly preserve flat legacy slots with sidebar gaps. Update the workspace document.
2. **`HANDOFF.md` is a historical handoff, not current authority.** It says not to build stacks/drag and includes local-only source-repository instructions; D7 later adopts selected layout capabilities. Keep the historical note but point to the current decision register and current source-of-truth repository.
3. **`TARGET_ARCHITECTURE.md` §11 is stale.** It says no reader CI, no worktree dependencies, and cites older SHA/test counts. CI and dependencies now exist. Its runtime-config and theme descriptions also mix old “today” facts with later changes.
4. **Area documents still say “nothing decided.”** Several product/architecture summaries and Decisions sections retain that wording while the central register contains later D1–D7 decisions affecting them. Reconcile or explicitly label them as pre-decision snapshots.
5. **The October 28 review's closed findings need narrower status.** R-24 is partial because of F02/F07; R-25 is partial because of F03; R-26 is partial because of F04; R-05 is partial because of F05/F09/F14; R-22 is partial because of F10; R-19 bounds memory and stale reads but not disk collection; R-13 now has CI and cassettes but not deterministic replay.
6. **Do not equate an architecture baseline with compliance.** The test allows existing boundary/color violations. It does not enforce the planned preference/runtime-config namespaces or stable-key preservation on every reader navigation. Counted baselines also tolerate replacing an old violation with another in the same file. Keep the shrinking baseline, but state what is and is not guaranteed.
7. **Tag coverage is inventory linkage.** Current report: 325 of 908 in-scope features linked to tests/stories, 36%. This is not behavioral parity coverage. One tag can point to a weak test, and many legacy entries are intentionally replaced/retired. Publish implementation status, evidence quality, and active test coverage separately.
8. **Vendor provenance still needs one current answer.** The old architecture/handoff describe GPL/old ownership, while the later toolkit analysis describes Sefaria ownership/MIT. Verify the actual vendored snapshot and license files before updating the statements; do not infer the license of the whole Sefaria repository from the toolkit license.

Recommended precedence: **dated owner decision → current implementation/evidence → current area specification → older plans/handoffs/atlas baseline**. A document discrepancy does not authorize changing a product decision silently. Amend the decision when scope actually changes, and identify the superseding entry.

## 6. Validation performed

| Check | Result |
|---|---|
| TypeScript typecheck | Pass |
| Existing unit/architecture suite | 156 files; 1,347 passed; 3 todo |
| Production build | Pass |
| English/light component suite | 55 files; 287 passed |
| Hebrew/RTL/light component suite | 55 files; 287 passed |
| Dark component suite | 13 files failed, 42 passed; 67 tests failed, 220 passed |
| Atlas tag validation | Pass; 325/908 in-scope features tagged, 36% |
| Targeted proof tests | 5 tests across 3 temporary files: note editor lifetime, old-version edge race, cold-range payload, POST deadline, 429 health classification |
| Production Chromium experiments | Reproduced inner-column remount, loss of stable history keys/panel DOM on sidebar navigation, and unbounded section retention |

The initial isolated dependency symlinks prevented Storybook imports; dependencies were copied into the temporary review directory and the successful suites above were rerun there. Those setup failures are not counted as branch defects.

**Not performed:** full live-API e2e suite; real account/SSO/email/note/sheet mutations; deployed nginx/Helm failure injection; Mongo-backed Django reset tests; Safari/Firefox/native-device checks; real-user field measurement; fresh live performance comparison against legacy. Browser experiments use controlled fixture data, including synthetic later Genesis chapters. They establish algorithm/lifetime failures, not production performance numbers.

## 7. Suggested implementation order for Claude

### Batch A — Protect data and restore bounded failure behavior

Fix F01, F04, F05, F06, and F14. Keep the reproduction tests, change them into expected-behavior regressions, and add the real composed Django reset flow. Preserve existing security safeguards. Make save/history failures and edition mismatches visible where reader decisions depend on them.

### Batch B — Make panel identity and column lifetime explicit

Fix F02 and F07 together, then F03. One command path, stable panel identity/history, stable inner frame, independent column navigation identity, bounded contiguous section window. Test the same scenarios with two panels, a renumbered panel, a phone sidebar, range arrival, and Back/Forward. Do this before stacks, resizing, linked scroll, or additional panel kinds multiply the lifecycle paths.

### Batch C — Finish data and deployment contracts

Fix F08–F12. Add counts-first/selective API work through the existing model/tracker/invalidation hooks. Put actual byte/section limits at the transport/planner boundary. Define freshness/invalidation and requested-vs-shown edition semantics. Exercise a rendered nginx configuration rather than only Node response helpers.

### Batch D — Turn the existing suites into trustworthy release gates

Fix F13. Version fixtures, enforce replay, add external providers and production/mobile tests. Add a small set of adversarial integration cases rather than more happy-path assertions. Gate architecture debt growth and make reductions reviewable. Retain a separate live drift suite.

### Batch E — Complete the decided product contracts

Implement preference precedence/domain/profile persistence, integration events, analytics parity, config propagation/vendor gating, and the agreed web-vitals path. Finish dark mode behind its flag with contrast tests. Port adopted layout capabilities only after identity/windowing is stable. Track unported product areas as explicitly Django-owned rather than silently counting them as rebuilt.

**Acceptance criteria for expanded rollout:** no open P1s from this review; deterministic required checks; deployed fallback/rollback verified; representative English/Hebrew account and editor coexistence journeys; agreed analytics diff; measured production phone budgets; and an explicit list of decided capabilities intentionally deferred. A unit-test total or a “all review findings fixed” note is not sufficient evidence.

## 8. Reproduction bundle and handoff instructions

The adjacent `evidence/` directory contains the temporary proof tests and browser scripts. Copy tests into the corresponding locations in an isolated `reader-next/` copy before running them:

- `review-regressions.test.tsx` → `src/features/reader/`.
- `review-deadline.test.ts` → `src/lib/cache/`.
- `review-cold-range.test.ts` → `src/lib/text/`.
- `review-fixture-server.mjs`, `review-browser.mjs`, `review-identity.mjs`, and `review-window-real-intent.mjs` → reader-next root.

Run the three tests with the existing Vitest unit project. They are **proofs of the present defects**, so passing means the bad behavior was observed. Convert assertions and mocks into permanent regression tests as each fix lands. The browser scripts use a built client and a local-only fixture API on ports 3398/3399. The fixture server never proxies requests to the real Sefaria service. Browser dependencies such as fonts can still load externally; this is not an offline-app certification.

Do not apply the evidence harness to the production server, overwrite the existing October 28 review, treat POC opinions as decided behavior, or fix findings against the wrong branch. Review the final changes against `d6387d3ae0`, update affected docs in the same change, and do not bump the global agent-doc stamp for this targeted review.

## 9. Direct Sefaria wiki reconciliation

This supplement uses the checked-in future-reader specification **and** the local [Sefaria engineering wiki](https://github.com/Sefaria/sefaria-wiki). It does not change the fourteen code findings or their priorities. It strengthens the acceptance criteria and corrects the earlier source limitation.

### Strategy and decision authority

The [October 6 discussion](/Users/akiva/Sefaria/sefaria-wiki/wiki/meta/meeting-2026-10-06-lev-api-key-status-reader-rewrite.md) frames the atlas as an inventory for product to decide what to keep; bugs and abandoned behavior must not automatically become requirements. The [October 8 strategy discussion](/Users/akiva/Sefaria/sefaria-wiki/wiki/sources/sefaria-tech-talk-2026-10-08-reader-rebuild-strategy.md), especially “How do we know it is better?”, “Taking it to product,” and “Open questions,” records no agreed rebuild success measure or rollout decision at that meeting. The [October 28 standup](/Users/akiva/Sefaria/sefaria-wiki/wiki/sources/engineering-standup-2026-10-28.md) subsequently records parity as the target and discussion of the 29 areas; SEO/GEO harm is presented as a concern, not measured causality.

**Consequence for Claude:** use the later dated decisions in `docs/reader-future/DECISIONS.md` for adopted requirements, and preserve attribution and uncertainty for earlier suggestions. Do not infer current organizational disapproval from the October 8 “no decision” note, or universal product approval from an implemented atlas item. Record explicitly which gaps are intentional product deferrals. Measure user-visible improvement against legacy: successful reading journeys, continuity, payloads, time to readable text, error recovery, and emitted analytics. More tests or less code alone do not answer the team's original question.

### Current wiki claims that the code review qualifies

The [Reader Next index](/Users/akiva/Sefaria/sefaria-wiki/wiki/projects/reader-next/_index.md) is an excellent entry point but summarizes intended guarantees too strongly in several places:

| Wiki statement | Evidence in this review | Required qualification |
|---|---|---|
| Other apps enter through workspace commands; panels have stable history keys | F07 bypasses that path and loses keys | Audit every navigation writer, including sidebar mode changes |
| API failure becomes 503, never 500 | F14 leaves 408/429 outside health classification; F05 has unbounded POST reads | Assert the composed transport, route and middleware behavior |
| Sections beyond three screens are removed after idle | F03 retains the original section and blocks eviction | Require a production-build long-read bound test |
| Disk cache has a 150 MB LRU budget | F12 leaves ref/alias databases outside collection | State precisely which stores the budget covers until fixed |
| Cassettes keep the suite steady when live data changes | F13 permits live misses and unversioned cache reuse | Enforce replay with versioned fixtures in required checks |
| R-34 reset resend fixed | F06 identifies a frontend/proxy/backend composition gap | Verify the expired-link journey through Node and Django together |

These are documentation discrepancies supported by current code evidence, not six additional findings. Update the wiki's durable claims after the corresponding fixes are verified; do not report the prior review as universally complete.

The index also describes **draft PR #3923, branch `reader-optin`**, with a profile-backed `reader_version` cookie, separate reader service, and nginx cookie routing. That is a separate rollout implementation described by the wiki, **not verified code in this review at `d6387d3ae0`**. Its existence narrows the earlier “define coexistence” recommendation: review and validate that concrete branch rather than inventing another switch. Exercise anonymous and signed-in opt-in/out, profile/session cookie resync, cached HTML separation, static-path exclusions, failed reader responses and rollback. The wiki reports Cloudflare HTML/API as DYNAMIC on October 29; this is a dated observation, not a permanent deployment guarantee. F08 still applies to the reviewed configuration, and the opt-in configuration needs its own rendered-nginx check.

### Turn the existing pre-deploy list into measured evidence

The [pre-deploy checklist](/Users/akiva/Sefaria/sefaria-wiki/wiki/projects/reader-pre-deploy-test-list.md) is explicitly the shared list of extra checks, with SB-01 through SB-09 and an empty run log in this snapshot. Its thresholds are **proposals**, and it explicitly says a failure does not automatically block deployment: document it and notify the channel. The stricter expanded-rollout criteria in this review are my recommendations, not a claim that the team already adopted them.

Carry its test intent into Batch D: warm and cold Genesis 1:1; click-to-summary time; requests and bytes for Resources; every sidebar view; reopen/back/reload; continuous chapter scrolling; constrained phone CPU/network; storage growth; and a signed-in/signed-out legacy comparison. Retain the dated October 18 measurements as historical baselines, not new benchmark results. In particular, 11.3-second cold links and a roughly 15.6-second related-data timeout explain why warm fixture runs cannot certify cold-origin behavior. Full and duplicate payloads remain the reason to prioritize counts-first/selective APIs.

**Revise stale checklist expectations before using it mechanically.** It describes connections persisted for seven days, but the reviewed current policy keeps connections in memory. SB-05's zero connection requests after reload and SB-08's persisted-link baseline no longer describe the current design. Preserve those items with an explicit dated revision or retirement per the checklist's instructions; replace them with current memory-cache reuse, intended reload behavior, and total disk growth across queries, refs and aliases. Do not restore connection persistence merely to satisfy a stale test. Fill a run log against an exact build and environment; this review's synthetic experiments do not fill the missing live performance run.

### Add the hard historical cases to regression coverage

The [scroll incident investigation](/Users/akiva/Sefaria/sefaria-wiki/wiki/questions/Reader%20Scroll%20Jump%20on%20Connections%20Open%20(sc-29112).md) distinguishes section insertion, width reflow, navigation resets and stale scroll state. It also explains why wide-screen attempts missed a narrow-window failure. Retain segment/offset anchoring, then test around a 1000 px desktop window, sidebar open/close, long Hebrew/Zohar sections, same-book navigation between unequal multi-section ranges, chapter destinations without selected segments, first upward gesture after navigation, and insertion above the viewport. These are historical test cases, not claims that all legacy bugs recur in the new engine. F02–F04 show why engine-level anchor correctness alone is insufficient.

The [Connections Sidebar reference](/Users/akiva/Sefaria/sefaria-wiki/wiki/concepts/Connections%20Sidebar%20(ConnectionsPanel).md), updated October 29, supplies subtle parity cases: `lang2` controls sidebar language independently of interface language; descriptions may come from TOC fallback; category rows differ from Resources rows; zero-count and unknown-count behavior differ; commentary consolidation and pinned ordering matter; Hebrew block direction cannot be supplied only by an inline span; commentary numbers differ on phones. Moderator-only topic search must also be included in privileged journeys. Treat the deep-link omission of zero-count commentators as a documented cache accident, not desired parity. Compare every view through click, direct URL, reload and Back, in both sidebar languages. This review did not independently rerun that full visual matrix or promote these historical cases into new defects.

The July [A3 frontend audit](/Users/akiva/Sefaria/sefaria-wiki/wiki/audits/2026-07-code-audit/reports/A3-reader-frontend.md) and [A7 error-UX audit](/Users/akiva/Sefaria/sefaria-wiki/wiki/audits/2026-07-code-audit/reports/A7-reader-error-ux.md) describe legacy error-as-data caching, never-settling promises, telemetry gaps and cross-panel selectors. They justify explicit malformed-200-body, retry, error-boundary and per-panel-isolation tests. They do **not** establish that their July legacy findings are still present in this client or production today. In particular, the A7 live Sentry configuration was itself marked unverified.

### Keep independent experiments separate

The [NG render seam](/Users/akiva/Sefaria/sefaria-wiki/wiki/repos/sefaria-project/ng-reader-render-seam.md) preserves Django rendering/SEO and selects a separate React 16 bundle; [Library Next](/Users/akiva/Sefaria/sefaria-wiki/wiki/projects/library-next/_index.md) deliberately uses a client-rendered React 16 SPA and the legacy singleton; Reader Next uses React 19 and Node SSR. These are different architectural tradeoffs, not contradictory requirements for this branch. The [Learning Workspace page](/Users/akiva/Sefaria/sefaria-wiki/wiki/projects/learning-workspace/_index.md) explicitly labels the POC never to be merged and distinguishes Daniel's decisions from Claude's defaults. Only later explicitly adopted ideas belong in the reader requirements. Its known positional-identity and phone limitations reinforce the sequencing in Batch B; they are not new defects discovered in the reviewed branch.

### Library context used

The library grounded three review choices: preserve segment/offset anchors, test boundary behaviors rather than equating simplification with parity, and distinguish independently developed experiments from approved reader requirements. It supplied historical evidence, not the newly reproduced defects.

┌─ Trove ────────────────────────────────────────────────────┐
│ Read: Reader, Sheets & Web Front End (full rebuild);         │
│ Library, Reader & Sheets — Product; Design & UX              │
│ Learned: migration boundaries · segment anchors · scope     │
│ How it helped: evaluated current contracts instead of       │
│ importing separate POC decisions into this reader.          │
│ Worth remembering: “looks cleaner because it implements     │
│ fewer behaviors” — Reader, Sheets & Web Front End, p. 13     │
└────────────────────────────────────────────────────────────┘
