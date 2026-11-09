import { chromium } from '../../node_modules/playwright/index.mjs';
import { EXE } from './browser.ts';
import { SAMPLES } from './samples.ts';
import { writeFileSync } from 'node:fs';
const ids = (process.argv[2] ? process.argv[2].split(',') : Object.keys(SAMPLES)).map(Number);
const b = await chromium.launch({ executablePath: EXE }); const out = {}; const q = [...ids];
await Promise.all([1, 2, 3, 4].map(async () => {
  const c = await b.newContext({ viewport: { width: 1280, height: 900 } });
  await c.addCookies([{ name: 'interfaceLang', value: 'english', domain: '.sefaria.org', path: '/' }, { name: 'cookiesNotificationAccepted', value: '1', domain: '.sefaria.org', path: '/' }]);
  for (let id; (id = q.shift());) {
    const p = await c.newPage(); const t = Date.now();
    try {
      const r = await p.goto(`https://voices.sefaria.org/sheets/${id}`, { waitUntil: 'domcontentloaded', timeout: 25000 });
      const html = await r.text(); const loaded = Date.now() - t;
      await p.waitForSelector('.sheetContent .sheetItem', { timeout: 15000 }); await p.waitForTimeout(1500);
      await p.addStyleTag({ content: '#interruptingMessageOverlay,#interruptingMessageBox,.cookiesNotification,#bannerMessage{display:none!important}' });
      out[id] = await p.evaluate(() => {
        const cs = (s, ks) => { const e = document.querySelector(s); if (!e) return null; const c = getComputedStyle(e), r = e.getBoundingClientRect(); return Object.fromEntries([['x', Math.round(r.x)], ['w', Math.round(r.width)], ...ks.map((k) => [k, c[k]])]); };
        const F = ['fontFamily', 'fontSize', 'lineHeight', 'color', 'fontWeight', 'textAlign', 'direction', 'marginBottom', 'marginTop', 'padding'];
        return { panel: document.querySelector('.readerPanel')?.className, items: document.querySelectorAll('.sheetItem').length, text: document.querySelector('.sheetContent .textInner')?.innerText,
          styles: { title: cs('.sheetMetaDataBox .title', F), summary: cs('.sheetMetaDataBox .summary', F), section: cs('section.SheetSource', [...F, 'borderInlineStartWidth', 'borderInlineStartColor']), ref: cs('.SheetSource .en .ref', F), heRef: cs('.SheetSource .he .ref', F), en: cs('.SheetSource .en .sourceContentText', F), he: cs('.SheetSource .he .sourceContentText', F), outEn: cs('.SheetOutsideText .en .sourceContentText', F), outHe: cs('.SheetOutsideText .he .sourceContentText', F), h1: cs('.sheetContent h1', F), item: cs('.SheetSource .sheetItem', F), body: cs('.sheetContent', F) } };
      });
      Object.assign(out[id], { status: r.status(), htmlKB: Math.round(html.length / 1024), ssrItems: (html.match(/class="sheetItem/g) || []).length, title: (html.match(/<title[^>]*>([^<]*)/) || [])[1], desc: (html.match(/<meta name="description" content="([^"]*)/) || [])[1], canonical: html.match(/<link rel="canonical"[^>]*>/)?.[0], ld: /ld\+json/.test(html), robots: html.match(/<meta name="robots"[^>]*>/)?.[0], loaded });
      const el = await p.$('.sheetContent'); if (el) { const bb = await el.boundingBox(); await p.setViewportSize({ width: 1280, height: 900 }); await p.screenshot({ path: `sheets-next-poc/data/live/${id}.png` }); }
    } catch (e) { out[id] = { error: String(e).slice(0, 160) }; }
    await p.close();
  }
}));
await b.close(); writeFileSync('sheets-next-poc/data/live/report.json', JSON.stringify(out, null, 1));
for (const id of ids) { const o = out[id]; console.log(id, SAMPLES[id], o.error ?? [o.status, o.panel, 'items', o.items, 'ssr', o.ssrItems, o.htmlKB + 'KB', o.loaded + 'ms', 'ld', o.ld, o.robots, o.canonical].join(' | ')); }
const s = out[ids.find((i) => out[i].styles?.section && out[i].styles.outEn)]; console.log(JSON.stringify(s?.styles, null, 1), s?.title, s?.desc);
