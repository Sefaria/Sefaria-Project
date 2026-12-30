// What is actually stored? Counts every block type, field, option, tag, attribute and style.
import { fileURLToPath } from 'node:url';
import { isMainThread } from 'node:worker_threads';
import { writeFileSync } from 'node:fs';
import { Parser } from 'htmlparser2';
import { runPool, serve } from './pool.ts';

type Counts = Record<string, Record<string, [number, number]>>; // group -> key -> [count, example id]
const KEYS = ['ref', 'comment', 'outsideText', 'outsideBiText', 'media'];
const RENDER = new Set(['ref', 'comment', 'outsideText', 'outsideBiText', 'media']);

await serve(async (sheets) => {
  const out: Counts = {};
  const add = (g: string, k: string, id: number) => { const c = ((out[g] ??= {})[k] ??= [0, id]); c[0]++; };
  for await (const s of sheets) {
    add('sheet', 'total', s.id);
    if (!Array.isArray(s.sources)) { add('sheet', 'sources:' + typeof s.sources, s.id); continue; }
    add('titleType', typeof s.title, s.id); add('summaryType', typeof s.summary, s.id);
    for (const [k, v] of Object.entries(s.options ?? {})) add('sheetOption', `${k}=${String(v).slice(0, 20)}`, s.id);
    const nodes = new Set();
    for (const x of s.sources) {
      if (!x || typeof x !== 'object') { add('block', 'not-an-object', s.id); continue; }
      add('block', KEYS.filter((k) => k in x).join('+') || 'none', s.id);
      for (const k of Object.keys(x)) add('field', k, s.id);
      for (const [k, v] of Object.entries(x.options ?? {})) if (v !== '' && v != null) add('option', `${k}=${['sourcePrefix', 'PrependRefWithEn', 'PrependRefWithHe'].includes(k) ? '…' : String(v).slice(0, 24)}`, s.id);
      if (x.node == null) add('node', 'missing', s.id); else if (nodes.has(x.node)) add('node', 'duplicate', s.id); else { add('node', typeof x.node, s.id); nodes.add(x.node); }
      if (x.ref !== undefined) add('refShape', `text:${x.text === null ? 'null' : typeof x.text} en:${typeof x.text?.en} he:${typeof x.text?.he}`, s.id);
      const html: unknown[] = [x.outsideText, x.comment, x.text?.en, x.text?.he, x.outsideBiText?.en, x.outsideBiText?.he, x.caption?.en, x.caption?.he];
      if ('media' in x) add('media', typeof x.media !== 'string' ? typeof x.media : /\.(jpe?g|gif|png)$/i.test(x.media) ? 'image' : (() => { try { return new URL(x.media.startsWith('//') ? 'https:' + x.media : x.media).hostname; } catch { return 'invalid'; } })(), s.id);
      for (const h of html) {
        if (h === undefined) continue;
        if (typeof h !== 'string') { add('htmlType', h === null ? 'null' : typeof h, s.id); continue; }
        const stack: string[] = [];
        const p = new Parser({
          onopentag(t, a) {
            add('tag', t, s.id);
            for (const [k, v] of Object.entries(a)) {
              if (k !== 'style') add('attr', `${t}.${k}`, s.id);
              else for (const d of v.split(';')) { const [n] = d.split(':'); if (n.trim()) add('style', `${t}.${n.trim().toLowerCase()}`, s.id); }
              if (k === 'class') for (const c of v.split(/\s+/)) if (c) add('class', c.slice(0, 40), s.id);
            }
            if ((t === 'ul' || t === 'ol') && stack.includes('li')) add('nest', 'nested list', s.id);
            if (t === 'table' && stack.includes('td')) add('nest', 'nested table', s.id);
            stack.push(t);
          },
          onclosetag() { stack.pop(); },
        });
        p.end(h);
      }
    }
  }
  return out;
}, { id: 1, sources: 1, options: 1, title: 1, summary: 1 });

if (isMainThread) {
  const t = Date.now(); const all: Counts = {};
  const status = process.argv[2] ?? 'public'; const every = Number(process.argv[3] ?? 1);
  const res = await runPool<Counts>(fileURLToPath(import.meta.url), { filter: { status }, every, seconds: 60 }, (r) => {
    for (const g in r) for (const k in r[g]) { const c = ((all[g] ??= {})[k] ??= [0, r[g][k][1]]); c[0] += r[g][k][0]; }
  });
  writeFileSync(`data/inventory-${status}.json`, JSON.stringify(all, null, 1));
  console.log(status, 'chunks', res, ((Date.now() - t) / 1000).toFixed(0) + 's');
  for (const g in all) console.log(`\n[${g}]`, Object.entries(all[g]).sort((a, b) => b[1][0] - a[1][0]).slice(0, 45).map(([k, [n, id]]) => `${k}:${n}(#${id})`).join('  '));
}
