// Drives the real editor and reader in Chromium, on a throwaway copy of the sample sheets.  node test/browser.mjs
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
const { chromium } = createRequire(import.meta.url)('playwright');
const IDS = [765194, 712128, 715272, 216046, 136427, 712703, 51928, 136082];
const root = new URL('..', import.meta.url).pathname, tmp = mkdtempSync(join(tmpdir(), 'sheets-')), shots = join(root, 'data/shots');
mkdirSync(join(tmp, 'legacy')); mkdirSync(shots, { recursive: true });
for (const id of IDS) cpSync(join(root, `data/legacy/${id}.json`), join(tmp, `legacy/${id}.json`));
const PORT = 4799, base = `http://127.0.0.1:${PORT}`;
const srv = spawn(process.execPath, ['src/server/index.ts'], { cwd: root, env: { ...process.env, SHEETS_DATA: tmp, PORT: String(PORT), NODE_USE_ENV_PROXY: '1' }, stdio: ['ignore', 'pipe', 'inherit'] });
await new Promise((r) => srv.stdout.once('data', r));
const b = await chromium.launch(), ctx = await b.newContext({ viewport: { width: 1180, height: 900 } });
await ctx.route((u) => u.hostname !== '127.0.0.1', (r) => r.abort());
await ctx.grantPermissions(['clipboard-read', 'clipboard-write']);
let failed = 0;
const test = async (name, fn) => { try { const x = await fn(); console.log('ok   ', name, x ?? ''); } catch (e) { failed++; console.log('FAIL ', name, '\n      ', String(e.message).slice(0, 700)); } finally { await Promise.all(ctx.pages().map((p) => p.close())); } };
const eq = (a, e, m = '') => { if (JSON.stringify(a) !== JSON.stringify(e)) throw new Error(`${m} got ${JSON.stringify(a)?.slice(0, 300)} wanted ${JSON.stringify(e)?.slice(0, 300)}`); };
const api = async (id) => (await fetch(`${base}/api/sheets/${id}`)).json();
const open = async (id) => { const p = await ctx.newPage(); p.errs = []; p.puts = 0; p.on('pageerror', (e) => p.errs.push(String(e))); p.on('request', (r) => { if (r.method() === 'PUT') p.puts++; }); await p.goto(`${base}/sheets/${id}/edit`); await p.waitForFunction(() => window.editor); return p; };
const saved = (p) => p.waitForFunction(() => document.getElementById('status').textContent === 'Saved');
const pasteInto = (p, html) => p.evaluate((h) => { const d = new DataTransfer(); d.setData('text/html', h); d.setData('text/plain', 'x'); window.editor.view.dom.dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })); }, html);
const T = 765194;

await test('opening a sheet changes nothing and saves nothing (all samples)', async () => {
  await Promise.all(IDS.map(async (id) => { const before = await api(id), p = await open(id); await p.waitForTimeout(1500); eq(p.errs, []); eq(p.puts, 0, id + ' saves'); const now = await p.evaluate(() => window.editor.getJSON()); eq(await p.evaluate((j) => window.editor.schema.nodeFromJSON(j).eq(window.editor.state.doc), before.doc), true, id + ' ' + JSON.stringify(now).length); eq(existsSync(join(tmp, 'sheets', String(id))), false); await p.close(); }));
});
await test('typing in Hebrew and English saves, survives reload, and appears on the public page', async () => {
  const p = await open(T);
  await p.locator('section.source .pane.he p').first().click(); await p.keyboard.press('End'); await p.keyboard.type(' שלום'); await p.keyboard.press('Tab');
  eq(await p.evaluate(() => window.editor.state.selection.$from.node(2).type.name), 'enText', 'Tab moves to English'); await p.keyboard.type('Hello ');
  await saved(p); eq(p.errs, []); const html = await (await fetch(`${base}/sheets/${T}`)).text();
  eq([html.includes('שלום'), html.includes('Hello ')], [true, true]); await p.close();
});
await test('two windows: the second save is refused and the first author’s work survives', async () => {
  const [a, c] = [await open(T), await open(T)];
  for (const [p, t] of [[a, 'FIRST'], [c, 'SECOND']]) { await p.locator('.text p').first().click(); await p.keyboard.type(t); await p.waitForTimeout(1500); }
  const s = JSON.stringify(await api(T)); eq([s.includes('FIRST'), s.includes('SECOND')], [true, false]);
  eq((await c.locator('#status').textContent()).startsWith('This sheet was changed in another window'), true); await a.close(); await c.close({ runBeforeUnload: false });
});
await test('numbers: existing blocks keep theirs, new and pasted copies get fresh ones, undo is clean', async () => {
  const p = await open(T), nums = () => p.evaluate(() => window.editor.getJSON().content.map((x) => x.attrs.node)); const n0 = await nums();
  await p.locator('section.source').first().hover(); await p.getByRole('button', { name: 'Move down' }).nth(1).click(); const moved = await nums(); eq(moved, [n0[0], n0[2], n0[1], ...n0.slice(3)], 'move');
  await p.locator('.text p').first().click(); await p.getByRole('button', { name: 'Add text' }).click(); await p.keyboard.type('new'); const n2 = await nums(); eq(n2.length, n0.length + 1); eq(new Set(n2).size, n2.length); eq(n0.every((n) => n2.includes(n)), true);
  await saved(p); await p.keyboard.press('ControlOrMeta+z'); await p.keyboard.press('ControlOrMeta+z'); await p.keyboard.press('ControlOrMeta+z'); eq(await nums(), n0, 'undo'); await saved(p); eq(p.errs, []); await p.close();
});
await test('Hebrew list: bullets on the right, English list: on the left; same in editor and reader', async () => {
  const p = await open(T), read = await ctx.newPage(); await read.goto(`${base}/sheets/${T}`);
  const where = (pg) => pg.evaluate(() => [...document.querySelectorAll('.content ul, .content ol')].map((l) => getComputedStyle(l).direction + ':' + [...l.children].map((li) => getComputedStyle(li.firstElementChild).textAlign + '/' + getComputedStyle(li.firstElementChild).direction).join(',')));
  const a = await where(p), r = await where(read); eq(a, r);
  // Measured on screen: every item's text must start next to its own bullet, whatever language the item is in.
  for (const pg of [p, read]) eq(await pg.evaluate(() => [...document.querySelectorAll('.content li')].map((li) => { const q = document.createRange(); q.selectNodeContents(li.firstElementChild); const t = q.getBoundingClientRect(), b = li.getBoundingClientRect(); return Math.abs(getComputedStyle(li).direction === 'rtl' ? b.right - t.right : t.left - b.left) < 3; }).includes(false)), false, 'text away from its bullet');
  eq(a[0].startsWith('rtl:'), true); eq(a.at(-1).startsWith('ltr:'), true); await read.close(); await p.close(); return a.join(' | ');
});
await test('typing Hebrew into a new paragraph turns it right-to-left as you type; the override button wins', async () => {
  const p = await open(T); await p.locator('.text p').first().click(); await p.getByRole('button', { name: 'Add text' }).click(); await p.keyboard.type('אבג');
  const d = () => p.evaluate(() => getComputedStyle(((n) => (n.nodeType === 1 ? n : n.parentElement).closest('p'))(window.editor.view.domAtPos(window.editor.state.selection.from).node)).direction);
  eq(await d(), 'rtl'); await p.getByRole('button', { name: 'Left to right' }).click(); eq(await d(), 'ltr'); await p.getByRole('button', { name: 'Left to right' }).click(); eq(await d(), 'rtl'); await saved(p); await p.close();
});
await test('paste from Google Docs keeps bold, italic and lists, not the wrapper', async () => {
  const p = await open(T); await p.locator('.text p').first().click(); await p.getByRole('button', { name: 'Add text' }).click();
  await pasteInto(p, '<meta charset="utf-8"><b style="font-weight:normal;" id="docs-internal-guid-1"><p dir="rtl"><span style="font-weight:700;color:#000000;background-color:transparent">מודגש</span><span style="font-weight:400"> רגיל</span></p><ul><li dir="ltr"><p dir="ltr"><span style="font-style:italic">one</span></p></li><li><p>two</p></li></ul></b>');
  const b1 = await p.evaluate(() => window.editor.state.selection.$from.node(1).toJSON()); eq(b1.content.map((x) => x.type), ['paragraph', 'bulletList']);
  eq(b1.content[0].content.map((x) => [x.text, (x.marks ?? []).map((m) => m.type)]), [['מודגש', ['bold']], [' רגיל', []]]); eq(b1.content[1].content.length, 2); await p.keyboard.type('!'); eq(await p.evaluate(() => window.editor.state.selection.$from.parent.textContent), 'two!', 'cursor stays after the pasted text'); await saved(p); await p.close();
});
await test('paste from Word rebuilds real nested lists', async () => {
  const p = await open(T); await p.locator('.text p').first().click(); await p.getByRole('button', { name: 'Add text' }).click();
  const li = (l, t, n = '·') => `<p class=MsoListParagraph style='mso-list:l0 level${l} lfo1'><!--[if !supportLists]--><span style='mso-list:Ignore'>${n}<span style='font:7pt "Times New Roman"'>&nbsp;&nbsp; </span></span><!--[endif]--><span lang=HE dir=RTL>${t}</span><o:p></o:p></p>`;
  await pasteInto(p, `<html xmlns:o="x"><head><style>p{color:red}</style></head><body><!--StartFragment--><p class=MsoNormal>Intro<o:p></o:p></p>${li(1, 'אחת', '1.')}${li(2, 'שתיים')}${li(1, 'שלוש', '2.')}<!--EndFragment--></body></html>`);
  const b1 = await p.evaluate(() => window.editor.state.selection.$from.node(1).toJSON()); eq(b1.content.map((x) => x.type), ['paragraph', 'orderedList']);
  eq(b1.content[1].content.map((x) => x.content.map((y) => y.type)), [['paragraph', 'bulletList'], ['paragraph']]); eq(JSON.stringify(b1).includes('·'), false); await saved(p); await p.close();
});
await test('unsafe pasted HTML cannot reach the page', async () => {
  const p = await open(T); await p.locator('.text p').first().click(); await pasteInto(p, '<p>x<img src=x onerror=alert(1)><a href="java\nscript:alert(1)">bad</a><script>alert(1)</script></p>'); await saved(p);
  const h = await (await fetch(`${base}/sheets/${T}`)).text(); eq([/onerror/.test(h), /href="java/.test(h), /<script>/.test(h)], [false, false, false]); await p.close();
});
await test('copy and paste between blocks is exact', async () => {
  for (const id of [715272, T, 136427]) { const p = await open(id); const same = await p.evaluate(() => { const v = window.editor.view, before = v.state.doc; window.editor.commands.selectAll(); const html = v.serializeForClipboard(v.state.selection.content()).dom.innerHTML; v.pasteHTML(html); return before.eq(v.state.doc) || JSON.stringify(before).slice(0, 0) + 'differs at ' + before.content.findDiffStart(v.state.doc.content) + ' of ' + before.content.size + ' ' + before.resolve(before.content.findDiffStart(v.state.doc.content)).node(1).toString().slice(0, 200) + ' /// ' + v.state.doc.resolve(before.content.findDiffStart(v.state.doc.content)).node(1).toString().slice(0, 200); }); eq(same, true, String(id)); await saved(p); await p.close(); }
});
await test('add a library source by reference', async () => {
  const p = await open(T); await p.locator('.text p').first().click(); await p.getByRole('button', { name: 'Add source' }).click(); await p.keyboard.type('Micah 6:8'); await p.keyboard.press('Enter');
  await p.locator('.ref', { hasText: 'Micah 6:8' }).waitFor({ timeout: 12000 }); await saved(p); const s = await api(T), m = s.doc.content.find((x) => x.attrs.ref === 'Micah 6:8'); eq(m.content.map((x) => x.type), ['heText', 'enText']); await p.close();
});
await test('server refuses a document that breaks the schema, or a stale or cross-site save', async () => {
  const s = await api(712128), put = (body, type = 'application/json') => fetch(`${base}/api/sheets/712128`, { method: 'PUT', headers: { 'content-type': type }, body: JSON.stringify(body) }).then((r) => r.status);
  eq([await put({ base: s.revision, title: 't', summary: '', doc: { type: 'doc', content: [{ type: 'paragraph' }] } }), await put({ base: 99, title: 't', summary: '', doc: s.doc }), await put({ base: s.revision, title: 't', summary: '', doc: s.doc }, 'text/plain')], [400, 409, 415]);
});
await test('reader: no scripts, works with JavaScript off, footnote opens, language switch works', async () => {
  const c = await b.newContext({ javaScriptEnabled: false }), p = await c.newPage(); const s = await api(136427); await p.goto(`${base}/sheets/136427`);
  eq(await p.evaluate(() => document.querySelectorAll('script:not([type="application/ld+json"])').length), 0);
  await p.goto(`${base}/sheets/${T}`); eq(await p.locator('.two .en').first().isVisible(), true); await p.getByText('עברית', { exact: true }).click(); eq(await p.locator('.two .en').first().isVisible(), false); eq(await p.locator('.two .he').first().isVisible(), true);
  await p.goto(`${base}/sheets/${T}.4`); eq(new URL(p.url()).hash, '#n4'); 
  let fn = 0; for (const id of IDS) { await p.goto(`${base}/sheets/${id}`); if (await p.locator('.fn').count()) { fn = id; await p.locator('.fn').first().click(); eq(await p.locator('.note').first().isVisible(), true); break; } }
  await c.close(); return 'footnote checked on ' + (fn || 'NONE');
});
for (const id of [T, 715272]) { const p = await ctx.newPage(); await p.goto(`${base}/sheets/${id}`); await p.evaluate(() => document.fonts.ready); await p.screenshot({ path: `${shots}/read-${id}.png`, fullPage: id === T }); await p.close(); const e = await open(id); await e.locator('section.block').nth(1).hover(); await e.screenshot({ path: `${shots}/edit-${id}.png` }); await e.close(); }
const m = await b.newContext({ viewport: { width: 390, height: 844 } }), mp = await m.newPage(); await mp.goto(`${base}/sheets/${T}`); await mp.screenshot({ path: `${shots}/mobile.png` });
await test('no sideways scrolling on a phone', async () => { for (const id of IDS) { await mp.goto(`${base}/sheets/${id}`); eq(await mp.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, String(id)); } });
await b.close(); srv.kill(); console.log(failed ? `${failed} FAILED` : 'all passed'); process.exit(failed ? 1 : 0);
