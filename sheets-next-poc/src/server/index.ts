import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { createReadStream, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { gzipSync } from 'node:zlib';
import { Conflict, listIds, load, save } from './store.ts';
import { editPage, sheetPage } from './page.ts';
import { colourOf } from './categories.ts';
import { LIBRARY } from './render.ts';
import { esc } from '../shared/text.ts';

const PORT = Number(process.env.PORT ?? 4747);
const at = (p: string) => fileURLToPath(new URL('../../' + p, import.meta.url));
const TYPES: Record<string, string> = { js: 'text/javascript', css: 'text/css', ttf: 'font/ttf', json: 'application/json' };

function send(req: IncomingMessage, res: ServerResponse, code: number, type: string, body: string, headers = {}) {
  const gz = /gzip/.test(String(req.headers['accept-encoding'])) && body.length > 1000;
  res.writeHead(code, { 'content-type': type + '; charset=utf-8', vary: 'accept-encoding', ...(gz ? { 'content-encoding': 'gzip' } : {}), ...headers });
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
async function lookup(q: string) {
  let t: any;
  // When the library is throttling it answers with an HTML page instead of JSON.
  for (let n = 0; n < 3 && !t; n++) {
    if (n) await new Promise((ok) => setTimeout(ok, 1200 * n));
    const r = await fetch(`${LIBRARY}/api/texts/${encodeURIComponent(q)}?context=0&commentary=0&pad=0`, { signal: AbortSignal.timeout(10000) });
    if (/json/.test(r.headers.get('content-type') ?? '')) t = await r.json();
  }
  if (!t) return { error: 'the library is busy. Try again in a moment.' };
  if (t.error) return { error: t.error };
  const join = (x: any): string => (Array.isArray(x) ? x.map(join).filter(Boolean).join(' ') : x ?? '');
  return { ref: t.ref, heRef: t.heRef, he: join(t.he), en: join(t.text), colour: colourOf(t.ref) };
}

export const server = createServer(async (req, res) => {
  const url = new URL(req.url!, 'http://x'), p = url.pathname;
  try {
    let m: RegExpExecArray | null;
    if ((m = /^\/dist\/([\w.-]+)$/.exec(p))) return file(res, at('dist/' + m[1]));
    if ((m = /^\/fonts\/([\w-]+\.ttf)$/.exec(p))) return file(res, at('../static/fonts/Taamey-Frank/' + m[1]));
    if (p === '/api/lookup') return json(req, res, 200, await lookup(url.searchParams.get('ref') ?? ''));
    if ((m = /^\/api\/sheets\/(\d+)$/.exec(p))) {
      const id = Number(m[1]);
      if (req.method === 'PUT') {
        // Only our own pages may save: a cross-site form cannot send this content type.
        if (!/^application\/json/.test(String(req.headers['content-type']))) return json(req, res, 415, { error: 'Send JSON' });
        return json(req, res, 200, { revision: save(id, await readJson(req)) });
      }
      const s = load(id); return s ? json(req, res, 200, s) : json(req, res, 404, { error: 'No such sheet' });
    }
    if ((m = /^\/sheets\/(\d+)\.(\d+)$/.exec(p))) { res.writeHead(302, { location: `/sheets/${m[1]}#n${m[2]}` }).end(); return; }
    if ((m = /^\/sheets\/(\d+)(\/edit)?$/.exec(p))) {
      const s = load(Number(m[1])); if (!s) return send(req, res, 404, 'text/html', 'No such sheet');
      const t = performance.now(), html = m[2] ? editPage(s) : sheetPage(s);
      return send(req, res, 200, 'text/html', html, { 'server-timing': `render;dur=${(performance.now() - t).toFixed(1)}` });
    }
    if (p === '/') return send(req, res, 200, 'text/html', `<!doctype html><title>Sheets</title><meta name="robots" content="noindex"><h1>Sheets</h1><ul>${listIds().slice(0, 1500).map((id) => { const s = load(id)!; return `<li><a href="/sheets/${id}">${id}: ${esc(s.title)}</a> · <a href="/sheets/${id}/edit">edit</a>`; }).join('')}</ul>`);
    res.writeHead(404).end('Not found');
  } catch (e) {
    if (e instanceof Conflict) return json(req, res, 409, { error: e.message, current: e.current });
    console.error(e); json(req, res, 400, { error: e instanceof Error ? e.message : 'Failed' });
  }
});
if (process.argv[1] === fileURLToPath(import.meta.url)) server.listen(PORT, '127.0.0.1', () => console.log(`http://localhost:${PORT}/`));
