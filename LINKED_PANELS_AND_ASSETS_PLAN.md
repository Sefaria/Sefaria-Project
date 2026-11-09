# Linked Panels and Claude Assets: Build Plan

**Date:** 2026-11-27
**Owner:** Akiva Berger
**Status:** Plan for a build session. Nothing is built. Decisions below marked "decided" were made by Akiva on 2026-11-26/27; everything else is a proposal.
**Repos touched:** Sefaria-Project (`reader-next/` and Django), `Sefaria/sefaria-social`, `Sefaria/ai-chatbot` (the MCP lives in `server/mcp_server/`).

## 1. What we are building

Two things that share one mechanism.

1. **Linked panels.** Two reading panels follow each other at segment level. Genesis 1 in one panel and Rashi on Genesis in a separate panel: scroll either, the other moves.
2. **Claude assets.** An interactive HTML page made in Claude (for example a parallax story of creation tied to Genesis 1) opens as a panel in the reader, linked both ways to the text panel. It is stored long term, belongs to a shiur, shows on the author's profile, and a published one is discoverable from the sidebar of every segment it covers.

The shared mechanism is a **link** between two panels that carries a **place** (a base-text ref). Each panel kind has an **adapter** that turns its own position into a place and a place into its own position.

| Panel pair | Adapter | Where the mapping comes from |
|---|---|---|
| Same text, two versions or translations | `same` | Refs are identical |
| Text and its commentary or Targum | `commentary` | Link data the reader already fetches |
| Text and a Claude asset | `asset` | The asset maps refs itself and talks over a message channel |

## 2. Decisions

### Decided by Akiva (2026-11-26/27)

| # | Decision |
|---|---|
| D1 | Opening a commentary as its own panel links it automatically. |
| D2 | A link symbol sits between two linked panels: Sefaria blue while linked, grey after a break-away. Clicking the grey symbol links them again. |
| D3 | When the base segment has no comment, the commentary panel holds its place. |
| D4 | Auto-link whenever the built-in segment data supports it. Translations and versions of the same text always do. Commentary and Targum do. |
| D5 | The asset is part of the shiur, which is a Sefaria Social asset. Model it properly in Social's database: a shiur parent with its recordings, reader timeline, transcript and Claude assets. Files go to cloud storage. |
| D6 | Showing in the sidebar for discovery requires the author to have Social's "blue check" (a verified profile). |
| D7 | Network access: inside a shiur anything is allowed. For the sidebar, use a trusted CDN list, with a variable that turns the list on or off. |
| D8 | Sefaria hosts a copy of every asset (immutable versions). The live Claude URL is not embedded; it is kept only as a source link. This supersedes the earlier "author updates at will" answer, accepted by Akiva on 2026-11-27 ("I like this"). |
| D9 | The asset's position is recorded in a shiur by recording the reader state only. No new state slice. On replay the reader moves and the link drives the asset. |
| D10 | The MCP gets a way to write to Social as the signed-in user. |
| D11 | There are three ways in: the MCP tool, a file upload, and import from a URL. |

### Proposed, not yet confirmed (ask Akiva before building the part that depends on each)

| # | Proposal | Why it is open |
|---|---|---|
| P1 | **Break-away rule.** A link is two-way, so scrolling either panel moves the other and "drift" cannot happen the way it does in a room. Proposed: a link goes grey only when (a) the user clicks the symbol, or (b) one panel is navigated somewhere the adapter cannot map (a different book). Relinking snaps the other panel to the panel the user last touched. | Earlier I proposed the shiur rule (section change or 5+ segments). On reflection it does not fit a two-way link. Akiva has not answered either version. |
| P2 | An asset can exist without a recording: a shiur row that holds only an asset, or an asset attached to no shiur yet. | Asked, not answered. The data model below allows both. |
| P3 | Parallel passages do **not** auto-link (their links are sparse and many-to-many). A manual "link these panels" action may come later. | Follows from D4, but say so to Akiva. |
| P4 | Import from URL takes a link to a raw HTML file. A `claude.ai` link is refused with a message that names the two working routes. | See section 9: a Claude artifact link returns only an app shell. Akiva may send a public artifact link to test again. |
| P5 | The sandbox domain for asset content, the trusted CDN list, and the size limit (proposed 5 MB per version). | Need owner and infrastructure input. |

### Defaults taken by the build session (2026-11-27, Akiva asleep; each is easy to change)

| # | Default taken |
|---|---|
| P1 | Taken as proposed: grey only on the symbol click or an unmappable navigation. |
| P2 | Taken: an asset is its own row; a shiur references it. An asset needs no shiur or recording. |
| P3 | Taken: parallel passages do not auto-link. |
| P4 | Taken: `claude.ai` and `claudeusercontent.com` URLs are refused with the two working routes named. |
| P5 | Size limit 5 MB per version. Content origin is a setting (`ASSET_CONTENT_ORIGIN`); no production domain chosen. CDN list setting `ASSET_TRUSTED_CDNS` defaults to `cdnjs.cloudflare.com, cdn.jsdelivr.net, unpkg.com, fonts.googleapis.com, fonts.gstatic.com`; `ASSET_TRUSTED_CDNS_ENABLED` defaults to off. |
| Route | Social routes use the prefix `/api/v1/claude-assets`. |
| Refs | Sefaria gets `POST /api/refs/expand` (body `{"refs": [...]}`, max 200) returning `{"results": [{"input", "ok": true, "ref", "heRef", "sectionRefs", "segmentRefs"} or {"input", "ok": false, "error"}]}`, unless an existing endpoint already does this. |
| Token | An identity token issued to an `mcp` token carries `via: "mcp"`; Social accepts such tokens only on `POST /api/v1/claude-assets` and `POST /api/v1/claude-assets/import`. |
| Contract | Phase 2 keeps asset panels out of the SurfaceHost contract: surfaces keep seeing text panels only (see the Phase 2 notes in the build log). |

## 3. What exists today (verified 2026-11-26/27)

Read these before designing. Paths are relative to each repo. For reader-next use `origin/reader-next`; the local worktree `~/Sefaria/dev/Sefaria-Project-reader-next` was 16 commits behind. For Social use `origin/main`; the local checkout was far behind.

### reader-next (`Sefaria-Project/reader-next/`)

| Fact | Where |
|---|---|
| The only panel kind is text: `PanelState = TextPanelState`. Panels have a stable `key` kept in history state. | `src/lib/workspace/types.ts` |
| `PanelHost` is a `switch (panel.kind)` with one case; its comment says other kinds plug in here. | `src/features/workspace/Workspace.tsx:113–129` |
| The URL is the state (`p{n}`, `w{n}`, `lang{n}`, `ven`/`vhe{n}`), at most 6 panels. | `src/lib/workspace/url.ts` |
| Workspace commands and `NavState` (`nav: scroll|stay|select|go`, `panel`, `ref`, `panelKeys`). | `src/lib/workspace/commands.ts` |
| "Open" from the sidebar: `openFromSidebar` closes the aside and opens a plain text panel next to the source. **No relationship is recorded.** | `src/features/reader/TextPanel.tsx:358–371` |
| Scroll engine: per-frame focus on `[role="group"][data-ref]`, `onFocus` per segment, `onSettled` after 100 ms. `restorePosition` and `scrollToSegment` move a panel without jank and without that panel pushing its own URL change. | `src/features/reader/use-reading-scroll.ts` |
| Reader state API: `getSnapshot`, `applySnapshot`, `subscribe`, `onLocalInput`, `applying`. The apply window plus a settle tail stops applied changes being reported back. | `src/lib/reader-state/core/api.ts`, `core/types.ts`, `docs/READER_STATE_API.md` |
| Scroll slice: `sefaria.scroll` = `{[panelKey]: {ref, offset}}`. | `src/lib/reader-state/sefaria/slices/scroll.ts` |
| A postMessage transport exists (origin allowlist, source check, channel tag). Used only in tests. | `src/lib/reader-state/core/transports/post-message.ts` |
| Link data per section: `fetchSectionLinks` (`/api/links/<section>?with_text=0&with_sheet_links=1`), each link has `anchorRef`, `anchorRefExpanded[]`, `sourceRef`, `category`, `collectiveTitle`. `linksForRefs` filters by segment. | `src/lib/connections/queries.ts`, `links.ts` |
| Structural commentary-to-base mapping (`commentaryToBase`, uses `base_text_mapping`). | `src/lib/text/commentary.ts:44–59` |
| There is no reverse index from a commentary segment to its base segment. | not found |
| No iframe, no sandbox, no CSP anywhere. | not found |
| SurfaceHost contract is 1.1 on `origin/reader-next`; 1.2 (`ui.chrome`) is open as Sefaria-Project#4148. The contract mirrors `PanelState`. Rule: a minor version adds optional members only. | `contract/surface-host.v1.ts` |
| Labs flags: `PUBLIC_LABS`, remote config `feature.reader.labs.<name>`. | `src/lib/labs.ts` |
| The findings sidebar row (a lazy call to another service, behind a lab) is the pattern to copy for assets. Open as Sefaria-Project#4159. | branch `claude/reader-next-findings` |

### Sefaria Social (`sefaria-social`)

| Fact | Where |
|---|---|
| The real recording asset is the `session_recordings` row; files live under `recordings/<id>/…` through the `ObjectStore` interface. Only a filesystem implementation exists; there is no bucket adapter yet. | `app/src/server/db/schema.ts:155–222`, `server/services/object-store.ts` |
| Unused older tables `shiurim` (has `visibility` and a single `ref`) and `shiur_recordings`. | `schema.ts:54–92` |
| Manifest v1 for a processed recording (files with key, type, bytes, sha256; chapters; transcript). | `server/jobs/process-asset.ts:36–58` |
| Public asset routes `GET /api/v1/assets/{id}` and children already exist **for recordings** (spec 051). The new asset routes must not collide; see section 6. | `recordings.ts` |
| `profiles` has id, kind, userId, name, bio. No verified flag. | `schema.ts:284` |
| `posts.embedKind` is one of room, broadcast, recording, enforced by a check constraint. | `schema.ts:333–356` |
| Identity: Django issues an RS256 token at `POST /api/social/token`; Social verifies it against the JWKS. Claims: `sub` (auth user id), `name`, `picture`, `staff`. | `server/auth/verify.ts`, `identity.ts` |
| Replay drives the reader with `applySnapshot(s, {origin: "playback", persist: false})`. | `replay/player.ts` |
| Security rule: only first-party, hash-checked surfaces load in the reader page. Third-party code in the page is ruled out. | `docs/runbooks/security.md` |
| The factory: every feature needs a spec that Akiva approves (`factory approve`); latest spec is 086, latest decision 0080. Spec changes go in their own PR. | `specs/`, `docs/decisions/` |

### MCP and chat service (`ai-chatbot`)

| Fact | Where |
|---|---|
| Three endpoints on `chat.sefaria.org`: `/mcp` (public), `/mcp/user` (OAuth, sheet tools), `/mcp/admin`. | `server/mcp_server/app.py` |
| One tool table feeds every surface; each tool has a `surfaces` marker. | `server/chat/V2/agent/tool_schemas.py` |
| A user tool reads the Sefaria user id from the access token and mints a 5-minute token (audience `mcp`) that Sefaria accepts only on listed routes. | `server/mcp_server/tool.py:121–153`, `server/mcp_auth/sefaria_tokens.py` |
| Skills served from the MCP (Skills extension), a `save_finding` tool and the findings store are built but **not merged**: ai-chatbot#336, branch `claude/jolly-heisenberg-sd54an`. Design: `docs/plans/2026-11-25-skills-store.md` on that branch. | that branch |
| `/mcp` and `/mcp/user` send no server instructions today. | `app.py` |

### Django (`Sefaria-Project`)

| Fact | Where |
|---|---|
| `SessionIDAuthMiddleware` accepts `mcp` tokens only on `MCP_ROUTES` (sheet routes). | `sefaria/system/middleware.py:440` |
| The Social identity token endpoint merged into the `reader-next` branch (Sefaria-Project#4121), **not into master**. | #4121 |
| `Ref.expand_refs` turns ranges into segment lists; sheets store the result as `expandedRefs`. | `sefaria/sheets.py` |

## 4. Architecture

### 4.1 The link (reader-next)

Add to the workspace model:

```ts
type LinkMode = "same" | "commentary" | "asset";
interface PanelLink {
  a: string;            // panel key (the stable key, not the position)
  b: string;
  mode: LinkMode;
  state: "linked" | "away";
}
// Workspace gains: links: PanelLink[]
```

- Links are keyed by panel **key**, so they survive reordering.
- Persist them in history state next to `panelKeys`. Also add a URL form so a shared link keeps the relationship; the URL design belongs to `docs/WORKSPACE.md` (it already plans a `layout=` parameter for things the old grammar cannot say). Old URLs must keep working.
- A link is part of the workspace, so it is recorded and replayed with everything else (D9).

### 4.2 The place bus

A small in-process bus, one per link:

```ts
interface Place { ref: string; segments: string[]; cause: "user" | "link" | "replay"; from: string /* panel key */ }
interface LinkAdapter {
  toPlace(local: PanelPosition): Place | null;       // my position as a base-text place
  goTo(place: Place): Promise<"moved" | "held" | "unmappable">;
}
```

Rules:

1. A panel publishes a place only when its **own user input** settles (the scroll engine's `onSettled`, or a navigation the user caused). A move caused by the bus publishes nothing. Reuse the pinned-scroll behaviour of `restorePosition`/`scrollToSegment` and the idea of the apply window; do not route this through `applySnapshot`.
2. The other side calls `goTo`. `held` (no comment on that segment, D3) and `moved` keep the link blue. `unmappable` turns it grey (P1).
3. During replay (`origin: "playback"`) places carry `cause: "replay"`, and nothing a linked panel does in response may be reported as local input.
4. Anchor to segments, never to scroll percentages.

### 4.3 Adapters

**`same`**: place is the panel's ref; `goTo` scrolls to the same segment.

**`commentary`**: the shared coordinate is the base text.

- Base to commentary: from the cached links of the base section, take links whose `anchorRefExpanded` includes the segment and whose source belongs to the commentary's index; go to the lowest `sourceRef`. None: `held`.
- Commentary to base: use `commentaryToBase` first; fall back to the link data for the base section.
- Crossing a section (Genesis 1 to Genesis 2) navigates the other panel with a replace navigation, then scrolls.
- Build a per-section two-way index once per fetched section; do not filter the whole link list on every scroll.

**`asset`**: section 5.

### 4.4 Auto-link rules (D1, D4)

When a panel is opened from another panel (sidebar "Open", a version or translation opened beside the text):

| Opened panel is | Link |
|---|---|
| The same index as the source panel | `same` |
| A commentary or Targum on the source panel's text (category from the link data, or `base_text_titles` on the index) | `commentary` |
| An asset opened from the sidebar or a shiur | `asset` |
| Anything else | none |

### 4.5 The link symbol (D2)

A link symbol in the gap between the two panels. Blue when linked, grey when away. Click: linked to away, away to linked (snap the other panel to the panel last touched). It is a button with an accessible name in both interface languages and a visible focus state; it must not be reported as reader input (`data-reader-state-ui`). On a phone there is one panel, so no symbol.

## 5. The asset protocol

### 5.1 The file

One self-contained HTML file. The manifest is inside it:

```html
<script type="application/json" id="sefaria-asset">
{
  "v": 1,
  "title": "The Seven Days",
  "description": "A scrolling story of creation, tied to Genesis 1.",
  "lang": "en",
  "refs": [
    { "ref": "Genesis 1:1-5",   "label": "Day one" },
    { "ref": "Genesis 1:6-8",   "label": "Day two" }
  ]
}
</script>
```

- `refs` is what the asset covers. It feeds the ref index and the sidebar. Sefaria validates and normalizes every ref on save; an invalid ref fails the save with a message that names the ref and says how to fix it.
- The server takes the manifest from the file. A caller cannot claim refs the file does not declare.

### 5.2 The connection

The asset runs in a sandboxed iframe with an opaque origin, so origin checks are not available. Use a private message channel:

1. The asset's shim posts `{type: "sefaria:ready", v: 1}` to `window.parent`.
2. The reader accepts it only if `event.source === iframe.contentWindow`, then answers with `{type: "sefaria:connect", v: 1}` and transfers one end of a `MessageChannel`. The target origin has to be `"*"` because the frame's origin is opaque; that is safe because the message holds no secret and the port is the capability.
3. Everything after that travels on the port.

### 5.3 Messages

| Direction | Message | Meaning |
|---|---|---|
| Reader to asset | `init {v, theme, interfaceLang, dir, context, place}` | First message on the port. `context` is `shiur`, `sidebar` or `panel`. |
| Reader to asset | `place {ref, segments, cause}` | The linked text panel settled here. `cause` is `user`, `link` or `replay`. |
| Asset to reader | `place {ref}` | The asset is now showing this; move the linked panel there. |
| Asset to reader | `open {ref}` | Take the linked panel to a different text. |

Reader-side rules:

- Canonicalize every incoming ref with the workspace's `canonicalize`; drop anything that fails.
- Rate limit (proposed 10 messages a second) and drop unknown message types.
- Ignore the asset's `place` while a replay is driving the reader, and for a short window after the reader sent it a `place` (the asset's own echo guard is not trusted).
- The asset can only move its linked panel. It gets no snapshot, no URL, no viewer data.

### 5.4 The shim

About 1 kB of script that Claude inlines from the skill. It exposes:

```js
SefariaLink.onPlace(function (place) { /* scroll my scene */ });
SefariaLink.setPlace("Genesis 1:6");   // only on the viewer's own scroll or click
SefariaLink.open("Rashi on Genesis 1:6:1");
```

- It suppresses `setPlace` calls made while handling an incoming place.
- Outside the reader (Claude's preview, a plain browser tab) there is no parent answer, so it does nothing and the asset works on its own.

## 6. Storage and API (Social)

### 6.1 Tables

Reshape the unused `shiurim` table into the parent (D5) and add the asset tables. Exact columns belong to the spec; this is the shape.

| Table | Columns that matter |
|---|---|
| `shiurim` | id, ownerUserId, title, visibility (`private`, `unlisted`, `public`), createdAt, updatedAt |
| `session_recordings` | gains a nullable `shiurId`. Existing rows keep working. Drop or migrate the unused `shiur_recordings`. |
| `assets` | id (UUID), ownerUserId, title, description, currentVersionId, publishedVersionId (nullable), sourceUrl (nullable, display only), hidden (staff takedown), createdAt, updatedAt |
| `asset_versions` | id, assetId, n (1, 2, 3…), sha256, storageKey, bytes, manifest (jsonb), createdAt. Immutable. |
| `asset_refs` | assetId, versionId, segmentRef (indexed), sectionRef (indexed), sourceRef (as declared), label. Written only for the published version. |
| `shiur_assets` | shiurId, assetId, versionId (the pinned version), position |
| `profiles` | gains `verified` (boolean), `verifiedAt`, `verifiedBy` |
| `posts` | `embedKind` gains `asset` (update the check constraint) |

- A recording pins the asset version it was given with (D8). A live shiur page shows the pinned version; the owner can move the pin.
- Deleting a user removes their assets and files, following the existing delete sweep.

### 6.2 Files

Use the existing `ObjectStore`: `assets/<assetId>/<sha256>.html`. A cloud bucket adapter is needed for production (it is already a known gap for recordings); do not build a second storage path.

### 6.3 API (`/api/v1`)

The recording routes already use `/api/v1/assets/{id}`. Pick a prefix that does not collide (proposed `/api/v1/claude-assets`, or rename in the spec) and write it into the surface map.

| Route | Who | Does |
|---|---|---|
| `POST /claude-assets` | signed in | Body: the HTML, optional `assetId` (new version of an existing asset), optional `sourceUrl`, optional `dryRun`. Validates, stores, returns the asset and its links. |
| `POST /claude-assets/import` | signed in | Body: `{url}`. Server fetches the file and runs the same path as above. See 6.4. |
| `GET /claude-assets/{id}` | anyone with the id, if not hidden | Metadata, versions, manifest. No user ids beyond the public profile. |
| `POST /claude-assets/{id}/publish` | owner **and** verified profile | Body: `{versionId}`. Writes `asset_refs`. |
| `POST /claude-assets/{id}/unpublish`, `DELETE /claude-assets/{id}` | owner | |
| `GET /claude-assets/ref/{ref}` | public, cacheable, CORS for the Sefaria origins | Published, not hidden assets on a section or segment. Shape modelled on the findings read API: one request per section, each asset lists its `anchorRefs`. |
| `GET /profiles/{id}/claude-assets` | public | Public assets of a profile. |
| `POST /shiurim/{id}/assets`, `DELETE …` | shiur owner | Attach or detach, with a pinned version. |

Validation on save, each failure returned as a message a model can act on:

- Size within the limit (P5).
- Exactly one manifest block, valid JSON, `v` known, at least one ref.
- Every ref valid in Sefaria; ranges expanded to segments (6.5).
- A daily limit per user (the findings store uses 20 a day).

### 6.4 Import from a URL (D11, P4)

- HTTPS only, public addresses only: resolve the host once, refuse private, loopback, link-local and cloud metadata ranges, and connect to that same resolved address (so a second DNS answer cannot swap in an internal one). Prefer no redirects; if they are allowed, run the same check on every hop.
- A short timeout, the size limit enforced while streaming, content type `text/html`.
- A `claude.ai` or `claudeusercontent.com` URL is refused with: use the Sefaria connector in Claude ("save this to Sefaria") or download the artifact and upload the file.
- The URL is stored as `sourceUrl`. It is never fetched again and never embedded.

### 6.5 Ref expansion

Social has no text library. It needs Sefaria to validate refs and expand ranges into segments. **Not verified:** which existing Sefaria endpoint does this in one call. The builder checks first; if none fits, add a small read-only Django endpoint over `Ref.expand_refs` (input: a list of refs; output: normalized ref, section ref and segment refs for each, or an error per ref).

### 6.6 Serving the content (security)

- Serve asset HTML from a **separate registrable domain** (P5), never from `sefaria.org` or the Social host.
- The reader's iframe: `sandbox="allow-scripts"` and nothing else. No same-origin, no forms, no popups, no top navigation.
- Send `Content-Security-Policy` with the `sandbox allow-scripts` directive too, so a direct visit to the URL is sandboxed as well, plus `frame-ancestors` limited to the Sefaria origins, and `X-Content-Type-Options: nosniff`.
- Two policies on the same file, chosen by the server from the context it is asked for (D7):

| Context | Policy |
|---|---|
| `shiur` | Open network (anything is viable), still sandboxed. |
| `sidebar` and public pages | `default-src 'none'`; inline script and style allowed; images from `data:` and `blob:`; no `connect-src`. If `ASSET_TRUSTED_CDNS_ENABLED` is on, add the hosts in `ASSET_TRUSTED_CDNS` to `script-src`, `style-src` and `font-src`. |

- The context must be something the server decides (a signed parameter or separate paths), not a query string a page can change.
- Staff takedown: `hidden` on the asset; removing a profile's verification hides its assets from the sidebar at once.

## 7. The MCP

### 7.1 Writing to Social as the user (D10)

1. `/mcp/user` already knows the Sefaria user and mints a 5-minute `mcp` token.
2. Django: add `POST /api/social/token` to `MCP_ROUTES`. When the request came in with an `mcp` token, the issued identity token carries a marker claim (proposed `via: "mcp"`).
3. Social: a token with that marker is accepted **only** on the asset write routes.
4. The MCP calls Social with that bearer token.

Also:

- A new OAuth scope (proposed `assets`) in `server/mcp_auth`, shown on the consent screen. Users who connected before will consent again.
- **Dependency:** the Social token endpoint is on the `reader-next` branch only (#4121), not master. The MCP path works only where that code is deployed.

### 7.2 Tool

`save_asset`, surface `mcp_user`.

| Input | Notes |
|---|---|
| `html` | The whole file, manifest included |
| `asset_id` | Optional: save a new version of an existing asset |
| `source_url` | Optional: the Claude artifact link |

It calls Social with `dryRun` first, so a refused save returns the reasons without storing anything. On success it returns the asset link, a reader link that opens the asset beside its first ref, and a note that publishing to the sidebar needs a verified profile. Not on the Library Assistant's surface.

### 7.3 Skill

A built-in skill, `sefaria-linked-asset`, in `server/skills_catalog/` (depends on ai-chatbot#336 merging).

- **A first-party kind.** The catalog assumes a method, an author authorization and a required findings section. This skill has none. Extend `catalog.yaml` and the validator with a system kind that skips those checks.
- **`SKILL.md` is short**, with the hard requirement first: any interactive asset about a Jewish text must declare its refs in the manifest and be linked both ways (react to `onPlace`, call `setPlace` on the viewer's own movement). Then: validate every ref with `validate_refs` before writing it; offer to save with `save_asset`; if the tool is absent, say saving needs the signed-in connector or a file upload.
- **`references/protocol.md`**: sections 5.1 to 5.4 of this plan.
- **`references/shim.js`**: the shim, to be inlined.
- **`references/examples.md`**: two or three complete worked examples (a scroll-driven story, a clickable map or timeline, a hop to another text with `open`).
- **Description** written for triggering: what it does, when to use it in the user's words, and when not to (not for plain text answers or source sheets).
- Add one line of server instructions on `/mcp` and `/mcp/user` pointing at the skill, for clients without the Skills extension.
- Pin the served skill list and the user tool list in tests, as the existing surface tests do.

## 8. Phases

Each phase ships behind a lab flag and is useful without the next.

### Phase 1: Linked text panels (reader-next only)

- `PanelLink` in the workspace, persistence, the place bus, `same` and `commentary` adapters, auto-link rules, the link symbol.
- Lab: `linked_panels`.
- Done when: Genesis 1 with Rashi opened as its own panel follow each other in both directions at segment level, across a chapter boundary, with no scroll jumps; a base segment without Rashi leaves Rashi where it was; two versions of the same text follow each other; navigating one panel to another book turns the symbol grey and a click relinks; back and forward keep the link; a Follow Me or recording session replays it. Measure jank with `scripts/jank-probe.mjs`.
- Confirm P1 with Akiva before building the break-away part.

### Phase 2: Asset panel and protocol (reader-next, no backend)

- Panel kind `asset`, `AssetPanel` with the sandboxed iframe, the handshake and messages of section 5, the `asset` adapter, the URL form.
- A dev-only way to load a local file, and one sample asset in the repo for tests.
- **Contract:** `PanelState` is mirrored in the SurfaceHost contract. Adding a union member is not an "optional member"; decide with Akiva whether that is a new major or whether surfaces are made to tolerate unknown kinds first. Sefaria-Project#4148 (1.2) is still open; sequence after it.
- Done when: the sample asset and a text panel drive each other; `open` hops the text panel; a replay drives the asset through the link alone (D9); the asset cannot reach the reader's cookies, storage or network (tests prove it).

### Phase 3: Storage, publishing and discovery (Social, then reader-next)

- Social specs (087 onward; Akiva approves each): shiur parent and asset tables; asset save, import and serve; verified profiles and publish; ref read API; profile listing; post embed kind; attach to a shiur.
- The sandbox domain and the bucket adapter (owner and infrastructure).
- reader-next: an "Assets (n)" row in the sidebar copying the findings row (#4159): lazy call, short timeout, any failure shows nothing. Lab: `assets`. Opening one opens an asset panel linked to the text.
- Done when: an uploaded asset gets a link; a verified author publishes and it appears on every segment it covers; an unverified author cannot publish; a hidden asset disappears; a recording replays with its pinned version after the author saves a newer one.

### Phase 4: MCP (ai-chatbot, Django)

- The token route and marker (Django), the scope and `save_asset` (MCP), the marker check (Social), the skill.
- Done when: in Claude with the signed-in connector, "make a linked asset for Genesis 1 and save it to Sefaria" produces an asset that opens in the reader and syncs; a file with a bad ref is refused with a message Claude then fixes; the token is refused on every non-asset Social route.

### Order and parallel work

Phase 1 has no dependencies and can start now. Phase 2 follows it. Phases 3 and 4 can be specified while 1 and 2 are built; Phase 4 needs Phase 3's save route.

## 9. Not verified, and risks

| Item | State |
|---|---|
| Fetching a Claude artifact by URL | Tested on 2026-11-27 with one **private** Claude Code artifact link: the response is an app shell with none of the content, which loads later into a per-artifact frame on `claudeusercontent.com`; the page forbids embedding by other sites. A publicly published chat artifact was **not** tested. |
| Details of the MCP Skills extension and FastMCP versions | Taken from `docs/plans/2026-11-25-skills-store.md`, not re-checked. |
| An existing Sefaria endpoint for ref expansion | Not checked (6.5). |
| Saving large files through the MCP | Claude re-emits the whole file as a tool argument. Slow and costly for big assets; upload is the fallback. Not measured. |
| ai-chatbot#336 (skills) and Sefaria-Project#4159 (findings row), #4148 (contract 1.2) | All open on 2026-11-27. The MCP skill depends on #336. |
| The Social token endpoint | On `reader-next`, not master. |
| Public assets are active code beside the text | Mitigations: sandbox, separate domain, closed network policy, verified authors only, staff takedown. Have the design reviewed for security before Phase 3 ships. |
| Commentary mapping where one comment covers several verses, or a commentary has no `base_text_mapping` | Expect edge cases; the link data fallback covers most. Test Rashi on Torah, a Talmud commentary and a Mishnah commentary. |

## 10. Working rules for the build session

- **reader-next:** work in the worktree `~/Sefaria/dev/Sefaria-Project-reader-next`, pull `origin/reader-next` first, run npm from `reader-next/`. Record every feature in the feature atlas (`docs/features/features.json`) and tag tests with `// @feature ID`. Update `docs/WORKSPACE.md` and `docs/READER_STATE_API.md` with the link model and the asset protocol. Opted-in readers must never land in the legacy client.
- **Social:** no code without a spec Akiva approved. Spec changes go in their own PR. Follow the factory gotchas in the repo's `CLAUDE.md`.
- **ai-chatbot:** adding a tool changes pinned surface tests; update them deliberately. Nothing new goes on the Library Assistant's surface.
- **Django:** `MCP_ROUTES` is a security boundary; add one route and test that the token still fails everywhere else.
- Do not merge or deploy without Akiva's say. Ask him the open items in section 2 as each phase reaches them.

## Build status (2026-11-27, overnight build; nothing merged or deployed)

| Phase | Where | State |
|---|---|---|
| 1 Linked text panels | Sefaria-Project#4168 (`feat/reader-linked-panels`, base `reader-next`) | Built, tested, draft |
| 2 Asset panel + protocol | same PR | Built, tested, draft |
| 3 Reader sidebar row | same PR | Built against Social spec 062's shape (Social mocked in e2e) |
| 3 Social storage/API | Sefaria/sefaria-social#42 (specs 060–064) and #43 (code, stacked) | Built; CI green except spec-gate, which waits for `factory approve` of 060–064; choices in Social decision 0015 (proposed) |
| 4 Django ref expansion + token route | Sefaria-Project#4167 (`feat/linked-assets-api`, base `reader-next`) | Built, draft |
| 4 MCP scope, `save_asset`, skill | Sefaria/ai-chatbot#340 (stacked on #336) | Built, draft |

Build notes:
- Reader address forms as built: `link=<follower>-<leader>[~]`; asset panel `a<n>=<asset>` (`sample:<name>`, `local:<key>`, `<uuid>[@<versionId>]`).
- One shim: the MCP skill's `references/shim.js` (tested in Node) is the reference; the reader's `src/lib/assets/shim.ts` and the sample carry the same text.
- Social routes as built use `/api/v1/claude-assets`; the ref read returns `{ref, assets:[{id,title,description,author{name,profileId,verified},anchorRefs,refs,versionId,contentUrl}]}`.

## 11. Kickoff prompt

> Read `LINKED_PANELS_AND_ASSETS_PLAN.md` at the root of Sefaria-Project. Build Phase 1 (linked text panels) in the reader-next worktree, behind the `linked_panels` lab. Before the break-away behaviour, ask Akiva to confirm proposal P1. Verify every "what exists" claim in section 3 against `origin/reader-next` before relying on it, and correct the plan where the code disagrees. Stop after Phase 1 with a demo link and a list of what you changed in the plan.
