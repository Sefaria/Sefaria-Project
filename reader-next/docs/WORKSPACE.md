# Workspace, panels and side panels

How the reader arranges what is on screen: one or more **panels** side by side (the old "multi-panel" reader),
each of which can have **side panels** (the connections sidebar and its relatives). The arrangement
reproduces the old reader exactly today and is built so it can change later without a rewrite: dragging panels
into a new order, stacking one panel above another, or opening two side panels one above the other.

Atlas: SHL-028–SHL-049, SHL-061, SHL-063–SHL-066, RTE-044.

## Two decisions

### 1. A side panel belongs to the panel that opened it

The old reader kept the sidebar as just another entry in the flat `panels` array, next to its text. Everything
it showed depended on the text panel beside it — which verse is selected, which versions, which filter — so the
shell copied that state across when it opened (`openTextListAt`), re-pointed it when the highlight moved
(`setTextListHighlight`), cleared the parent's highlight when it closed, and closed it when its parent closed
(`closePanel` cascade). Several old bugs live in that copying (SHL-004, SHL-066).

Here a side panel is part of its panel's state:

```ts
interface PanelState {
  id: PanelId;
  kind: "text" | …;             // what the panel is (registry, below)
  asides: AsideState[];         // its side panels, in order
  asideLayout?: LayoutNode<AsideId>; // how they are arranged (default: one column)
  …kind-specific fields         // text: ref, versions, lang, aliyot
}
interface AsideState { id: AsideId; kind: "connections" | …; view: string /* `with` grammar */; lang?: "en" | "he" }
```

The side panel reads the selection, versions and settings from its panel directly. It cannot outlive it,
point at the wrong verse, or need to be told that its panel changed.

### 2. One layout tree, used at two levels

```ts
type LayoutNode<Id> =
  | { type: 'leaf'; id: Id }
  | { type: 'split'; direction: 'row' | 'column'; children: LayoutNode<Id>[]; sizes?: number[] };
```

- The **workspace** arranges panels: `Workspace = { panels: Record<PanelId, PanelState>; layout: LayoutNode<PanelId> }`.
  The old reader is always a single `row`. Dragging a panel to a new position is a leaf move; putting one panel
  above another wraps two leaves in a `column` split.
- **Inside a panel** the same tree arranges its main view and its side panels. Desktop: `row[main, aside]`.
  Phone: `column[main, aside]` (the old "TextAndConnections" mode is just this). Two side panels stacked:
  `row[main, column[aside1, aside2]]`.

`sizes` are fractions. When absent, a **sizing policy** fills them; `legacySizes` reproduces the old rules
(68/32 for text + sidebar, 37/26/37 and 37/37/26 for three, even split otherwise; SHL-039). Each panel has a
minimum width (360px, the old `MIN_PANEL_WIDTH`). Past that the row scrolls sideways, as the old `panelCap`
overflow did — handled entirely in CSS, so it also works in the server-rendered page.

## Pure operations

`src/lib/layout/tree.ts` (generic) and `src/lib/workspace/ops.ts` are pure functions with unit tests. Nothing
in them knows about React, the router or the DOM.

| Operation                         | Old reader                                           | Here                                                                |
| --------------------------------- | ---------------------------------------------------- | ------------------------------------------------------------------- |
| open a text, replacing everything | `openPanel` (SHL-043)                                | `openOnly(ws, panel)`                                               |
| open a panel after another        | `openPanelAt(n)` (SHL-044)                           | `openAfter(ws, id, panel)`                                          |
| replace a panel                   | `replacePanel`                                       | `replace(ws, id, panel)`                                            |
| close a panel (last one → home)   | `closePanel` + cascade (SHL-048)                     | `close(ws, id)` — asides go with it                                 |
| open / change / close the sidebar | `openTextListAt`, `setConnectionsMode`, `closePanel` | `openAside`, `updateAside`, `closeAside`                            |
| move a panel (future: drag)       | —                                                    | `move(ws, id, targetId, "before" \| "after" \| "above" \| "below")` |

Operations are what the UI calls. A panel never knows its position: it gets its own state and callbacks scoped
to itself through `PanelContext`.

## The URL is still the state

`src/lib/workspace/url.ts` encodes a workspace to the old URL grammar and back, so every old link opens the same
view and every new link works on the old site:

```
/Genesis.1.3?lang=en&with=Rashi&p2=Exodus.1&lang2=en&p3=Leviticus.1.3&w3=all&vhe3=hebrew|Miqra_according_to_the_Masorah
└ panel 1 ┘ └ its aside ┘ └─ panel 2 ─┘          └─ panel 3, its aside, its versions ─┘
```

- Panel _n_ ≥ 2: `p{n}` (ref), `w{n}` (its aside), `lang{n}`, `aliyot{n}`, `ven{n}`, `vhe{n}`.
- Numbers follow sefaria.org's flat list exactly, a sidebar taking a slot of its own (decided 2026-10-06, `docs/DECISIONS.md`):
  `[A + sidebar, B]` writes B as `p3`, its sidebar's language as `lang2`. Its own server stops reading at the first missing `p<n>`
  (atlas SHL-066); reading here accepts the gaps. (This section said "sequential" until 2026-10-29; the codec never was.)
- Only a single row of panels with at most one aside each has an old-style URL. Arrangements the old reader
  could not show (stacks, two asides) will add a `layout=` parameter when they are built; the decoder ignores
  parameters it does not know, and old links never contain it.

Scroll tracking replaces history (nothing moves); selecting a verse and opening/closing a panel push. The
history entry's state says which panel caused it (`{ nav: "scroll" | "select", panel, ref }`), so only that
panel reacts; other panels keep their columns and scroll positions.

## Linked panels

Two panels can follow each other segment by segment (atlas SHL-090–092; lab `linked_panels`; plan
`LINKED_PANELS_AND_ASSETS_PLAN.md` at the Sefaria-Project root, decisions D1–D4 and P1–P3).

- **State.** The panel opened from another one holds the link: `PanelState.link = { to, away? }`. Ops renumber `to` with the
  panels; `close`/`replace` of either side ends the link; `openOnly` drops all links (`src/lib/workspace/ops.ts`).
- **Address.** `link=<follower>-<leader>` (`~` when paused), comma-separated, written after sefaria.org's own parameters and
  before `ctx`. Panels are counted by their place in the row, not by the `p<n>` numbers (which skip sidebar slots). An address
  without links is byte-for-byte the old one.
- **What can be linked** (`src/lib/text/link-map.ts`): the same text (two versions or translations); a commentary or targum and its
  base text (index `dependence` Commentary/Targum, one `base_text_titles`, a `base_text_mapping`). Nothing else auto-links.
- **Runtime** (`src/features/workspace/links.tsx`, `PanelLinksProvider` inside `WorkspaceNavProvider`). Each text panel registers
  an endpoint (its book, its current segment, a way to scroll to a segment without that counting as reading). The panel tells the
  bus when the *reader* moved it: `onSettled`, a chosen verse, or a `go` navigation the reader made inside it. The bus maps the
  place and moves the other panel: scrolled when the segment is loaded (the address catches up with a `nav: "scroll"` replace),
  else sent there (`nav: "go"` replace). Navigations the bus makes carry `NavState.link`, so the moved panel never passes them on.
  The other panel's address update waits for the moved panel's own, so the two replaces never read the same old address.
- **Pausing.** The link symbol (`PanelLinkToggle`) on the dividing line pauses or resumes; a move the other side cannot map pauses
  the link. Resuming brings the other panel to the one the reader moved last, realigning books if they went apart.
- **Asset panels** (SHL-093/094): `PanelState` kind `"asset"`, written `a<n>=<asset>` in its slot; rendered by
  `features/assets/AssetPanel.tsx` in a `sandbox="allow-scripts"` frame. The asset talks over a MessagePort (protocol in
  `src/lib/assets/protocol.ts`, shim in `src/lib/assets/shim.ts`). The bus sends an asset every focus change of its text
  (`links.focused`, a replay's too) and treats the asset's own reports as the reader's movement (`links.moved`, `links.open`).
  Surfaces see text panels only (`src/lib/surfaces/workspace-view.ts`); closing a text closes its assets.
  An asset may also share its own state with a room (SHL-109): the `sefaria.assets` slice, see
  [ASSET_STATE_SYNC.md](./ASSET_STATE_SYNC.md).
- **Replay and Follow Me** need nothing extra: the link is in the address and every panel's place is in the `sefaria.scroll` slice,
  so a replay puts both panels back; nothing it applies is the reader's movement, so the bus stays quiet.

## Rendering

```
<Workspace>                         lays out ws.layout with <SplitView>, one <PanelHost> per leaf
  <PanelHost id>                    provides PanelContext; picks the kind's component from the registry
    <PanelFrame>                    lays out [main, ...asides] with the panel's aside layout
      <TextPanel/>                  main view (header + text column)
      <AsideHost id> → <ConnectionsAside/>
```

- `src/ui/SplitView` is the only layout primitive: a flex row or column with fractional sizes and a minimum
  size per child. Storybook covers rows, columns, nesting and overflow.
- Registries (`features/workspace/registry.ts`) map `kind` → component (+ URL codec piece and title). Sheets,
  menus, search and the compare panel become panel kinds; the lexicon, versions, sheets-with-ref, etc. are views
  of the connections aside today and can become their own aside kinds without touching the shell.

## Phone

The old reader shows one panel on phones and opens the sidebar inside it (TextAndConnections). Here the
workspace shows the first panel only below the single-panel breakpoint, and that panel's frame switches its
aside layout to a column. Same state, same URL, different policy.

**Assets on a phone** (SHL-096). The first asset panel is not hidden with the other panels: its cell is fixed to the bottom
54dvh, where the sidebar sheet comes up, so the text above keeps its place. When the first panel's sidebar is open too, both
share that area and `PhoneSheetTabs` (`src/features/workspace/PhoneSheet.tsx`) switches between them. The choice is
`Workspace.sheet` (`sheet=asset` in the address, read only when there is an asset panel, written after `link` and before
`ctx`); without it the sidebar is shown. Choosing another verse (`nav: "select"`) clears it, the switch itself replaces the
history entry (`nav: "stay"`), so Back closes the sidebar as before. The hidden one is `visibility: hidden`, never unmounted,
so the asset keeps its state and its channel. Wider screens ignore `sheet`.
