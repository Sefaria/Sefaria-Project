// The built server as the chart runs it: behind /sheets-next, with a stand-in for Django. Run `npm run build` first.
// SERVER_NODE=<path> tries another Node; the site's node image is older than the one the scripts need.
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { createServer, request } from 'node:http';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
const { chromium } = createRequire(import.meta.url)('playwright');
const root = new URL('..', import.meta.url).pathname, tmp = mkdtempSync(join(tmpdir(), 'sheets-')), ID = 712128;
const STAFF = 'sessionid=staff', MEMBER = 'sessionid=member', HOST = 'sheets.demo.example';
let up = true; const asked = [];
const django = createServer((q, r) => {
  if (q.url !== '/api/index') asked.push(q.headers.host); // that one goes to the public library
  const json = (o) => r.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify(o));
  if (!up) return r.writeHead(502).end();
  // As on a real cauldron: 401 to visitors, 403 to members. /admin/ is a 404 there, because the admin site's path is private.
  if (q.url === '/api/admin/topic-prompts?limit=1') return q.headers.cookie === STAFF ? json({ results: [] }) : r.writeHead(q.headers.cookie ? 403 : 401).end();
  if (q.url.startsWith(`/api/sheets/${ID}?`)) return r.writeHead(200, { 'content-type': 'application/json' }).end(readFileSync(join(root, `data/legacy/${ID}.json`)));
  if (q.url.startsWith('/api/sheets/')) return json({ error: `Couldn't find sheet with id` });
  if (q.url.startsWith('/api/texts/')) return json({ ref: 'Genesis 1:1', heRef: 'בראשית א׳:א׳', text: 'In the beginning', he: 'בראשית' });
  r.writeHead(404).end();
}).listen(4811);
// What nginx does: strip the prefix, keep the host.
const proxy = createServer((q, r) => {
  if (!q.url.startsWith('/sheets-next/')) return r.writeHead(418).end('outside the prefix');
  q.pipe(request({ port: 4812, path: q.url.slice('/sheets-next'.length), method: q.method, headers: { ...q.headers, host: HOST } }, (u) => { r.writeHead(u.statusCode, u.headers); u.pipe(r); }));
}).listen(4810);
const srv = spawn(process.env.SERVER_NODE ?? process.execPath, [join(root, 'dist/server/index.js')], { cwd: tmp, env: { PATH: process.env.PATH, PORT: '4812', SHEETS_HOST: '0.0.0.0', SHEETS_BASE_PATH: '/sheets-next', SHEETS_DJANGO_URL: 'http://127.0.0.1:4811', SHEETS_DATA: join(tmp, 'data'), LIBRARY_URL: 'http://127.0.0.1:4811' }, stdio: ['ignore', 'pipe', 'inherit'] });
await new Promise((r) => srv.stdout.once('data', r));
const base = 'http://127.0.0.1:4810/sheets-next', doc = `${base}/api/sheets/${ID}`;
const go = (url, cookie = '', init = {}) => fetch(url, { redirect: 'manual', ...init, headers: { cookie, ...init.headers } });
const put = (cookie, body, type = 'application/json') => go(doc, cookie, { method: 'PUT', body: JSON.stringify(body), headers: { 'content-type': type } });
let failed = 0;
const is = (name, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) failed++; console.log(ok ? 'ok   ' : 'FAIL ', name, ok ? '' : `got ${JSON.stringify(got)} wanted ${JSON.stringify(want)}`); };
try {
  const page = await go(`${base}/sheets/${ID}`), html = await page.text();
  is('anyone can read a sheet', [page.status, /<h1/.test(html), /<script(?! type="application\/ld\+json")/.test(html)], [200, true, false]);
  is('pages stay out of search engines', page.headers.get('x-robots-tag'), 'noindex, nofollow');
  is('Django is asked under the visitor\'s host', [...new Set(asked)], [HOST]);
  is('an unknown sheet is 404', (await go(`${base}/sheets/999`)).status, 404);
  is('who can open the editor: visitor, member, staff', await Promise.all(['', MEMBER, STAFF].map(async (c) => (await go(`${base}/sheets/${ID}/edit`, c)).status)), [200, 200, 200]);
  is('who can look up a source', await Promise.all(['', MEMBER, STAFF].map(async (c) => (await go(`${base}/api/lookup?ref=Genesis.1.1`, c)).status)), [200, 200, 200]);
  const s = await (await go(doc)).json(), body = { base: s.revision, title: 'Changed', summary: s.summary, doc: s.doc };
  const evil = (attrs) => ({ ...body, doc: { type: 'doc', content: [{ type: 'textBlock', attrs: { node: 1, ...attrs }, content: [{ type: 'paragraph' }] }] } });
  is('a save from another site is refused', [(await put('', body, 'text/plain')).status, existsSync(join(tmp, 'data/sheets'))], [415, false]);
  is('a visitor can save', (await put('', body)).status, 200);
  is('a save that hides a script in a block is harmless', [(await put('', { ...evil({ kind: '"><script>alert(1)</script>' }), base: s.revision + 1 })).status, (await (await go(`${base}/sheets/${ID}`)).text()).includes('<script>alert')], [200, false]);
  body.base = s.revision + 2;
  is('of two saves at once, one wins', (await Promise.all([put('', body), put(MEMBER, body)])).map((r) => r.status).sort(), [200, 409]);
  is('the list of edited sheets is for staff', await Promise.all(['', STAFF].map(async (c) => (await (await go(base + '/', c)).text()).includes('Changed'))), [false, true]);
  is('/open takes a link', (await go(`${base}/open?id=${encodeURIComponent(`https://voices.sefaria.org/sheets/${ID}`)}`)).headers.get('location'), `/sheets-next/sheets/${ID}`);
  const b = await chromium.launch(), ctx = await b.newContext(), outside = [];
  await ctx.route((u) => u.port !== '4810', (r) => r.abort());
  const p = await ctx.newPage(); p.on('response', (r) => { if (r.status() >= 400) outside.push(r.url()); });
  await p.goto(`${base}/sheets/${ID}/edit`); await p.waitForFunction(() => window.editor);
  await p.evaluate(() => window.editor.commands.insertContentAt(0, { type: 'textBlock', content: [{ type: 'paragraph', content: [{ type: 'text', text: 'Typed on a cauldron' }] }] }));
  await p.waitForFunction(() => document.getElementById('status').textContent === 'Saved');
  await p.goto(`${base}/sheets/${ID}`); await p.evaluate(() => document.fonts.ready);
  is('the editor works under the prefix, with no broken links to files', [outside, (await p.content()).includes('Typed on a cauldron')], [[], true]);
  await b.close();
  up = false;
  is('while the site starts: health is fine, sheets say try again', [(await go(`${base}/healthz`)).status, (await go(`${base}/sheets/715272`)).status, (await go(`${base}/api/sheets/715272`, '', { method: 'PUT', body: JSON.stringify(body), headers: { 'content-type': 'application/json' } })).status], [200, 503, 503]);
} catch (e) { failed++; console.log('FAIL ', e); } finally { srv.kill(); django.close(); proxy.close(); rmSync(tmp, { recursive: true }); }
process.exit(failed ? 1 : 0);
