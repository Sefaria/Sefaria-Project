// The public sheet page. Everything a reader or a search engine needs is in the first response; the page runs no script.
import { esc } from '../shared/text.ts';
import type { Sheet } from '../shared/types.ts';
import { colourOf } from './categories.ts';
import { BASE, LIBRARY } from './config.ts';
import { SITE, parseDoc, renderDoc } from './render.ts';
import { textDir } from '../shared/text.ts';
import { CSS, READER_CSS } from './css.ts';

const NO_SUMMARY = "A source sheet created with Sefaria's Source Sheet Builder";
const clip = (s: string, n = 160) => { const t = s.replace(/\s+/g, ' ').trim(); return t.length <= n ? t : t.slice(0, n).replace(/\s\S*$/, '') + '…'; };
const ld = (o: unknown) => `<script type="application/ld+json">${JSON.stringify(o).replace(/</g, '\\u003c')}</script>`;
const FONT = `<link rel="preload" href="${BASE}/fonts/TaameyFrankCLM-Medium.ttf" as="font" type="font/ttf" crossorigin>`;

export function head(s: Sheet, desc: string) {
  const url = `${SITE}/sheets/${s.id}`, title = `${s.title} | Voices on Sefaria`, topic = s.topics[0];
  const crumb = (position: number, id: string, name: string) => ({ '@type': 'ListItem', position, item: { '@id': SITE + id, name } });
  return `<title>${esc(title)}</title>
<meta name="description" content="${esc(desc)}">
${s.status !== 'public' || s.noindex ? '<meta name="robots" content="noindex, nofollow">\n' : ''}<link rel="canonical" href="${url}">
<meta property="og:type" content="article"><meta property="og:title" content="${esc(s.title)}"><meta property="og:description" content="${esc(desc)}"><meta property="og:url" content="${url}"><meta name="twitter:card" content="summary">
${topic ? ld({ '@context': 'http://schema.org', '@type': 'BreadcrumbList', itemListElement: [crumb(1, '/topics', 'Topics'), crumb(2, '/topics/' + topic.slug, topic.en), crumb(3, '/sheets/' + s.id, 'Source Sheet')] }) : ''}
${ld({ '@context': 'https://schema.org', '@type': 'Article', headline: clip(s.title, 110), description: desc, url, mainEntityOfPage: url, inLanguage: textDir(s.title) === 'rtl' ? 'he' : 'en', datePublished: s.datePublished ?? s.dateCreated ?? undefined, dateModified: s.dateModified ?? undefined, author: { '@type': 'Person', name: s.author.name, url: SITE + s.author.url }, publisher: { '@type': 'Organization', name: 'Sefaria', url: LIBRARY }, keywords: s.topics.map((t) => t.en).join(', ') || undefined })}`;
}

export function sheetPage(s: Sheet): string {
  const doc = parseDoc(s.doc);
  const dir = textDir(s.title) ?? 'ltr';
  const has = { he: false, en: false, two: false };
  doc.descendants((n) => { if (n.type.name === 'heText') has.he = true; if (n.type.name === 'enText') has.en = true; if (n.type.name === 'source' && n.childCount === 2) has.two = true; return n.type.name === 'doc' || n.type.name === 'source'; });
  const pick = (name: string, options: [string, string][]) => `<fieldset><legend>${name}</legend>${options.map(([v, l], i) => `<label><input type="radio" name="${name}" value="${v}"${i ? '' : ' checked'}><span>${l}</span></label>`).join('')}</fieldset>`;
  const summary = s.summary.split(/\n+/).filter(Boolean).map((p) => `<p dir="${textDir(p) ?? dir}">${esc(p)}</p>`).join('');
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
${head(s, clip(s.summary) || NO_SUMMARY)}
${FONT}
<style>${CSS}${READER_CSS}</style></head>
<body><header class="site"><a href="${SITE}">Voices <small>on Sefaria</small></a><a class="edit" href="${BASE}/sheets/${s.id}/edit" rel="nofollow">Edit</a></header>
<main class="layout"><article class="sheet">
<header class="meta"><h1 dir="${dir}"${dir === 'rtl' ? ' lang="he"' : ''}>${esc(s.title)}</h1>
${s.author.name ? `<p class="author"><a href="${esc(SITE + s.author.url)}" rel="author">${esc(s.author.name)}</a>${s.datePublished ? ` · <time datetime="${esc(s.datePublished)}">${esc(new Date(s.datePublished).toLocaleDateString('en-US', { dateStyle: 'medium', timeZone: 'UTC' }))}</time>` : ''}</p>` : ''}
${summary ? `<div class="summary">${summary}</div>` : ''}</header>
${has.two ? `<form class="view" aria-label="Display">${pick('Language', [['both', 'Both'], ['he', 'עברית'], ['en', 'English']])}${pick('Layout', [['stacked', 'Stacked'], ['side', 'Side by side']])}</form>` : ''}
<div class="content">
${renderDoc(doc, s.contributors)}</div></article>
${s.topics.length || s.collection ? `<aside>${s.topics.length ? `<h2>Topics</h2><ul>${s.topics.map((t) => `<li><a href="${esc(SITE + '/topics/' + t.slug)}">${esc(t.en || t.he)}</a></li>`).join('')}</ul>` : ''}${s.collection ? `<h2>Part of Collections</h2><ul><li><a href="${esc(SITE + '/collections/' + s.collection.slug)}">${esc(s.collection.name)}</a></li></ul>` : ''}</aside>` : ''}</main></body></html>`;
}

export function editPage(s: Sheet): string {
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Editing: ${esc(s.title)}</title>${FONT}
<style>${CSS}</style><link rel="stylesheet" href="${BASE}/dist/editor.css"></head>
<body><header class="site"><a href="${BASE}/sheets/${s.id}">← View sheet</a><span id="status" role="status">Saved</span></header>
<div id="toolbar" role="toolbar" aria-label="Formatting"></div>
<main class="layout"><article class="sheet"><header class="meta"><textarea id="title" rows="1" aria-label="Title" dir="auto">${esc(s.title)}</textarea><textarea id="summary" rows="1" aria-label="Summary" placeholder="Add a summary…" dir="auto">${esc(s.summary)}</textarea></header><div class="content" id="editor"></div></article></main>
<script type="application/json" id="sheet">${JSON.stringify({ ...s, base: BASE, colours: Object.fromEntries((s.doc.content ?? []).filter((b) => b.attrs?.ref).map((b) => [b.attrs!.ref, colourOf(b.attrs!.ref)])) }).replace(/</g, '\\u003c')}</script><script type="module" src="${BASE}/dist/editor.js"></script></body></html>`;
}
