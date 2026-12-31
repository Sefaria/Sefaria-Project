/**
 * The table of contents of a book from the relational text model: the `toc` of `GET /api/tm/book/<title>` (Django
 * `text_model/api/book.py`; contract in docs/text-data-model/new-apis.md, "Book, catalog, names").
 *
 * The answer is the tree already resolved: every structure, every node with its titles, and for each content node the sections that
 * have text, each with its label in both languages and its ref. {@link tocStructuresFromTm} only lays it out as the same
 * {@link TocStructure} list the old index record is turned into (./model): which place is current, which headings are collapsed,
 * the Torah's portions beside its chapters. No address, daf number, skipped address or zoom level is derived here.
 *
 * @feature BOK-010 Schema node: collapsible complex sections
 * @feature BOK-011 Simple section grid (jagged array)
 * @feature BOK-012 Deep-nested text headings
 * @feature BOK-013 Zoomed-out TOC levels
 * @feature BOK-015 Alternate structure nodes (ArrayMap)
 * @feature BOK-016 Dictionary node letter browse
 * @feature BOK-017 Alternate structure tabs toggle
 * @feature BOK-018 Torah books: Chapters plus Torah Portions
 */
import { hebrewTerm, sectionLabel, type Bilingual } from "./labels";
import type { Current, TocItem, TocLink, TocStructure } from "./model";
import { refContains, zoomOutRef } from "./refs";

/** A link as the answer writes it: `[label, Hebrew label, ref]`. */
type TmLink = [en: string, he: string, ref: string];
/**
 * Consecutive plain numbers in place of their links (two or more): link j of the run is labelled `label + j` and its ref is
 * `base + (from + j)`. Only in grids inside a section and in the sections an alternate-structure node lists, where a book has thousands.
 */
type TmRun = [label: number, base: string, from: number, count: number];
/** The sections of a content node at one level: sections with their own level below while more than two levels remain, then a grid. */
type TmLevel = { sections: [index: number, en: string, he: string, below: TmLevel][] } | { links: (TmLink | TmRun)[] };

interface TmTitled {
  title: { en: string; he: string };
}
/** A heading with nodes below it. `ref` names the node (what the current place is compared with); `open` = never collapsed. */
interface TmGroup extends Partial<TmTitled> {
  t: "group";
  ref?: string;
  open?: boolean;
  nodes: TmNode[];
}
/** A content node (a jagged array). At the root of a structure it has no title; a node of another type has no `body`. */
interface TmJagged extends Partial<TmTitled> {
  t: "jagged";
  ref?: string;
  default?: boolean;
  open?: boolean;
  depth?: number;
  sectionNames?: string[];
  tocZoom?: number;
  body?: TmLevel;
}
/** A titled node one level deep: the title links straight to its text. */
interface TmTitleLink extends TmTitled {
  t: "link";
  ref: string;
}
/** A leaf of an alternate structure: `whole` is all of it, `ref` where it starts, `links` its sections when it lists them. */
interface TmMap extends TmTitled {
  t: "map";
  whole: string;
  ref: string;
  links?: (TmLink | TmRun)[];
}
/** A dictionary: its letters, each `[letter, ref]`. */
interface TmLetters extends Partial<TmTitled> {
  t: "letters";
  links: [letter: string, ref: string][];
}
export type TmNode = TmGroup | TmJagged | TmTitleLink | TmMap | TmLetters;

export interface TmStructure {
  /** "schema" or the name of an alternate structure. */
  key: string;
  root: TmNode;
  /** An alternate structure the index leaves out of its table of contents (sent only for the Torah's `Parasha`). */
  excluded?: boolean;
}
export interface TmToc {
  /** The structure shown first. */
  default: string;
  structures: TmStructure[];
}

interface Ctx {
  current: Current;
}

const bi = (t: { en?: string; he?: string } | undefined): Bilingual => ({ en: t?.en ?? "", he: t?.he || t?.en || "" });
const term = (en: string): Bilingual => ({ en, he: hebrewTerm(en) });

const isRun = (item: TmLink | TmRun): item is TmRun => typeof item[0] === "number";

/** The links of a list, runs written out. */
function linksOf(list: (TmLink | TmRun)[]): TmLink[] {
  const out: TmLink[] = [];
  for (const item of list) {
    if (!isRun(item)) out.push(item);
    else for (let j = 0; j < item[3]; j++) out.push([String(item[0] + j), sectionLabel(undefined, item[0] + j - 1).he, `${item[1]}${item[2] + j}`]);
  }
  return out;
}

function levelItem(level: TmLevel, remaining: number, names: string[], at: number, ctx: Ctx, id: string, currentSection: string | undefined): TocItem {
  if ("sections" in level) {
    const name = names[at];
    return {
      kind: "section",
      id,
      name: { en: "", he: "" },
      children: level.sections.map(([i, en, he, below]) => ({
        kind: "section",
        id: `${id}/${i}`,
        name: { en: `${name} ${en}`, he: `${hebrewTerm(name!)} ${he}` },
        children: [levelItem(below, remaining - 1, names, at + 1, ctx, `${id}/${i}`, currentSection)],
      })),
    };
  }
  const links: TocLink[] = linksOf(level.links).map(([en, he, ref]) => ({
    label: { en, he },
    ref,
    // a text one level deep: its section ref names the whole text
    current: ref === currentSection || ref === ctx.current.ref || (remaining > 1 && !!refContains(currentSection, ref)),
  }));
  return { kind: "links", id, links };
}

function jaggedItems(node: TmJagged, ctx: Ctx, id: string, header?: string, topLevel = false): TocItem[] {
  if (!node.body) return [];
  const depth = node.depth ?? 1;
  const names = node.sectionNames ?? [];
  if (node.tocZoom !== undefined) {
    const zoom = node.tocZoom - 1;
    const cur = ctx.current.sectionRef && zoom ? zoomOutRef(ctx.current.sectionRef, zoom) : ctx.current.sectionRef;
    return [levelItem(node.body, depth - zoom, names, 0, ctx, id, cur)];
  }
  const section = levelItem(node.body, depth, names, 0, ctx, id, ctx.current.sectionRef);
  if (section.kind === "links" && topLevel && (depth <= 2 || header)) section.heading = term(header ?? names[0] ?? "Chapters");
  return [section];
}

function mapItem(node: TmMap, ctx: Ctx, id: string, fixed: boolean): TocItem {
  const title = bi(node.title);
  if (node.links) {
    const links: TocLink[] = linksOf(node.links).map(([en, he, ref]) => ({
      label: { en, he },
      ref,
      current: ref === ctx.current.sectionRef || ref === ctx.current.ref || !!refContains(ref, ctx.current.ref),
    }));
    return { kind: "group", id, title, ref: node.ref, collapsible: !fixed, collapsed: false, children: [{ kind: "links", id: `${id}/links`, links }] };
  }
  const current = !!ctx.current.sectionRef && (node.whole === ctx.current.ref || !!refContains(node.whole, ctx.current.ref));
  return { kind: "link", id, title, ref: node.whole, current };
}

function lettersItem(node: TmLetters, ctx: Ctx, id: string): TocItem {
  const heading = node.title?.en ? bi(node.title) : { en: "Browse By Letter", he: 'לפי סדר הא"ב' };
  const rf = ctx.current.sectionRef;
  const currentLetter = rf ? rf.substring(0, rf.lastIndexOf(",") + 3) : undefined;
  return { kind: "letters", id, heading, links: node.links.map(([letter, ref]) => ({ label: { en: letter, he: letter }, ref, current: ref === currentLetter })) };
}

/** A heading is collapsed unless it holds the current place or is marked always open. */
const collapses = (node: TmGroup | TmJagged, ctx: Ctx): boolean => !refContains(node.ref, ctx.current.ref) && !node.open;

/** One level of a structure as items; `top` (the first level) and `fixed` (the Torah's portions) suppress collapsing. */
function items(root: TmNode, ctx: Ctx, id: string, opts: { top?: boolean; header?: string; fixed?: boolean }): TocItem[] {
  if (root.t !== "group") {
    // a structure that is one node
    if (root.t === "jagged") return jaggedItems(root, ctx, id, opts.header, opts.top);
    if (root.t === "map") return [mapItem(root, ctx, id, false)];
    if (root.t === "letters") return [lettersItem(root, ctx, id)];
    return [];
  }
  return root.nodes.map((node, i): TocItem => {
    const childId = `${id}/${i}`;
    const collapsed = opts.top || opts.fixed ? false : collapses(node as TmGroup, ctx);
    switch (node.t) {
      case "map":
        return mapItem(node, ctx, childId, !!opts.fixed);
      case "group":
        return { kind: "group", id: childId, title: bi(node.title), collapsible: !opts.fixed, collapsed, children: items(node, ctx, childId, {}) };
      case "letters":
        return lettersItem(node, ctx, childId);
      case "link":
        return { kind: "link", id: childId, title: bi(node.title), ref: node.ref, current: node.ref === ctx.current.sectionRef };
      case "jagged":
        return {
          kind: "group",
          id: childId,
          // a default node has no heading of its own: its grid sits at the level above
          title: node.default ? { en: "", he: "" } : bi(node.title),
          collapsible: !opts.fixed && !node.default,
          collapsed,
          children: jaggedItems(node, ctx, childId),
        };
    }
  });
}

const TORAH_BOOKS = ["Genesis", "Exodus", "Leviticus", "Numbers", "Deuteronomy"];

/** The structures a reader can switch between, the default one first: the same list `tocStructures` builds from an index record. */
export function tocStructuresFromTm(toc: TmToc, title: string, current: Current = {}): TocStructure[] {
  const ctx: Ctx = { current };
  const schema = toc.structures.find((s) => s.key === "schema");
  const parasha = toc.structures.find((s) => s.key === "Parasha");
  const torah = TORAH_BOOKS.includes(title) && !!parasha;
  const out: TocStructure[] = [];
  if (schema) {
    if (torah) {
      // Chapters and Torah portions side by side, no toggle
      out.push({
        key: "schema",
        label: term("Chapters"),
        items: [
          ...items(schema.root, ctx, "schema", { top: true, header: "Chapters" }),
          { kind: "group", id: "parasha", title: term("Torah Portions"), collapsible: false, collapsed: false, children: items(parasha!.root, ctx, "parasha", { top: true, fixed: true }) },
        ],
      });
    } else {
      const name = schema.root.t === "jagged" ? schema.root.sectionNames?.[0] : undefined;
      out.push({ key: "schema", label: term(name ?? "Contents"), items: items(schema.root, ctx, "schema", { top: true }) });
    }
  }
  for (const alt of toc.structures) {
    if (alt.key === "schema" || alt.excluded || (torah && alt.key === "Parasha")) continue;
    out.push({ key: alt.key, label: { en: alt.key, he: hebrewTerm(alt.key) }, items: items(alt.root, ctx, `alt:${alt.key}`, { top: true }) });
  }
  const sorted = [...out.filter((s) => s.key === toc.default), ...out.filter((s) => s.key !== toc.default)];
  // With a toggle, a grid headed with the name of its own tab drops the heading (the tab says it already)
  if (sorted.length > 1 && !torah) {
    const names = new Set(sorted.map((s) => s.label.en));
    for (const s of sorted) for (const item of s.items) if (item.kind === "links" && item.heading && names.has(item.heading.en)) delete item.heading;
  }
  return sorted;
}
