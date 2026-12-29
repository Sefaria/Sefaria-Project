import test from 'node:test';
import assert from 'node:assert/strict';
import { convertBlock, convertSheet, htmlToBlocks } from '../src/shared/convert.ts';
import { parseDoc, renderDoc } from '../src/server/render.ts';
import { colourOf } from '../src/server/categories.ts';
import { mediaInfo, refPath, safeColor, safeHref, textDir } from '../src/shared/text.ts';

const html = (h: string) => renderDoc(parseDoc({ type: 'doc', content: [{ type: 'textBlock', attrs: { node: 1 }, content: htmlToBlocks(h) }] })).replace(/^<section[^>]*>|<\/section>\s*$/g, '');

test('direction goes by majority, not by the first letter', () => {
  assert.equal(textDir('Rashi: מה היה העולם חסר מנוחה'), 'rtl');
  assert.equal(textDir('The word שבת means rest'), 'ltr');
  assert.equal(textDir('123 ... !'), null);
});
test('a Hebrew list is right-to-left as a whole, and an English item inside it keeps its own direction', () => {
  // English first, so the list has to differ from its block.
  assert.equal(html('English text that is clearly longer than the list below it<ul><li>אחת שתיים שלוש ארבע</li><li>one</li></ul>'), '<p>English text that is clearly longer than the list below it</p><ul dir="rtl"><li><p>אחת שתיים שלוש ארבע</p></li><li><p dir="ltr">one</p></li></ul>');
});
test('links and colours: only safe values', () => {
  for (const bad of ['javascript:alert(1)', ' JaVa\nScript:alert(1)', 'java\tscript:x', 'data:text/html,x', 'vbscript:x']) assert.equal(safeHref(bad), null, bad);
  assert.equal(safeHref('/Genesis.1'), '/Genesis.1'); assert.equal(safeHref('https://a.b/c'), 'https://a.b/c');
  assert.equal(safeColor('rgb(255, 255, 0)'), '#ffff00'); assert.equal(safeColor('#FF0'), '#ffff00'); assert.equal(safeColor('red;background:url(x)'), null);
  assert.equal(html('<p><span style="color:red;x:expression(1)">a</span><script>b</script><img src=x onerror=y></p>'), '<p>a</p>');
});
test('embeds: only the real players, never a look-alike host', () => {
  assert.equal(mediaInfo('//www.youtube.com/embed/abc').kind, 'video');
  for (const bad of ['https://evil.com/youtube.com/embed/a', 'https://spotify.com.evil.com/embed/track/a', 'javascript:alert(1)//.png', null]) assert.equal(mediaInfo(bad).kind, 'unknown');
});
test('text and attributes are escaped', () => {
  const out = renderDoc(parseDoc({ type: 'doc', content: [convertBlock({ ref: '"><script>', heRef: '<b>', text: { he: 'א', en: 'a &lt;script&gt;' }, options: { sourcePrefix: '1' }, title: 'a & b' }, 1)!] }));
  assert.doesNotMatch(out, /<script|<b>/); assert.match(out, /a &amp; b/);
});
test('line breaks and spaces behave as in a browser', () => {
  assert.equal(html('a<br>b<br>'), '<p>a<br>b</p>');
  assert.equal(html('<p>  a \n b </p><p> </p><p>c</p>'), '<p>a b</p><p>c</p>');
  assert.equal(html('<b>a </b> b'), '<p><b>a </b>b</p>');
});
test('repeated or missing block numbers: the first keeps it, the rest get unused ones', () => {
  const s = convertSheet({ id: 1, nextNode: 3, title: 't', sources: [{ node: 5, outsideText: 'a' }, { node: 5, outsideText: 'b' }, { outsideText: 'c' }, { node: 2 }] });
  assert.deepEqual(s.doc.content!.map((b) => b.attrs!.node), [5, 6, 7]); assert.equal(s.nextNode > 7, true);
});
test('fields with no home in the new format are kept, not dropped', () => {
  const b = convertBlock({ outsideText: 'a', mystery: { x: 1 }, options: { odd: 'y' } }, 1)!;
  assert.deepEqual(b.attrs!.legacy, { mystery: { x: 1 }, options: { odd: 'y' } });
});
test('broken sheets still convert', () => {
  for (const sources of [undefined, null, [], [null, 3, {}], [{ ref: 'Genesis 1:1', text: null }], [{ media: null }], [{ outsideText: null }], [{ comment: 5 }]]) parseDoc(convertSheet({ id: 1, title: null, sources }).doc);
});
test('library links', () => assert.equal(refPath('Rashi on Genesis 1:1:1-2'), '/Rashi_on_Genesis.1.1.1-2'));
test('a contributor keeps their credit and link', () => {
  const s = convertSheet({ id: 1, title: 't', sources: [{ node: 1, outsideText: 'a', addedBy: 7, userLink: "<a href='/profile/x-y'>X Y</a>" }] });
  assert.match(renderDoc(parseDoc(s.doc), s.contributors), /Added by: <a href="https:\/\/voices\.sefaria\.org\/profile\/x-y">X Y<\/a>/);
});
test('a citation ending in spaces or a comma does not hang the page', { timeout: 5000 }, () => {
  for (const ref of ['Shulchan Arukh, Yoreh De    ', 'Genesis, ', ' ', ',']) assert.match(colourOf(ref), /^#/);
  assert.equal(colourOf('Genesis  '), colourOf('Genesis'));
});
test('a hand-made save cannot put markup on the page', () => {
  const page = (attrs: any, content: any[] = []) => renderDoc(parseDoc({ type: 'doc', content: [{ type: 'textBlock', attrs: { node: 1, ...attrs }, content: [{ type: 'paragraph', content }] }] }));
  assert.match(page({ kind: '"><script>alert(1)</script>' }), /^<section id="n1" class="block text">/);
  assert.match(page({ kind: 'comment' }), /class="block comment"/);
  const link = page({}, [{ type: 'text', text: 'a', marks: [{ type: 'link', attrs: { href: '/x', name: 'one\u0001two' } }] }]);
  assert.match(link, /<a href="\/x" id="onetwo">a<\/a>/);
});
test('a citation must be a short text', () => {
  const doc = (ref: any) => ({ type: 'doc', content: [{ type: 'source', attrs: { node: 1, ref } }] });
  parseDoc(doc('Genesis 1:1')); parseDoc(doc(null));
  for (const ref of ['a '.repeat(300), 7, {}]) assert.throws(() => parseDoc(doc(ref)), /not a citation/);
});
