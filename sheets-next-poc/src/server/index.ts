import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { createReadStream, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { gzipSync } from 'node:zlib';
import { BASE, DJANGO, HOST, LIBRARY, PORT, Unavailable, django, mayEdit, type Caller } from './config.ts';
import { Conflict, editedIds, listIds, load, open, save } from './store.ts';
import { editPage, sheetPage } from './page.ts';
import { colourOf, loadCategories } from './categories.ts';
import { esc } from '../shared/text.ts';

const at = (p: string) => fileURLToPath(new URL('../../' + p, import.meta.url));
const TYPES: Record<string, string> = { js: 'text/javascript', css: 'text/css', ttf: 'font/ttf', json: 'application/json' };

function send(req: IncomingMessage, res: ServerResponse, code: number, type: string, body: string, headers = {}) {
  const gz = /gzip/.test(String(req.headers['accept-encoding'])) && body.length > 1000;
  res.writeHead(code, { 'content-type': type + '; charset=utf-8', vary: 'accept-encoding', 'x-robots-tag': 'noindex, nofollow', ...(gz ? { 'content-encoding': 'gzip' } : {}), ...headers });
  res.end(gz ? gzipSync(body, { level: 5 }) : body);
}
const json = (req: IncomingMessage, res: ServerResponse, code: number, v: unknown) => send(req, res, code, 'application/json', JSON.stringify(v));
const file = (res: ServerResponse, path: string) => { if (!existsSync(path)) { res.writeHead(404).end(); return; } res.writeHead(200, { 'content-type': TYPES[path.split('.').pop()!] ?? 'application/octet-stream', 'cache-control': 'no-cache' }); createReadStream(path).pipe(res); };
async function readJson(req: IncomingMessage) {
  let n = 0; const parts: Buffer[] = [];
  for await (const c of req) { n += c.length; if (n > 15e6) throw new Error('Too large'); parts.push(c); }
  return JSON.parse(Buffer.concat(parts).toString());
}

/** Fetches a library text for the editor's "add source" box. */
async function lookup(q: string, who: Caller) {
  let t: any;
  // When the library is throttling it answers with an HTML page instead of JSON.
  for (let n = 0; n < 3 && !t; n++) {
    if (n) await new Promise((ok) => setTimeout(ok, 1200 * n));
    const path = `/api/texts/${encodeURIComponent(q)}?context=0&commentary=0&pad=0`;
    if (DJANGO) { const r = await django(path, { ...who, cookie: '' }); if (/json/.test(r.type)) t = JSON.parse(r.body); continue; }
    const r = await fetch(LIBRARY + path, { signal: AbortSignal.timeout(10000) });
    if (/json/.test(r.headers.get('content-type') ?? '')) t = await r.json();
  }
  if (!t) return { error: 'the library is busy. Try again in a moment.' };
  if (t.error) return { error: t.error };
  const join = (x: any): string => (Array.isArray(x) ? x.map(join).filter(Boolean).join(' ') : x ?? '');
  return { ref: t.ref, heRef: t.heRef, he: join(t.he), en: join(t.text), colour: colourOf(t.ref) };
}

const STAFF = 'Editing this prototype is limited to Sefaria staff.';

export const server = createServer(async (req, res) => {
  const url = new URL(req.url!, 'http://x'), p = url.pathname;
  const who: Caller = { host: String(req.headers.host ?? ''), cookie: String(req.headers.cookie ?? '') };
  try {
    if (p === '/healthz') { res.writeHead(200).end('ok'); return; }
    let m: RegExpExecArray | null;
    if ((m = /^\/dist\/([\w.-]+)$/.exec(p))) return file(res, at('dist/' + m[1]));
    if ((m = /^\/fonts\/([\w-]+\.ttf)$/.exec(p))) return file(res, at('../static/fonts/Taamey-Frank/' + m[1]));
    if (p === '/api/lookup') return (await mayEdit(who)) ? json(req, res, 200, await lookup(url.searchParams.get('ref') ?? '', who)) : json(req, res, 403, { error: STAFF });
    if ((m = /^\/api\/sheets\/(\d+)$/.exec(p))) {
      const id = Number(m[1]);
      if (req.method === 'PUT') {
        // Only our own pages may save: a cross-site form cannot send this content type.
        if (!/^application\/json/.test(String(req.headers['content-type']))) return json(req, res, 415, { error: 'Send JSON' });
        if (!(await mayEdit(who))) return json(req, res, 403, { error: STAFF });
        return json(req, res, 200, { revision: await save(id, await readJson(req), who) });
      }
      const s = await open(id, who); return s ? json(req, res, 200, s) : json(req, res, 404, { error: 'No such sheet' });
    }
    if ((m = /^\/sheets\/(\d+)\.(\d+)$/.exec(p))) { res.writeHead(302, { location: `${BASE}/sheets/${m[1]}#n${m[2]}` }).end(); return; }
    if ((m = /^\/sheets\/(\d+)(\/edit)?$/.exec(p))) {
      if (m[2] && !(await mayEdit(who))) return send(req, res, 403, 'text/html', `<!doctype html><title>Staff only</title><p>${STAFF}</p><p><a href="/login?next=${encodeURIComponent(BASE + p)}">Log in</a>, or <a href="${BASE}/sheets/${m[1]}">read the sheet</a>.</p>`);
      const s = await open(Number(m[1]), who); if (!s) return send(req, res, 404, 'text/html', 'No such sheet');
      const t = performance.now(), html = m[2] ? editPage(s) : sheetPage(s);
      return send(req, res, 200, 'text/html', html, { 'server-timing': `render;dur=${(performance.now() - t).toFixed(1)}` });
    }
    if (p === '/open') { res.writeHead(302, { location: `${BASE}/sheets/${Number(/\d+/.exec(url.searchParams.get('id') ?? '')?.[0] ?? 0)}` }).end(); return; }
    if (p === '/') {
      // Titles of edited sheets may be private, so only staff see the list.
      const ids = !DJANGO ? listIds() : (await mayEdit(who).catch(() => false)) ? editedIds() : [];
      const rows = ids.slice(0, 1500).map((id) => `<li><a href="${BASE}/sheets/${id}">${id}: ${esc(load(id)?.title)}</a> · <a href="${BASE}/sheets/${id}/edit">edit</a>`).join('');
      return send(req, res, 200, 'text/html', `<!doctype html><meta name="viewport" content="width=device-width"><title>Sheets prototype</title><style>body{font:17px/1.6 system-ui;max-width:640px;margin:48px auto;padding:0 20px}input,button{font:inherit;padding:6px 10px}</style><h1>Sheets prototype</h1><p>Open any sheet by its number or link. Edits stay in this prototype: the real sheet never changes${DJANGO ? ', and they are lost when it restarts' : ''}.</p><form action="${BASE}/open"><input name="id" aria-label="Sheet number or link" placeholder="712128" required> <button>Open</button></form>${rows ? `<h2>${DJANGO ? 'Edited here' : 'Loaded'}</h2><ul>${rows}</ul>` : ''}`);
    }
    res.writeHead(404).end('Not found');
  } catch (e) {
    if (e instanceof Unavailable) return send(req, res, 503, 'text/plain', e.message, { 'retry-after': '15' });
    if (e instanceof Conflict) return json(req, res, 409, { error: e.message, current: e.current });
    console.error(e); json(req, res, 400, { error: e instanceof Error ? e.message : 'Failed' });
  }
});
if (process.argv[1] === fileURLToPath(import.meta.url)) {
  loadCategories().catch((e) => console.error('No category colours:', e.message));
  server.listen(PORT, HOST, () => console.log(`http://localhost:${PORT}${BASE}/`));
}
