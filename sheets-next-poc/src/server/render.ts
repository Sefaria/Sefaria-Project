// Structured sheet -> HTML string. No DOM and no React: rich text is written straight from the editor's own schema
// (toDOM), so the page and the editor cannot drift apart. Only the outer blocks are drawn differently for readers.
import { Fragment, Node, type DOMOutputSpec, type Mark } from '@tiptap/pm/model';
import { schema } from '../shared/schema.ts';
import { eachDir } from '../shared/dir.ts';
import { esc, mediaInfo, refPath, type Dir } from '../shared/text.ts';
import type { Json, Sheet } from '../shared/types.ts';
import { colourOf } from './categories.ts';
import { LIBRARY } from './config.ts';

export const SITE = process.env.VOICES_URL ?? 'https://voices.sefaria.org';
const VOID = new Set(['br', 'hr', 'img']);
interface Ctx { dirs: Map<Node, Dir>; notes: number; people: Sheet['contributors']; images: number }

/** Writes a ProseMirror DOMOutputSpec as a string; `inner` fills the hole. */
function write(spec: DOMOutputSpec, inner: string, dir?: Dir): string {
  if (typeof spec === 'string') return esc(spec);
  const [tag, ...rest] = spec as unknown as [string, ...any[]];
  let attrs = '';
  const a = rest[0] && typeof rest[0] === 'object' && !Array.isArray(rest[0]) ? (rest.shift() as Record<string, unknown>) : {};
  for (const k in a) if (a[k] != null && k !== 'data-dir') attrs += ` ${k}="${esc(a[k])}"`;
  if (dir && !('dir' in a)) attrs += ` dir="${dir}"`;
  if (VOID.has(tag)) return `<${tag}${attrs}>`;
  return `<${tag}${attrs}>${rest.map((c) => (c === 0 ? inner : write(c, inner))).join('')}</${tag}>`;
}

function inline(f: Fragment, c: Ctx): string {
  let out = '', open: Mark[] = [];
  const close = (to: number) => { while (open.length > to) { const m = open.pop()!; out += shell(m)[1]; } };
  f.forEach((n) => {
    let same = 0;
    while (same < open.length && same < n.marks.length && open[same].eq(n.marks[same])) same++;
    close(same);
    for (const m of n.marks.slice(same)) { out += shell(m)[0]; open.push(m); }
    out += n.isText ? esc(n.text) : n.type.name === 'footnote' ? footnote(n, c) : block(n, c);
  });
  close(0);
  return out;
}
// esc() drops this character, so nothing an author saves can pass for the hole.
const HOLE = '\u0001';
const shell = (m: Mark) => write(m.type.spec.toDOM!(m, true) as DOMOutputSpec, HOLE).split(HOLE) as [string, string];

/** The note opens with the browser's own popover, so it needs no script and its text is in the page for search engines. */
function footnote(n: Node, c: Ctx) {
  const id = 'fn' + ++c.notes;
  return `<button type="button" class="fn" popovertarget="${id}" aria-label="Footnote ${esc(n.attrs.marker)}"><sup>${esc(n.attrs.marker)}</sup></button><span id="${id}" class="note" popover>${inline(n.content, c)}</span>`;
}

function block(n: Node, c: Ctx): string {
  const inner = n.isTextblock ? inline(n.content, c) : children(n, c);
  return write(n.type.spec.toDOM!(n) as DOMOutputSpec, inner, c.dirs.get(n));
}
const children = (n: Node, c: Ctx) => { let out = ''; n.forEach((k) => { out += block(k, c); }); return out; };

function source(n: Node, c: Ctx) {
  const a = n.attrs;
  const prefix = a.prefix ? `<sup class="prefix">${esc(a.prefix)}</sup>` : '';
  const cite = (text: string, before: string, lang: string) =>
    a.ref ? `<cite class="ref">${esc(before)}<a href="${esc(LIBRARY + refPath(a.ref))}" lang="${lang}">${esc(text)}</a></cite>` : '';
  let panes = '';
  n.forEach((p) => {
    const he = p.type.name === 'heText';
    panes += `<div class="pane ${he ? 'he' : 'en'}" lang="${he ? 'he' : 'en'}" dir="${he ? 'rtl' : 'ltr'}">${prefix}${he ? cite(a.heRef || a.ref, a.refPrefixHe ?? '', 'he') : cite(a.ref, a.refPrefixEn ?? '', 'en')}${children(p, c)}</div>`;
  });
  if (!n.childCount && a.ref) panes = `<div class="pane en">${cite(a.ref, a.refPrefixEn ?? '', 'en')}</div>`;
  return `${a.title ? `<h3 class="sourceTitle" dir="auto">${esc(a.title)}</h3>` : ''}<div class="panes${n.childCount === 2 ? ' two' : ''}${a.layout === 'sideBySide' ? ' side' : ''}">${panes}</div>`;
}

function media(n: Node, c: Ctx) {
  const { kind, url, height } = mediaInfo(n.attrs.src), u = esc(url);
  let cap = '';
  n.forEach((p) => { const he = p.type.name === 'heText'; cap += `<div class="pane ${he ? 'he' : 'en'}" lang="${he ? 'he' : 'en'}" dir="${he ? 'rtl' : 'ltr'}">${children(p, c)}</div>`; });
  const alt = esc((n.lastChild?.textContent || 'Image added by the sheet author').slice(0, 200));
  const body = kind === 'image' ? `<img src="${u}" alt="${alt}"${c.images++ ? ' loading="lazy"' : ''} decoding="async">`
    : kind === 'audio' ? `<audio src="${u}" controls preload="none"></audio>`
    : kind === 'video' ? `<div class="video"><iframe src="${u}" title="Video" loading="lazy" allow="fullscreen; encrypted-media" allowfullscreen></iframe></div>`
    : kind === 'unknown' ? '<p class="missing">This media can’t be shown.</p>'
    : `<iframe src="${u}" title="Audio player" height="${height}" loading="lazy" allow="encrypted-media"></iframe>`;
  return `<figure>${body}${cap ? `<figcaption>${cap}</figcaption>` : ''}</figure>`;
}

/** Parses and checks a stored document. Throws if it does not fit the schema. */
export function parseDoc(json: Json): Node {
  const d = Node.fromJSON(schema, json); d.check();
  // Anyone can save. The longest real citation is 178 characters, and a huge one would tie up the server.
  d.forEach(({ attrs: { ref } }) => { if (ref != null && (typeof ref !== 'string' || ref.length > 500)) throw new Error('That is not a citation'); });
  return d;
}

export function renderDoc(doc: Node, people: Sheet['contributors'] = {}): string {
  const c: Ctx = { dirs: new Map(), notes: 0, people, images: 0 };
  eachDir(doc, (n, d) => c.dirs.set(n, d));
  let out = '';
  doc.forEach((n) => {
    const a = n.attrs, type = n.type.name, dir = c.dirs.get(n);
    const cls = type === 'source' ? (a.ref ? 'source' : 'bitext') : type === 'media' ? 'media' : a.kind === 'comment' ? 'comment' : 'text';
    const person = people[a.addedBy];
    const by = person ? `<p class="addedBy">Added by: <a href="${esc(SITE + person.url)}">${esc(person.name)}</a></p>` : '';
    const body = type === 'source' ? source(n, c) : type === 'media' ? media(n, c) : (a.prefix ? `<sup class="prefix">${esc(a.prefix)}</sup>` : '') + children(n, c);
    out += `<section id="n${a.node}" class="block ${cls}${a.indent ? ' in' + Number(a.indent) : ''}"${dir ? ` dir="${dir}" lang="he"` : ''}${type === 'source' && a.ref ? ` style="--cat:${colourOf(a.ref)}"` : ''}>${body}${by}</section>\n`;
  });
  return out;
}
