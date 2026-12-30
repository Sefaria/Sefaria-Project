/**
 * SurfaceHost contract, major version 1: what a surface loaded into the reader at runtime (the social app) exports, and the host
 * object the reader hands it. The canonical source; a surface's repository keeps a pinned copy of this file and of
 * `surface-manifest.v1.schema.json` with the reader commit they came from.
 *
 * Self-contained on purpose (no imports), so it can be copied as is. The reader types it mirrors — the reader state API
 * (src/lib/reader-state/core/types.ts) and the workspace commands (src/lib/workspace/commands.ts) — are checked against it at
 * compile time (src/lib/surfaces/contract-conformance.ts): when they drift, the reader's typecheck fails.
 *
 * Compatibility: a minor version adds optional members only; anything else is a new major. The surface checks
 * `host.contract.major` on mount. Everything a surface receives from outside (snapshots, `ctx` values, location state) is untrusted
 * and must be validated at run time before use.
 *
 * How the reader loads a surface (src/lib/surfaces/load.ts): it fetches the manifest (surface-manifest.v1.ts) from an allowlisted
 * origin, validates it, refuses a contract major it does not serve, links every listed file with its integrity hash, then imports
 * the entry module and reads its default export, which must be a {@link Surface}.
 */

export const SURFACE_HOST_CONTRACT = { major: 1, minor: 4 } as const;

export type Unmount = () => void;
export type Unsubscribe = () => void;

// ── What the surface bundle exports (the default export of its entry module) ─────────────────────────────────────────────

export interface Surface {
  id: "social";
  /** The SurfaceHost major version the surface was built for. */
  contract: 1;
  /**
   * The full-page view under /social/*. The element is empty and sized; the reader removes it after unmount. Since 1.1 the reader may
   * move the same element, still mounted, into a column beside a text (see {@link SurfaceHost.openBeside}): the element then changes
   * size, so the surface lays out by its own width (container queries), not the window's.
   */
  mountPage(el: HTMLElement, host: SurfaceHost): Unmount;
  /** Survives navigation (mini view, room link, follow bar). Rendered beside the reader's <main> on every page while the lab is on. */
  mountPersistent(el: HTMLElement, host: SurfaceHost): Unmount;
}

// ── What the reader hands it ──────────────────────────────────────────────────────────────────────────────────────────────

export interface SurfaceHost {
  contract: { major: 1; minor: number };
  location: {
    /**
     * The reader's full location. `state` is the surface's own history state for this entry (what it passed to `navigate`), not the
     * reader's: the reader keeps its own history-entry state apart, so neither can overwrite the other's keys.
     */
    get(): { pathname: string; search: string; hash: string; state: unknown };
    /** Fires after every change of the reader's location (push, replace, back/forward). */
    subscribe(cb: () => void): Unsubscribe;
  };
  /**
   * The only way to change the URL. `to` is a same-site path ("/social/r/abc", "/Genesis.1?lang=bi"); a page this reader renders is
   * a navigation in the app, a page Django serves is a full page load, anything else (another origin, a scheme) is refused and
   * reported.
   */
  navigate(to: string, opts?: { replace?: boolean; state?: unknown }): void;
  /** For <a href>: the address to write for a same-site path on this host (a Django page on the site's origin). "#" for a refused one. */
  href(to: string): string;
  /**
   * Since 1.1 (optional: an older reader lacks it, and the surface falls back to `navigate`). Opens a reader address ("/Genesis.1.3")
   * beside the surface's page: the page moves, still mounted, into a column at the inline start and the text comes in beside it (on a
   * phone the text covers the page). It is a history entry: Back, or the reader's close control, returns to the page as it was. While
   * the text is open the page mount's `location` keeps reporting the surface page that opened it (the reader's address is the text's,
   * with the reserved `ctx=social.beside`); the persistent mount's `location` is the reader's. Calling it again while a text is open
   * swaps the text (a new entry). `to` is checked like `navigate`'s; anything that is not a reader address is refused and reported.
   */
  openBeside?(to: string): void;
  reader: {
    /** The reader state API (docs/READER_STATE_API.md); the same object as window.sefariaReaderState. */
    state: ReaderStateApi;
    /** The reader's workspace commands (docs/WORKSPACE.md): read the open panels, send them somewhere, build links. */
    commands: WorkspaceCommands;
    /** The reserved `ctx` URL parameter: the context the reader is in, or null. */
    context: {
      get(): string | null;
      subscribe(cb: () => void): Unsubscribe;
    };
    /**
     * Since 1.3 (optional: an older reader lacks it, and the surface draws nothing beside segments). Lets a surface draw small things
     * beside the reader's segments — a mark for each person reading there, say. The reader owns where and when: it places a slot of
     * its own beside each segment, sized so nothing in it can cover or move the text, and creates and removes the surface's element in
     * it as segments come and go (a scroll, another section, a panel). The surface owns what goes inside. Nothing in a slot is part of
     * the text: it is never selected or copied, and a click in it does not select the segment. Since 1.4 it may also offer `ranges`:
     * marks on the words of segments.
     */
    segments?: SegmentDecorations;
    /**
     * Since 1.4 (optional: an older reader lacks it). What the viewer has selected inside segment text, as positions. Read-only: the
     * surface never learns the selected words or the reader's markup.
     */
    selection?: SegmentSelectionApi;
  };
  viewer: {
    get(): { id: number; name: string; imageUrl?: string } | null;
    subscribe(cb: () => void): Unsubscribe;
    /** A short-lived identity token from Django (POST /api/social/token), cached in memory until shortly before it expires. Rejects when signed out. */
    identityToken(): Promise<string>;
    /** Opens the reader's sign-in page, returning to the current address afterwards. */
    requestSignIn(): void;
  };
  /**
   * The interface language and colour theme, read at access time. The reader pins its theme to "light" today (dark mode is behind its
   * own flag, sepia was dropped at launch), so `theme` is "light" until that changes.
   */
  ui: {
    interfaceLang: "english" | "hebrew";
    theme: "light" | "dark" | "sepia";
    subscribe(cb: () => void): Unsubscribe;
    /**
     * Since 1.2 (optional: an older reader lacks it, and the surface keeps clear of a fixed header instead). The CSS pixels at each
     * edge of the viewport that the reader's own chrome occupies now — the site header and sticky panel headers at the top, an open
     * side panel at the inline end — so a surface's floating UI (a call window) can stay clear of them. `inlineStart`/`inlineEnd`
     * follow the interface's direction. `subscribe` fires when the values change (a panel opens or closes, the window resizes, the
     * header scrolls away). Read-only; the surface never learns the reader's markup.
     */
    chrome?: { get(): ChromeInsets; subscribe(cb: () => void): Unsubscribe };
  };
  config: { apiOrigin: string; relayOrigin: string; environment: "local" | "staging" | "production" };
  /** Errors go to the reader's browser error reporting, events to its analytics; both tagged with the surface's version. */
  report(event: { kind: "error" | "event"; name: string; data?: Record<string, unknown> }): void;
}

/** Since 1.3: see `SurfaceHost.reader.segments`. */
export interface SegmentDecorations {
  /**
   * Opens a decoration layer. `id` names it: the surface's id, a dot, then a name (`social.presence`), at most 64 characters of
   * lower-case letters, digits, `.`, `-` and `_`. Opening a layer with an id that is open already closes the old one first. A bad id
   * or options give a layer that does nothing, and a report.
   */
  layer(id: string, opts: SegmentLayerOptions): SegmentLayer;
  /**
   * Since 1.4 (optional: an older reader lacks it, and the surface marks no words). Opens a layer of marks on the words of segments.
   * `id` as for `layer`, in a set of its own (a range layer and a decoration layer may share a name). Opening a range layer with an id
   * that is open already closes the old one first. A bad id gives a layer that does nothing, and a report.
   */
  ranges?(id: string): SegmentRangeLayer;
}

/** Since 1.3. */
export interface SegmentLayerOptions {
  /** Where beside the segment: `inline-end`, the gutter after the text, between it and the connections dot. */
  slot: "inline-end";
  /**
   * Called for each rendering of a decorated segment while it is on the page (the same ref in two panels is two calls). `el` is an
   * empty element the reader made, in the slot; render into it and return a cleanup. The cleanup runs before `el` is removed: when
   * the segment leaves the page, when its ref leaves the layer's set, and when the layer is disposed. A `mount` that throws is
   * reported and its element removed.
   */
  mount(el: HTMLElement, ref: string): Unmount;
}

/** Since 1.3. */
export interface SegmentLayer {
  /**
   * The segment refs that carry this layer now ("Genesis 12:3", as the reader writes a segment's ref); replaces the set before. A
   * ref the reader is not showing is kept and decorated when it comes on the page. At most 500 refs, each 1–200 characters without
   * control characters; anything else is left out and reported.
   */
  set(refs: readonly string[]): void;
  /** Removes the layer and every element it made (their cleanups run first). */
  dispose(): void;
}

/**
 * Since 1.4. A run of characters in one segment's text, in one version. No words: whoever holds the same text can find them.
 *
 * Positions are offsets in UTF-16 code units into the segment's plain text: the version's stored text with its markup, footnote
 * markers, footnotes and page marks removed, and nothing else changed. They do not depend on display settings: a reader that hides
 * vowels, cantillation or punctuation reports and draws the same positions as one that shows them. The reader moves an end outwards
 * where it would split a letter from its vowels or a surrogate pair.
 */
export interface SegmentRange {
  /** The segment's ref, as the reader writes it ("Genesis 12:3"); 1-200 characters without control characters. */
  ref: string;
  /** The language of the text the positions count over, as the reader knows it: "he", "en", "fr"… 1-16 letters, digits and `-`. */
  lang: string;
  /**
   * Names the exact plain text the positions count over: two readers give a segment the same key when they hold the same text for it,
   * and different keys when the texts differ. Opaque: 1-64 letters, digits, `.`, `-` and `_`. Compare it, never read it.
   */
  versionKey: string;
  /** 0 <= start < end <= the plain text's length (at most 100000). */
  start: number;
  end: number;
}

/** Since 1.4: see `SurfaceHost.reader.selection`. */
export interface SegmentSelectionApi {
  /**
   * The selection now: one part per segment and language it covers, in reading order (a bilingual segment's source, then its
   * translation), at most 50. Null when nothing is selected, when either end is outside segment text (the header, a side panel, an open
   * footnote, a search box, the surface's own UI), when the ends are in two panels, and when it covers more than 50 parts. A footnote
   * between the two ends is skipped. The same object while the answer is the same.
   */
  get(): readonly SegmentRange[] | null;
  /** Fires when `get()` answers differently, at most once a frame: often, while a selection is dragged. */
  subscribe(cb: () => void): Unsubscribe;
}

/** Since 1.4. */
export interface SegmentRangeMark extends SegmentRange {
  /** The mark's colour, `#rrggbb`. The reader draws a wash of that hue at a strength it chooses, so the text keeps its contrast in every theme. */
  tone: string;
}

/**
 * Since 1.4. How a mark is drawn now. "words": on exactly its words, in at least one place. "segment": its segment is on the page, but
 * nowhere can its words be marked (another language or version, positions past the text's end, or a browser that cannot mark words), so
 * the whole segment is marked lightly. "absent": its segment is not on the page. "refused": malformed or over the limit, left out.
 */
export type SegmentRangeStatus = "words" | "segment" | "absent" | "refused";

/** Since 1.4: see `SegmentDecorations.ranges`. */
export interface SegmentRangeLayer {
  /**
   * The marks this layer shows now; replaces the set before. For each place a mark's segment is on the page: where that place shows the
   * mark's `lang` and `versionKey`, exactly its words are marked; where it does not, the whole segment is marked lightly in the mark's
   * tone. Never other words. A mark whose segment is not on the page is kept, and drawn when it comes. Marks may overlap: every tone
   * is drawn. A mark is not text: it changes neither the viewer's selection, nor what copying gives, nor the layout. At most 400
   * marks; a malformed one is left out and reported.
   */
  set(marks: readonly SegmentRangeMark[]): void;
  /** How each mark of the last `set` is drawn now, in the order given. The same array while nothing changed. */
  status(): readonly SegmentRangeStatus[];
  /** Fires when `status()` answers differently (a scroll, another panel, a change of version). */
  subscribe(cb: () => void): Unsubscribe;
  /** Removes the layer and every mark it drew. */
  dispose(): void;
}

/** Since 1.2: see `SurfaceHost.ui.chrome`. */
export interface ChromeInsets {
  top: number;
  inlineStart: number;
  inlineEnd: number;
  bottom: number;
}

// ── The reader state API (mirrors src/lib/reader-state/core/types.ts) ──────────────────────────────────────────────────────

export type SliceId = string;
export interface SliceValue {
  v: number;
  value: unknown;
}
export interface ReaderSnapshot {
  v: 1;
  /** Same-site, relative: pathname + search in sefaria.org's grammar. Never carries `ctx`. */
  url: string;
  nav: unknown;
  slices: Record<SliceId, SliceValue>;
}
export interface SnapshotChange {
  url?: string;
  nav?: unknown;
  slices?: Record<SliceId, SliceValue | null>;
}
export interface SliceFilter {
  scope?: "moment" | "all";
  include?: SliceId[];
  exclude?: SliceId[];
}
export interface ApplyContext {
  origin: "playback" | "follow" | "external";
  persist: boolean;
  /** Set by the reader on the context it passes to each slice; callers leave it out. */
  signal?: AbortSignal;
}
/** Stable numeric codes: 100 ref unresolved, 101 version gone, 102 not permitted, 103 url refused, 200 slice unknown, 201 slice rejected, 202 slice failed, 300 anchor missing. */
export interface RestoreWarning {
  code: number;
  slice?: SliceId;
  detail?: string;
}
export interface ApplyResult {
  warnings: RestoreWarning[];
}
export interface ReaderStateApi {
  getSnapshot(filter?: SliceFilter): ReaderSnapshot;
  /** Restores what it can; never throws on a stale or foreign snapshot. Keeps the context (`ctx`) the reader is in. */
  applySnapshot(snapshot: ReaderSnapshot, ctx: ApplyContext): Promise<ApplyResult>;
  subscribe(onChange: (change: SnapshotChange, snapshot: ReaderSnapshot) => void, filter?: SliceFilter): Unsubscribe;
  onLocalInput(cb: () => void): Unsubscribe;
  readonly applying: boolean;
}

// ── The workspace commands (mirror src/lib/workspace/commands.ts and types.ts) ─────────────────────────────────────────────

export type LayoutNode<Id extends string = string> =
  | { type: "leaf"; id: Id }
  | { type: "split"; direction: "row" | "column"; children: LayoutNode<Id>[]; sizes?: number[] };
export type PanelId = `p${number}`;
export type AsideId = `${PanelId}a${number}`;
export interface AsideState {
  id: AsideId;
  kind: "connections";
  view: string;
  lang?: "en" | "he" | "bi";
  vside?: string;
  lookup?: string;
  sbsq?: string;
  entity?: { slug: string; text: string };
}
export interface TextPanelState {
  id: PanelId;
  key?: string;
  asides: AsideState[];
  asideLayout?: LayoutNode<AsideId>;
  kind: "text";
  ref: string;
  versions: { primary?: string; translation?: string };
  lang?: "bi" | "he" | "en";
  aliyot?: 0 | 1;
}
export type PanelState = TextPanelState;
export interface Workspace {
  panels: Record<PanelId, PanelState>;
  layout: LayoutNode<PanelId> | null;
  /** The reserved context; kept through every command. */
  ctx?: string;
}
export type NavKind = "scroll" | "stay" | "select" | "go";
export interface NavState {
  nav?: NavKind;
  panel?: PanelId;
  ref?: string;
  terms?: string[];
  panelKeys?: string[];
  canonical?: true;
}
export interface WorkspaceCommands {
  current: () => Workspace;
  go: (ws: Workspace, opts?: { replace?: boolean; state?: NavState }) => Promise<void>;
  href: (ws: Workspace) => string;
  canonicalize: () => Promise<boolean>;
}
