// Legacy sheet -> structured sheet. Pure and deterministic: the same input always gives the same output, no network, no DOM.
// The bar is "what readers see today": markup that today's reader already strips is not carried over.
import { parseDocument } from 'htmlparser2';
import type { AnyNode, Element } from 'domhandler';
import type { Json, Sheet } from './types.ts';
import { mediaInfo, safeColor, safeHref } from './text.ts';

type Marks = NonNullable<Json['marks']>;
interface Ctx { marks: Marks; align: string | null; paste: boolean; pre: boolean }

const BLOCK = new Set(['p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'ul', 'ol', 'nl', 'li', 'table', 'caption', 'thead', 'tbody', 'tfoot', 'tr', 'td', 'th', 'pre', 'hr']);
const DROP = new Set(['script', 'style', 'textarea', 'noscript', 'title', 'head', 'iframe']);
const TAG_MARK: Record<string, string> = { b: 'bold', strong: 'bold', i: 'italic', em: 'italic', u: 'underline', strike: 'strike', sup: 'superscript', small: 'small', big: 'big' };

const isEl = (n: AnyNode): n is Element => 'name' in n && 'attribs' in n;
const kids = (n: AnyNode): AnyNode[] => ('children' in n ? (n.children as AnyNode[]) : []);
const holdsBlock = (n: AnyNode): boolean => kids(n).some((c) => isEl(c) && (BLOCK.has(c.name) || holdsBlock(c)));
export const plain = (n: AnyNode): string => (n.type === 'text' ? (n as any).data : isEl(n) && n.name === 'br' ? '\n' : isEl(n) && DROP.has(n.name) ? '' : kids(n).map(plain).join(''));
const spaces = (s: string) => s.replace(/[\s\u00a0]+/g, ' ');
/** Text of an HTML string on one line: used for titles and other plain fields. */
export const plainText = (html: unknown) => (typeof html === 'string' ? spaces(plain(parseDocument(html) as any)).trim() : '');
/** The same, keeping line breaks. */
const plainLines = (html: unknown) => (typeof html !== 'string' ? '' : plain(parseDocument(html.replace(/<\/(p|div)>\s*(?=<)/gi, '<br>')) as any).replace(/[ \t\u00a0]+/g, ' ').replace(/ ?\n ?/g, '\n').replace(/\n{3,}/g, '\n\n').trim());

function styles(el: Element) {
  const out: Record<string, string> = {};
  for (const d of (el.attribs.style ?? '').split(';')) { const i = d.indexOf(':'); if (i > 0) out[d.slice(0, i).trim().toLowerCase()] = d.slice(i + 1).trim(); }
  return out;
}
const withMark = (marks: Marks, type: string, attrs?: Record<string, any>): Marks => [...marks.filter((m) => m.type !== type), attrs ? { type, attrs } : { type }];

/** Marks an element adds. Colours come from span/p/div only, as in today's sanitiser. */
function marksOf(el: Element, c: Ctx): Marks {
  let marks = c.marks;
  const t = el.name, st = styles(el);
  // Google Docs wraps everything it copies in <b style="font-weight:normal">.
  if (TAG_MARK[t] && !(t === 'b' && /^(normal|400)$/.test(st['font-weight'] ?? ''))) marks = withMark(marks, TAG_MARK[t]);
  if (t === 'a') {
    const href = safeHref(el.attribs.href), name = el.attribs.name || null, dataRef = el.attribs['data-ref'] || null;
    if (href || name) marks = withMark(marks, 'link', { href, name, dataRef });
  }
  if (t === 'span' || t === 'p' || t === 'div') {
    const col = safeColor(st.color), bg = safeColor(st['background-color']);
    // Word and Google Docs put black text on white explicitly; keeping it would break dark mode for no gain.
    if (col && !(c.paste && /^(#000|#000000|rgb\(0,\s*0,\s*0\))$/i.test(col))) marks = withMark(marks, 'textColor', { color: col });
    if (bg && !/^(#fff|#ffffff|rgb\(\s*255\s*,\s*255\s*,\s*255\s*\))$/i.test(bg)) marks = withMark(marks, 'highlight', { color: bg });
  }
  if (c.paste) {
    if (/^(bold|[6-9]00)$/.test(st['font-weight'] ?? '')) marks = withMark(marks, 'bold');
    if (st['font-style'] === 'italic') marks = withMark(marks, 'italic');
    if (/underline/.test(st['text-decoration'] ?? '') && t !== 'a') marks = withMark(marks, 'underline');
    if (/line-through/.test(st['text-decoration'] ?? '') || t === 's' || t === 'del') marks = withMark(marks, 'strike');
    if (st['vertical-align'] === 'super') marks = withMark(marks, 'superscript');
  }
  return marks;
}
const alignOf = (el: Element, inherited: string | null) => (/^(p|div|span|h[1-6])$/.test(el.name) && /^(left|right|center)$/.exec(styles(el)['text-align'] ?? '')?.[0]) || inherited;

/** Collapses whitespace the way a browser does, across the whole run, and drops the one trailing <br> a browser hides. */
function tidy(inline: Json[], pre: boolean): Json[] {
  const out: Json[] = [];
  let atStart = true;
  for (const n of inline) {
    if (n.type !== 'text') { if (n.type === 'hardBreak') trimEnd(out, pre); out.push(n); atStart = n.type === 'hardBreak'; continue; }
    let t = pre ? n.text! : spaces(n.text!);
    if (!pre && atStart) t = t.replace(/^ /, '');
    if (!t) continue;
    atStart = !pre && t.endsWith(' ');
    const last = out[out.length - 1];
    if (last?.type === 'text' && JSON.stringify(last.marks ?? []) === JSON.stringify(n.marks ?? [])) last.text += t;
    else out.push({ ...n, text: t });
  }
  trimEnd(out, pre);
  if (out[out.length - 1]?.type === 'hardBreak') out.pop();
  return out;
}
function trimEnd(out: Json[], pre: boolean) {
  const last = out[out.length - 1];
  if (pre || last?.type !== 'text') return;
  last.text = last.text!.replace(/ $/, '');
  if (!last.text) out.pop();
}

function inlineOf(nodes: AnyNode[], c: Ctx): Json[] {
  const out: Json[] = [];
  for (let i = 0; i < nodes.length; i++) {
    const n = nodes[i];
    if (n.type === 'text') { const text = (n as any).data as string; if (text) out.push({ type: 'text', text, ...(c.marks.length ? { marks: c.marks } : {}) }); continue; }
    if (!isEl(n) || DROP.has(n.name)) continue;
    if (n.name === 'br') { out.push({ type: 'hardBreak' }); continue; }
    // Library footnotes are a marker followed by the note itself.
    const next = nodes[i + 1];
    if (n.name === 'sup' && /\bfootnote-marker\b/.test(n.attribs.class ?? '') && next && isEl(next) && next.name === 'i' && /\bfootnote\b/.test(next.attribs.class ?? '')) {
      // A marker or note that is itself italic is shown so inside the note's own style; other marks survive.
      out.push({ type: 'footnote', attrs: { marker: spaces(plain(n)).trim() || '*' }, content: tidy(inlineOf(kids(next), { ...c, marks: [], pre: false }), false).filter((x) => x.type !== 'footnote').map((x) => (x.type === 'text' ? x : { type: 'text', text: ' ' })), ...(c.marks.length ? { marks: c.marks } : {}) });
      i++; continue;
    }
    out.push(...inlineOf(kids(n), { ...c, marks: marksOf(n, c) }));
  }
  return out;
}

const para = (content: Json[], align: string | null): Json => ({ type: 'paragraph', ...(align ? { attrs: { align } } : {}), ...(content.length ? { content } : {}) });
const orBlank = (blocks: Json[]) => (blocks.length ? blocks : [para([], null)]);

function blocksOf(nodes: AnyNode[], c: Ctx): Json[] {
  const out: Json[] = [];
  let run: AnyNode[] = [], strayList: Json | null = null;
  const flush = () => {
    const raw = inlineOf(run, c); run = [];
    const content = tidy(raw, false);
    if (content.length || raw.some((x) => x.type === 'hardBreak')) out.push(para(content, c.align));
  };
  for (const n of nodes) {
    if (!isEl(n) || (!BLOCK.has(n.name) && !holdsBlock(n))) { run.push(n); continue; }
    flush();
    const inner: Ctx = { ...c, marks: marksOf(n, c), align: alignOf(n, c.align) }, t = n.name, children = kids(n);
    if (t === 'hr') out.push({ type: 'horizontalRule' });
    else if (/^h[1-6]$/.test(t) && !holdsBlock(n)) { const content = tidy(inlineOf(children, inner), false); if (content.length) out.push({ type: 'heading', ...(inner.align ? { attrs: { align: inner.align } } : {}), content }); }
    else if (t === 'pre' && !holdsBlock(n)) { const content = tidy(inlineOf(children, { ...inner, pre: true }), true); if (content.length) out.push({ type: 'preformatted', content }); }
    else if (t === 'blockquote') { const b = blocksOf(children, inner); if (b.length) out.push({ type: 'blockquote', content: b }); }
    else if (t === 'ul' || t === 'ol' || t === 'nl') out.push(...list(n, inner));
    else if (t === 'li') {
      // An <li> with no list around it still shows a bullet in browsers.
      const item: Json = { type: 'listItem', content: orBlank(blocksOf(children, inner)) }, last = out[out.length - 1];
      if (last && last === strayList) last.content!.push(item); else out.push((strayList = { type: 'bulletList', content: [item] }));
    } else if (t === 'table') out.push(...table(n, inner));
    // Today's reader removes paragraphs with no text in them.
    else if (t === 'p' && !plain(n).trim()) continue;
    else out.push(...blocksOf(children, inner));
  }
  flush();
  return out;
}

function list(el: Element, c: Ctx): Json[] {
  const items: Json[] = [];
  for (const n of kids(el)) {
    if (isEl(n) && n.name === 'li') { items.push({ type: 'listItem', content: orBlank(blocksOf(kids(n), { ...c, marks: marksOf(n, c) })) }); continue; }
    // Text or a nested list sitting directly inside <ul> belongs to the item before it.
    const stray = blocksOf([n], c);
    if (!stray.length) continue;
    if (items.length) items[items.length - 1].content!.push(...stray); else items.push({ type: 'listItem', content: stray });
  }
  return items.length ? [{ type: el.name === 'ol' ? 'orderedList' : 'bulletList', content: items }] : [];
}

function table(el: Element, c: Ctx): Json[] {
  const rows: Json[] = [], before: Json[] = [];
  const walk = (nodes: AnyNode[]) => {
    for (const n of nodes) {
      if (isEl(n) && /^(thead|tbody|tfoot)$/.test(n.name)) walk(kids(n));
      else if (isEl(n) && n.name === 'tr') {
        const cells = kids(n).filter((x): x is Element => isEl(x) && (x.name === 'td' || x.name === 'th')).map((x): Json => {
          const colspan = Math.min(Math.max(parseInt(x.attribs.colspan) || 1, 1), 100);
          return { type: 'tableCell', attrs: { header: x.name === 'th', colspan }, content: orBlank(blocksOf(kids(x), { ...c, marks: marksOf(x, c) })) };
        });
        if (cells.length) rows.push({ type: 'tableRow', content: cells });
      } else before.push(...blocksOf(isEl(n) && n.name === 'caption' ? kids(n) : [n], c)); // browsers also move stray content above the table
    }
  };
  walk(kids(el));
  return rows.length ? [...before, { type: 'table', content: rows }] : before;
}

export function htmlToBlocks(html: unknown, opts: { paste?: boolean } = {}): Json[] {
  if (typeof html !== 'string') return [];
  return blocksOf(parseDocument(opts.paste ? wordLists(html) : html).children as AnyNode[], { marks: [], align: null, paste: !!opts.paste, pre: false });
}

/** Word copies lists as plain paragraphs carrying an mso-list style and a typed-out bullet. Rebuild real lists. */
function wordLists(html: string): string {
  html = html.replace(/^[\s\S]*<!--StartFragment-->|<!--EndFragment-->[\s\S]*$/g, '');
  if (!/mso-list/i.test(html)) return html;
  html = html.replace(/<!--\[if !supportLists\]-->([\s\S]*?)<!--\[endif\]-->|<!\[if !supportLists\]>([\s\S]*?)<!\[endif\]>/gi, (_, a, b) => `<bullet>${(a ?? b).replace(/<[^>]*>/g, '')}</bullet>`);
  let depth: string[] = [], out = '', at = 0;
  const close = (to: number) => { while (depth.length > to) out += `</li></${depth.pop()}>`; };
  for (const m of html.matchAll(/<p\b([^>]*mso-list:[^>]*?level(\d+)[^>]*)>([\s\S]*?)<\/p>/gi)) {
    const gap = html.slice(at, m.index); at = m.index! + m[0].length;
    if (gap.trim()) { close(0); out += gap; }
    const level = Number(m[2]), bullet = /<bullet>([\s\S]*?)<\/bullet>/.exec(m[3])?.[1].replace(/&nbsp;|\s/g, '') ?? '';
    if (depth.length >= level) { close(level); out += '</li><li>'; }
    else while (depth.length < level) { const tag = /^\(?[\dא-תa-z]{1,4}[.)]/i.test(bullet) ? 'ol' : 'ul'; depth.push(tag); out += `<${tag}><li>`; }
    out += m[3].replace(/<bullet>[\s\S]*?<\/bullet>/, '');
  }
  close(0);
  return out + html.slice(at);
}

// ---- Whole sheets
const HANDLED = new Set(['ref', 'heRef', 'text', 'comment', 'outsideText', 'outsideBiText', 'media', 'caption', 'node', 'title', 'options', 'addedBy', 'userLink']);
const OPTIONS = new Set(['indented', 'sourcePrefix', 'PrependRefWithHe', 'PrependRefWithEn', 'sourceLayout', 'sourceLanguage']);
const filled = (html: unknown) => { const t = plainText(html); return t !== '' && t !== '...'; };

export function convertBlock(src: any, node: number): Json | null {
  const o = src.options && typeof src.options === 'object' ? src.options : {};
  const legacy: Record<string, any> = {};
  for (const [k, v] of Object.entries(src)) if (!HANDLED.has(k) && v !== '' && v != null) legacy[k] = v;
  for (const [k, v] of Object.entries(o)) if (!OPTIONS.has(k) && v !== '' && v != null) (legacy.options ??= {})[k] = v;
  const attrs: Record<string, any> = { node };
  const set = (k: string, v: unknown) => { if (v !== '' && v != null && v !== 0) attrs[k] = v; };
  set('indent', Number(/^indented-([1-3])$/.exec(o.indented ?? '')?.[1] ?? 0));
  set('prefix', plainText(o.sourcePrefix));
  set('addedBy', src.addedBy);
  if (Object.keys(legacy).length) attrs.legacy = legacy;
  const pane = (type: string, html: unknown): Json[] => (filled(html) ? [{ type, content: orBlank(htmlToBlocks(html)) }] : []);

  // Same order of precedence as SheetContent.getSources.
  if ('ref' in src || 'outsideBiText' in src) {
    const isRef = 'ref' in src, text = (isRef ? src.text : src.outsideBiText) ?? {};
    if (isRef) { set('ref', src.ref); set('heRef', src.heRef); set('title', plainText(src.title)); set('refPrefixHe', o.PrependRefWithHe); set('refPrefixEn', o.PrependRefWithEn); }
    else if (src.title) attrs.legacy = { ...attrs.legacy, title: src.title };
    if (/^(sideBySide|stacked)$/.test(o.sourceLayout ?? '')) attrs.layout = o.sourceLayout;
    set('language', o.sourceLanguage);
    const content = [...pane('heText', text.he), ...pane('enText', text.en)];
    return { type: 'source', attrs, ...(content.length ? { content } : {}) };
  }
  for (const k of ['title', 'text', 'heRef'] as const) if (src[k]) attrs.legacy = { ...attrs.legacy, [k]: src[k] };
  if ('comment' in src || 'outsideText' in src) {
    if ('comment' in src) attrs.kind = 'comment';
    return { type: 'textBlock', attrs, content: orBlank(htmlToBlocks('comment' in src ? src.comment : src.outsideText)) };
  }
  if ('media' in src) {
    attrs.src = typeof src.media === 'string' ? mediaInfo(src.media).url || src.media : '';
    const content = [...pane('heText', src.caption?.he), ...pane('enText', src.caption?.en)];
    return { type: 'media', attrs, ...(content.length ? { content } : {}) };
  }
  return null; // a bare node number, which today's reader skips too
}

export function convertSheet(s: any): Sheet {
  const used = new Set<number>(), content: Json[] = [];
  const sources: any[] = (Array.isArray(s.sources) ? s.sources : []).filter((x: any) => x && typeof x === 'object');
  let next = Math.max(Number(s.nextNode) || 1, ...sources.map((x) => (Number.isInteger(x.node) ? x.node + 1 : 1)));
  for (const src of sources) {
    // The first block with a number keeps it, so existing links still land where they do now. Repeats and blanks get new ones.
    const node = Number.isInteger(src.node) && !used.has(src.node) ? src.node : next++;
    const block = convertBlock(src, node);
    if (block) { used.add(node); content.push(block); }
  }
  if (!content.length) content.push({ type: 'textBlock', attrs: { node: next++ }, content: [para([], null)] });
  // The credit arrives as a ready-made link: <a href='/profile/x'>Name</a>.
  const contributors: Sheet['contributors'] = {};
  for (const x of sources) if (x.addedBy && x.userLink) contributors[x.addedBy] = { name: plainText(x.userLink), url: /href=['"](\/[^'"]*)/.exec(x.userLink)?.[1] ?? '' };
  const collection = s.collections?.find?.((c: any) => c.slug === s.displayedCollection);
  return {
    schemaVersion: 2, id: s.id, revision: 1, title: plainText(plainText(s.title)) || 'Untitled', summary: plainLines(s.summary), status: s.status ?? 'unlisted', noindex: !!s.noindex,
    author: { id: s.owner ?? null, name: s.ownerName ?? '', url: s.ownerProfileUrl ?? '', image: s.ownerImageUrl ?? '' },
    contributors,
    topics: (Array.isArray(s.topics) ? s.topics : []).filter((t: any) => t?.slug).map((t: any) => ({ slug: t.slug, en: t.en ?? t.asTyped ?? t.slug, he: t.he ?? '' })),
    collection: collection ? { slug: collection.slug, name: collection.name } : null,
    dateCreated: s.dateCreated ?? null, datePublished: s.datePublished ?? null, dateModified: s.dateModified ?? null, nextNode: next, doc: { type: 'doc', content },
  };
}
