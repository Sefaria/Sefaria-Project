// Pulls legacy sheets into data/legacy/<id>.json. READ ONLY against the source.
//   node scripts/load.ts 712008 715272        specific ids from the public API
//   node scripts/load.ts --public               a spread of about 900 public sheets, old and new
//   SHEETS_MONGO=mongodb://... node scripts/load.ts --mongo 712008     from a local Mongo instead
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { MONGO } from './pool.ts';

const DIR = new URL('../data/legacy/', import.meta.url);
mkdirSync(DIR, { recursive: true });
const args = process.argv.slice(2);
// Title -> category, for the colour bar beside each source.
const CATS = new URL('../data/categories.json', import.meta.url);
if (!existsSync(CATS)) {
  const out: Record<string, string> = {};
  const walk = (nodes: any[], path: string[]) => { for (const n of nodes) { if (n.title) out[n.title] = path.includes('Commentary') ? 'Commentary' : path[0]; if (n.contents) walk(n.contents, [...path, n.category]); } };
  walk(await (await fetch('https://www.sefaria.org/api/index')).json(), []);
  writeFileSync(CATS, JSON.stringify(out));
}
const save = (id: number, sheet: unknown) => writeFileSync(new URL(`${id}.json`, DIR), JSON.stringify(sheet));

if (args[0] === '--mongo') {
  const { MongoClient } = await import('mongodb');
  const client = await new MongoClient(MONGO).connect();
  for await (const s of client.db('sefaria').collection('sheets').find({ id: { $in: args.slice(1).map(Number) } })) save(s.id, s);
  await client.close();
} else {
  const failed: Record<string, number> = {};
  const get = async (path: string): Promise<any> => { 
    // A refused request is not a missing sheet: wait, try again, and report what is left by reason.
    let why = '';
    for (let n = 0; n < 4; n++) {
      const r = await fetch('https://www.sefaria.org/api/' + path, { signal: AbortSignal.timeout(20000) }).catch((e) => { why = String(e.cause?.code ?? e.name); return null; });
      if (r?.ok) return r.json();
      if (r) { why = 'HTTP ' + r.status; if (r.status === 404) break; }
      await new Promise((ok) => setTimeout(ok, 1500 * 2 ** n));
    }
    failed[why] = (failed[why] ?? 0) + 1; return null;
  };
  let ids = args.map(Number);
  if (args[0] === '--public') {
    // Ids come only from public listings. Walking ids directly would also return authors' unlisted sheets.
    const pages = Array.from({ length: 24 }, (_, i) => `sheets/all-sheets/25/${i * 1500}`);
    // The listing times out on deep pages, so older sheets are found through well-used verses.
    const verses = ['Genesis.1.1', 'Exodus.20.2', 'Deuteronomy.6.4', 'Leviticus.19.18', 'Pirkei_Avot.1.1', 'Berakhot.2a.1', 'Esther.1.1', 'Psalms.23.1'];
    const found = new Set<number>();
    await each(3, pages, async (p) => (await get(p))?.sheets?.forEach((s: any) => found.add(s.id)));
    const old = (await Promise.all(verses.map((v) => get('sheets/ref/' + v)))).flatMap((l) => (Array.isArray(l) ? l : [])).map((s: any) => Number(s.id)).sort((a, b) => a - b);
    for (let i = 0; i < 300 && old.length; i++) found.add(old[Math.floor((i / 300) * old.length)]);
    ids = [...found]; console.log('public ids found', ids.length);
  }
  let ok = 0, gone = 0;
  await each(3, ids.filter((id) => id && !existsSync(new URL(`${id}.json`, DIR))), async (id) => {
    const s = await get(`sheets/${id}?more_data=1`);
    if (!s || s.error) gone++; else { save(id, s); ok++; }
  });
  console.log(`saved ${ok}, not saved ${gone}`, failed);
}

async function each<T>(n: number, items: T[], job: (x: T) => Promise<unknown>) { const q = [...items]; await Promise.all(Array.from({ length: n }, async () => { while (q.length) await job(q.shift()!); })); }
