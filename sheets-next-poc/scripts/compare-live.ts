// Compares the raw HTML of live sheet pages with the prototype's: what a search engine gets before any script runs.
//   node scripts/compare-live.ts [ids]
import { gzipSync } from 'node:zlib';
import { parseDocument } from 'htmlparser2';
import type { AnyNode, Element } from 'domhandler';
import { sheetPage } from '../src/server/page.ts';
import { load } from '../src/server/store.ts';
import { SAMPLES } from './samples.ts';

const ids = process.argv[2] ? process.argv[2].split(',').map(Number) : Object.keys(SAMPLES).map(Number).slice(0, 12);
function read(html: string, contentClass: RegExp) {
  const o = { title: '', desc: '', canonical: '', robots: '', ld: [] as string[], h1: 0, scripts: 0, text: '', links: new Set<string>() };
  const text = (n: AnyNode): string => (n.type === 'text' ? (n as any).data : 'children' in n && !/^(script|style)$/.test((n as Element).name) ? (n.children as AnyNode[]).map(text).join(' ') : '');
  const walk = (n: AnyNode, inside: boolean) => {
    if ('attribs' in n) {
      const e = n as Element, a = e.attribs;
      if (e.name === 'title' && !o.title) o.title = text(e).trim();
      if (e.name === 'meta' && a.name === 'description') o.desc = a.content; if (e.name === 'meta' && a.name === 'robots') o.robots = a.content;
      if (e.name === 'link' && a.rel === 'canonical') o.canonical = a.href;
      if (e.name === 'h1') o.h1++;
      if (e.name === 'script') { if (a.type === 'application/ld+json') try { o.ld.push(JSON.parse((e.children[0] as any)?.data)['@type']); } catch { /* empty */ } else o.scripts++; }
      if (!inside && contentClass.test(a.class ?? '')) { inside = true; o.text += ' ' + text(e); }
      if (inside && e.name === 'a' && a.href) o.links.add(decodeURI(a.href).replace(/^https:\/\/voices\.sefaria\.org(?=\/)/, '').replace(/^https:\/\/www\.sefaria\.org(?=\/)/, '').replace(/\?.*/, ''));
    }
    if ('children' in n) for (const c of n.children as AnyNode[]) walk(c, inside);
  };
  walk(parseDocument(html) as any, false); return o;
}
const words = (s: string) => new Set(s.match(/[\p{L}\p{M}\p{N}]+/gu) ?? []);
for (const id of ids) {
  const s = load(id); if (!s) { console.log(id, 'not loaded'); continue; }
  const t = Date.now(), r = await fetch(`https://voices.sefaria.org/sheets/${id}`, { headers: { cookie: 'interfaceLang=english' } }), live = await r.text(), ms = Date.now() - t;
  if (!r.ok) { console.log(id, 'live page answered', r.status); continue; }
  sheetPage(s); const t1 = performance.now(), ours = sheetPage(s), render = performance.now() - t1;
  const a = read(live, /\btextInner\b/), b = read(ours, /^content$/), wb = words(b.text), missing = [...words(a.text)].filter((w) => !wb.has(w)), kb = (h: string) => Math.round(h.length / 1024) + 'KB/' + Math.round(gzipSync(h).length / 1024) + 'KB gz';
  console.log(`\n${id} ${s.title.slice(0, 50)}\n  live: ${kb(live)}, ${a.scripts} scripts, h1 ${a.h1}, ld ${a.ld}, robots "${a.robots}", ${words(a.text).size} words, fetched in ${ms}ms\n  new:  ${kb(ours)}, ${b.scripts} scripts, h1 ${b.h1}, ld ${b.ld}, robots "${b.robots}", ${wb.size} words, rendered in ${render.toFixed(1)}ms`);
  if (a.title !== b.title) console.log(`  title: "${a.title}" -> "${b.title}"`);
  if (a.desc !== b.desc) console.log(`  description: "${a.desc.slice(0, 110)}" -> "${b.desc.slice(0, 110)}"`);
  if (a.canonical !== b.canonical) console.log(`  canonical: ${a.canonical} -> ${b.canonical}`);
  if (missing.length) console.log(`  words only on the live page: ${missing.slice(0, 12).join(' ')} (${missing.length})`);
  const gone = [...a.links].filter((l) => !b.links.has(l)); if (gone.length) console.log('  links only on the live page:', gone.slice(0, 4));
}
