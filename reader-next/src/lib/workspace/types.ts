/**
 * What is open on screen: panels arranged by a layout tree, each owning its side panels (docs/WORKSPACE.md).
 *
 * @feature SHL-028 App-level reader state
 * @feature SHL-029 Panel state model
 */
import type { LayoutNode } from "~/lib/layout/tree";
import type { VersionSelection } from "~/lib/text/queries";

export type PanelId = `p${number}`;
export type AsideId = `${PanelId}a${number}`;

/** A side panel. Its data comes from the panel it belongs to; it only says which view it shows. */
export interface AsideState {
  id: AsideId;
  kind: "connections";
  /** The view, in the `with` grammar (lib/connections/url.ts): "all", "Rashi", "Sheets", "Commentary ConnectionsList"… */
  view: string;
  /** The side panel's own content language (old `lang2`); never bilingual (SHL-014). */
  lang?: "en" | "he" | "bi";
  /** The version a "Translation Open" / "Version Open" view previews, as "<title>|<language>" (old `vside`). */
  vside?: string;
  /** The words a "Lexicon" view looks up (old `lookup`): selected in the text. */
  lookup?: string;
  /** The query of a "SidebarSearch" view (old `sbsq`): search in this text. */
  sbsq?: string;
  /** A name clicked in the text, shown in the sidebar (old `namedEntity` + `namedEntityText`). */
  entity?: { slug: string; text: string };
}

interface PanelBase {
  id: PanelId;
  /**
   * Stable identity for React: ids follow position, so closing panel 1 would hand its component (scroll,
   * selection) to the panel that takes its place. The key survives every operation; it lives in history state, never in the URL.
   */
  key?: string;
  asides: AsideState[];
  /** How the side panels are arranged among themselves. Absent: one column, in order. */
  asideLayout?: LayoutNode<AsideId>;
  /** This panel follows another one, segment by segment, and the other follows it (docs/WORKSPACE.md, "Linked panels"). */
  link?: PanelLink;
}

/**
 * A link between two panels, kept on the panel that was opened from the other (the commentary opened beside its text). Both directions
 * follow: scrolling either moves the other. `away`: the link is kept but paused (the reader unlinked, or one side went somewhere the
 * other cannot follow); the link symbol turns grey and a click links them again.
 *
 * @feature SHL-090 Linked panels
 */
export interface PanelLink {
  /** The panel this one is linked to (ids follow position; operations renumber it with the panels). */
  to: PanelId;
  away?: true;
}

/** A text open at a ref (section, segment or range). */
export interface TextPanelState extends PanelBase {
  kind: "text";
  ref: string;
  versions: VersionSelection;
  /** Raw URL values, kept as written so links round-trip; settings resolution happens in the panel. */
  lang?: "bi" | "he" | "en";
  aliyot?: 0 | 1;
}

/**
 * An interactive page (a Claude asset) shown beside a text, in a sandboxed frame, following the text it is linked to and moving it
 * (LINKED_PANELS_AND_ASSETS_PLAN.md §5). `asset` names where its HTML comes from: `sample:<name>` (shipped with the reader),
 * `local:<key>` (a file the reader opened in this tab), or a stored asset's id (`<uuid>` or `<uuid>@<version>`).
 *
 * @feature SHL-093 Asset panel
 */
export interface AssetPanelState extends PanelBase {
  kind: "asset";
  asset: string;
}

export type PanelState = TextPanelState | AssetPanelState;
export type PanelKind = PanelState["kind"];

/** The panel's text ref, for a text panel. */
export const panelRef = (p: PanelState | undefined): string | undefined => (p?.kind === "text" ? p.ref : undefined);

export interface Workspace {
  panels: Record<PanelId, PanelState>;
  layout: LayoutNode<PanelId> | null;
  /**
   * The reserved context a surface put on the address (`ctx`, lib/reader/ctx.ts): not the reader's state, carried through every
   * operation and written back last so the reader's own rewrites (scroll, panels, canonicalize) keep it.
   */
  ctx?: string;
  /**
   * An experiment try-link not yet resolved (`exp`, lib/reader/reserved-params.ts, src/lib/experiments/param.ts): kept like `ctx` until
   * the reader has shown its confirmation sheet and removed it.
   */
  exp?: string;
  /**
   * Phone only: what the bottom of the screen shows while the first panel's sidebar and an asset panel are both open (written
   * `sheet=asset`). Absent: the sidebar (a tapped verse opens it there). `"asset"`: the asset, the sidebar kept behind it. On a wider
   * screen both are side by side and this changes nothing. (features/workspace/PhoneSheet.tsx)
   */
  sheet?: "asset";
}

export const EMPTY_WORKSPACE: Workspace = { panels: {}, layout: null };
