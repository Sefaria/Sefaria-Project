// Compares every converted sheet with what today's reader shows for the same data.
//   node scripts/verify.ts            sheets in data/legacy
//   node scripts/verify.ts --mongo    every public sheet in a local Mongo (parallel, read only)
// "Today" is reproduced from SheetContentSegments.jsx, with the site's own sanitiser settings (Util.cleanHTML).
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { isMainThread } from 'node:worker_threads';
import sanitizeHtml from 'sanitize-html';
import { parseDocument } from 'htmlparser2';
import type { AnyNode, Element } from 'domhandler';
import { convertSheet, plain } from '../src/shared/convert.ts';
import { SITE, parseDoc, renderDoc } from '../src/server/render.ts';
import { mediaInfo, refPath, safeColor } from '../src/shared/text.ts';
import { runPool, serve } from './pool.ts';

const TAGS = 'blockquote p a ul ol nl li b i strong em small big span strike hr br div table thead caption tbody tr th td pre sup u h1'.split(' ');
const RGB = /^rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)$/, HEX = /^#(0x)?[0-9a-f]+$/i;
const cleanHTML = (html: string) => sanitizeHtml(html.replace(/\u00a0|&nbsp;/g, ' ').replace(/(\n)+$/gm, ''), {
  allowedTags: TAGS, allowedAttributes: { a: ['href', 'name', 'target', 'class', 'data-ref'], p: ['style'], span: ['style'], div: ['style'], td: ['colspan'] },
  allowedStyles: { '*': { color: [HEX, RGB], 'background-color': [HEX, /^rgb(?!\(\s*255\s*,\s*255\s*,\s*255\s*\))\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*\)$/], 'text-align': [/^left$/, /^right$/, /^center$/] } },
  exclusiveFilter: (f) => f.tag === 'p' && !f.text.trim(),
});

/** What a reader can see: the letters in order, each with its formatting, plus counts of structure and the links. */
interface Seen { text: string; fmt: string[]; links: string[]; n: Record<string, number> }
const FMT: Record<string, string> = { b: 'b', strong: 'b', i: 'i', em: 'i', u: 'u', strike: 's', s: 's', sup: '^', small: '-', big: '+', h1: 'H', h2: 'H', th: '' };
const COUNT = ['li', 'table', 'tr', 'td', 'th', 'blockquote', 'hr', 'img', 'iframe', 'audio'];
const cells = (e: Element): string => e.children.map((c: any) => ('name' in c ? `<${c.name} ` + cells(c) : '')).join('');
const norm = (c: string) => safeColor(c) ?? c.trim();
function see(html: string): Seen {
  const out: Seen = { text: '', fmt: [], links: [], n: {} };
  const walk = (nodes: AnyNode[], f: Set<string>, colour: string) => {
    for (const x of nodes) {
      if (x.type === 'text') { const letters = (x as any).data.replace(/[\s\u00a0]+/g, ''); if (letters) { out.text += letters; const k = [...f].sort().join('') + (colour.match(/[ch]\(.*?\)?\);/g) ?? []).sort().join(''); for (let i = 0; i < letters.length; i++) out.fmt.push(k); } continue; }
      if (!('name' in x)) continue;
      const e = x as Element;
      if (COUNT.includes(e.name) && !(/^t(able|r)$/.test(e.name) && !/<t[dh]\b/.test(cells(e)))) { // a table with no cells shows nothing
        const k = /^t[dh]$/.test(e.name) ? 'cell' : e.name; out.n[k] = (out.n[k] ?? 0) + 1; }
      // Empty links are invisible, and a link split into adjacent pieces is still one link.
      if (e.name === 'a' && e.attribs.href && plain(e).trim() && out.links.at(-1) !== e.attribs.href.trim()) out.links.push(e.attribs.href.trim());
      // Notes are printed as a marker followed by italic text today.
      const g = new Set(f); if (FMT[e.name]) g.add(FMT[e.name]);
      if (/\bnote\b/.test(e.attribs.class ?? '')) g.add('i');
      let col = colour;
      for (const d of (e.attribs.style ?? '').split(';')) { const [k, v] = d.split(':'); if (k?.trim() === 'color') col = col.replace(/c\(.*?\)\)?;/, '') + `c(${norm(v)});`; else if (k?.trim() === 'background-color') col = col.replace(/h\(.*?\)\)?;/, '') + (/^(#fff|#ffffff)$/i.test(norm(v)) ? '' : `h(${norm(v)});`) }
      walk(e.children as AnyNode[], g, col);
    }
  };
  walk(parseDocument(html).children as AnyNode[], new Set(), '');
  return out;
}

const strip = (h: unknown) => (typeof h === 'string' ? (parseDocument(h.replace(/\u00a0/g, ' ')), see(h).text) : '');
const shown = (h: unknown) => { const t = strip(h); return t !== '' && t !== '...'; };
const esc = (s: unknown) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;');
/** The HTML of one block as today's reader builds it, minus wrappers. null = not shown at all. */
const legacyBlock = (s: any): string | null => { const h = legacyBody(s); return h !== null && s.addedBy && s.userLink ? h + `<div>Added by: ${cleanHTML(s.userLink).replace(/href="\//, `href="${SITE}/`)}</div>` : h; };
function legacyBody(s: any): string | null {
  const o = s.options ?? {}, sup = o.sourcePrefix ? `<sup>${esc(o.sourcePrefix)}</sup>` : '';
  if ('ref' in s) {
    const he = shown(s.text?.he), en = shown(s.text?.en);
    const p = (on: boolean, html: string, before: string, ref: string) => (on ? `${sup}${esc(before)}<a href="${refPath(s.ref)}">${esc(ref)}</a>${cleanHTML(html)}` : '');
    return (s.title ? `<div>${esc(strip(s.title))}</div>` : '') + p(he, s.text?.he, o.PrependRefWithHe ?? '', s.heRef) + p(en, s.text?.en, o.PrependRefWithEn ?? '', s.ref);
  }
  if ('comment' in s) return cleanHTML(String(s.comment ?? ''));
  if ('outsideText' in s) { const t = String(s.outsideText ?? ''); return t.startsWith('<h1>') ? t : sup + cleanHTML(t); }
  if ('outsideBiText' in s) return ['he', 'en'].map((l) => (shown(s.outsideBiText?.[l]) ? sup + cleanHTML(s.outsideBiText[l]) : '')).join('');
  if ('media' in s) { const { kind } = mediaInfo(s.media), c = s.caption ?? {}; return (kind === 'image' ? '<img>' : kind === 'audio' ? '<audio></audio>' : kind === 'unknown' ? '' : '<iframe></iframe>') + cleanHTML(c.he ?? '') + cleanHTML(c.en ?? ''); }
  return null;
}

type Tally = { sheets: number; blocks: number; exact: number; issues: Record<string, { n: number; eg: string[] }>; ms: number };
const empty = (): Tally => ({ sheets: 0, blocks: 0, exact: 0, issues: {}, ms: 0 });
function check(s: any, t: Tally) {
  t.sheets++;
  const flag = (k: string, eg: string) => { const i = (t.issues[k] ??= { n: 0, eg: [] }); i.n++; if (i.eg.length < 4) i.eg.push(eg.slice(0, 260)); };
  let html: string;
  try { const t0 = performance.now(); const v2 = convertSheet(s); if (JSON.stringify(convertSheet(structuredClone(s))) !== JSON.stringify(v2)) flag('NOT DETERMINISTIC', String(s.id)); html = renderDoc(parseDoc(v2.doc), v2.contributors); t.ms += performance.now() - t0; } catch (e) { flag('CRASH', `${s.id}: ${e}`); return; }
  const made = html.split(/(?=<section id="n)/).filter((x) => x.startsWith('<section'));
  const olds = (Array.isArray(s.sources) ? s.sources : []).filter((x: any) => x && typeof x === 'object').map((x: any) => [x, legacyBlock(x)] as const).filter(([, h]: any) => h !== null);
  if (olds.length !== made.length && olds.length) { flag('BLOCK COUNT', `${s.id}: ${olds.length} -> ${made.length}`); return; }
  olds.forEach(([src, old]: any, i: number) => {
    t.blocks++;
    const a = see(old), b = see(made[i].replace(/<p class="missing">.*?<\/p>/, '')), where = `${s.id}.${src.node}`;
    let bad = false; const no = (k: string, eg: string) => { bad = true; flag(k, `${where} ${eg}`); };
    if ('ref' in src && !src.heRef && a.text !== b.text) flag('note: missing Hebrew citation now shows the English one', where);
    else if (a.text !== b.text) { let d = 0; while (a.text[d] === b.text[d]) d++; if (!('ref' in src && !a.text)) no('text', `today[${a.text.slice(Math.max(0, d - 12), d + 30)}] new[${b.text.slice(Math.max(0, d - 12), d + 30)}]`); else flag('note: empty source now shows its citation', where); }
    else { const d = a.fmt.findIndex((f, j) => f !== b.fmt[j]); if (d >= 0) no('formatting', `at "${a.text.slice(d, d + 20)}" today{${a.fmt[d]}} new{${b.fmt[d]}}`); }
    for (const k of new Set([...Object.keys(a.n), ...Object.keys(b.n)])) if ((a.n[k] ?? 0) !== (b.n[k] ?? 0)) no('count of ' + k, `${a.n[k] ?? 0} -> ${b.n[k] ?? 0}`);
    if (!('ref' in src) && a.links.length !== b.links.length) no('links', `${a.links.join(' ').slice(0, 90)} -> ${b.links.join(' ').slice(0, 90)}`);
    if (Number.isInteger(src.node) && !made[i].startsWith(`<section id="n${src.node}"`)) flag('note: repeated block number replaced', where);
    if (!bad) t.exact++;
  });
}
const merge = (a: Tally, b: Tally) => { a.sheets += b.sheets; a.blocks += b.blocks; a.exact += b.exact; a.ms += b.ms; for (const k in b.issues) { const i = (a.issues[k] ??= { n: 0, eg: [] }); i.n += b.issues[k].n; i.eg = [...i.eg, ...b.issues[k].eg].slice(0, 4); } };

await serve(async (sheets) => { const t = empty(); for await (const s of sheets) check(s, t); return t; }, { _id: 0 });
if (isMainThread && process.argv[1] === fileURLToPath(import.meta.url)) {
  const all = empty();
  if (process.argv.includes('--mongo')) console.log(await runPool<Tally>(fileURLToPath(import.meta.url), { filter: { status: 'public' } }, (r) => merge(all, r)));
  else { const dir = new URL('../data/legacy/', import.meta.url); for (const f of readdirSync(dir)) check(JSON.parse(readFileSync(new URL(f, dir), 'utf8')), all); }
  writeFileSync(new URL('../data/verify.json', import.meta.url), JSON.stringify(all, null, 1));
  console.log(`${all.sheets} sheets, ${all.blocks} blocks, ${all.exact} identical (${((100 * all.exact) / all.blocks).toFixed(2)}%), ${(all.ms / all.sheets).toFixed(2)} ms per sheet to convert twice, validate and render`);
  for (const [k, v] of Object.entries(all.issues).sort((a, b) => b[1].n - a[1].n)) console.log(`\n${k}: ${v.n}\n  ${v.eg.join('\n  ')}`);
}
