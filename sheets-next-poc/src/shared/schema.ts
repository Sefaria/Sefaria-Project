// The sheet document. One definition, used by the browser editor, the server renderer and the converter.
//
//   doc > ( source | textBlock | media )+
//   source    = a library text, or an author's own bilingual text when ref is null; holds a heText and/or enText pane
//   textBlock = an author's text (kind: text) or comment (kind: comment)
//   Every one of these keeps its legacy `node` number, so /sheets/123.4 links, highlights and history stay valid.
import { Mark, Node, getSchema, mergeAttributes } from '@tiptap/core';
import { safeColor, safeHref } from './text.ts';

const DOC = 'sheetBlock+';

/** A structured attribute: stored in the document as JSON, and in copied HTML as data-<name>. */
const data = (name: string, dflt: unknown = null) => ({
  default: dflt,
  parseHTML: (el: HTMLElement) => { const v = el.getAttribute('data-' + name); try { return v === null ? dflt : JSON.parse(v); } catch { return dflt; } },
  renderHTML: (a: Record<string, unknown>) => (a[name] === dflt || a[name] == null ? {} : { ['data-' + name]: JSON.stringify(a[name]) }),
});
const blockAttrs = () => ({
  node: data('node'), indent: data('indent', 0), prefix: data('prefix'), addedBy: data('addedBy'),
  // Anything the converter has no home for. Never shown, never lost.
  legacy: data('legacy'),
});

const Doc = Node.create({ name: 'doc', topNode: true, content: DOC });
const Text = Node.create({ name: 'text', group: 'inline' });

const Source = Node.create({
  name: 'source', group: 'sheetBlock', content: 'heText? enText?', isolating: true, defining: true, draggable: true,
  addAttributes: () => ({ ...blockAttrs(), ref: data('ref'), heRef: data('heRef'), title: data('title'), refPrefixHe: data('refPrefixHe'), refPrefixEn: data('refPrefixEn'), layout: data('layout'), language: data('language') }),
  parseHTML: () => [{ tag: 'section[data-block=source]' }],
  renderHTML: ({ HTMLAttributes }) => ['section', mergeAttributes({ 'data-block': 'source' }, HTMLAttributes), 0],
});
const pane = (name: string, lang: 'he' | 'en') => Node.create({
  name, content: 'block+', isolating: true, defining: true,
  parseHTML: () => [{ tag: `div[data-pane=${lang}]` }],
  renderHTML: () => ['div', { 'data-pane': lang, class: 'pane ' + lang, lang, dir: lang === 'he' ? 'rtl' : 'ltr' }, 0],
});
const TextBlock = Node.create({
  name: 'textBlock', group: 'sheetBlock', content: 'block+', isolating: true, defining: true, draggable: true,
  addAttributes: () => ({ ...blockAttrs(), kind: data('kind', 'text') }),
  parseHTML: () => [{ tag: 'section[data-block=text]' }],
  renderHTML: ({ HTMLAttributes }) => ['section', mergeAttributes({ 'data-block': 'text' }, HTMLAttributes), 0],
});
const Media = Node.create({
  name: 'media', group: 'sheetBlock', content: 'heText? enText?', isolating: true, defining: true, draggable: true, // the panes are captions
  addAttributes: () => ({ ...blockAttrs(), src: data('src', '') }),
  parseHTML: () => [{ tag: 'section[data-block=media]' }],
  renderHTML: ({ HTMLAttributes }) => ['section', mergeAttributes({ 'data-block': 'media' }, HTMLAttributes), 0],
});

// ---- Rich text inside a block. `dir` is null unless the author forced it; otherwise direction is computed (see dir.ts).
const dir = { default: null, parseHTML: (el: HTMLElement) => el.getAttribute('data-dir'), renderHTML: (a: any) => (a.dir === 'rtl' || a.dir === 'ltr' ? { dir: a.dir, 'data-dir': a.dir } : {}) };
const align = {
  default: null, parseHTML: (el: HTMLElement) => el.style.textAlign || null,
  renderHTML: (a: any) => (/^(left|right|center)$/.test(a.align) ? { style: 'text-align:' + a.align } : {}),
};
const rich = (name: string, tag: string, content: string, extra: Record<string, any> = {}, attrs: Record<string, any> = {}) => Node.create({
  name, group: 'block', content, ...extra,
  addAttributes: () => ({ dir, ...attrs }),
  parseHTML: () => [{ tag, ...(extra.whitespace === 'pre' ? { preserveWhitespace: 'full' as const } : {}) }],
  renderHTML: ({ HTMLAttributes }) => [tag, HTMLAttributes, 0],
});
const Paragraph = rich('paragraph', 'p', 'inline*', { priority: 1000 }, { align });
// Rendered as h2 because the sheet's own title is the page's single h1.
const Heading = Node.create({
  name: 'heading', group: 'block', content: 'inline*', defining: true, addAttributes: () => ({ dir, align }),
  parseHTML: () => ['h1', 'h2', 'h3', 'h4', 'h5', 'h6'].map((tag) => ({ tag })),
  renderHTML: ({ HTMLAttributes }) => ['h2', HTMLAttributes, 0],
});
const Blockquote = rich('blockquote', 'blockquote', 'block+', { defining: true });
const Pre = rich('preformatted', 'pre', 'inline*', { whitespace: 'pre', defining: true });
const BulletList = rich('bulletList', 'ul', 'listItem+', { group: 'block list' });
const OrderedList = rich('orderedList', 'ol', 'listItem+', { group: 'block list' });
const ListItem = Node.create({ name: 'listItem', content: 'block+', defining: true, parseHTML: () => [{ tag: 'li' }], renderHTML: () => ['li', 0] });
const Table = Node.create({
  name: 'table', group: 'block', content: 'tableRow+', isolating: true, addAttributes: () => ({ dir }),
  parseHTML: () => [{ tag: 'table' }], renderHTML: ({ HTMLAttributes }) => ['table', HTMLAttributes, ['tbody', 0]],
});
const TableRow = Node.create({ name: 'tableRow', content: 'tableCell+', parseHTML: () => [{ tag: 'tr' }], renderHTML: () => ['tr', 0] });
const TableCell = Node.create({
  name: 'tableCell', content: 'block+', isolating: true,
  addAttributes: () => ({
    header: { default: false, parseHTML: (el: HTMLElement) => el.tagName === 'TH', renderHTML: () => ({}) },
    colspan: { default: 1, parseHTML: (el: HTMLElement) => Number(el.getAttribute('colspan')) || 1, renderHTML: (a: any) => (Number(a.colspan) > 1 ? { colspan: Number(a.colspan) } : {}) },
  }),
  parseHTML: () => [{ tag: 'td' }, { tag: 'th' }],
  renderHTML: ({ node, HTMLAttributes }) => [node.attrs.header ? 'th' : 'td', HTMLAttributes, 0],
});
const Rule = Node.create({ name: 'horizontalRule', group: 'block', parseHTML: () => [{ tag: 'hr' }], renderHTML: () => ['hr'] });
const HardBreak = Node.create({
  name: 'hardBreak', group: 'inline', inline: true, selectable: false, linebreakReplacement: true,
  parseHTML: () => [{ tag: 'br' }], renderHTML: () => ['br'], renderText: () => '\n',
  addKeyboardShortcuts() { return { 'Shift-Enter': () => this.editor.commands.insertContent({ type: this.name }) }; },
});
const Footnote = Node.create({
  name: 'footnote', group: 'inline', inline: true, content: 'text*', atom: true,
  addAttributes: () => ({ marker: data('marker', '*') }),
  parseHTML: () => [{ tag: 'span[data-footnote]', contentElement: 'i' }],
  renderHTML: ({ node, HTMLAttributes }) => ['span', { 'data-footnote': '', ...HTMLAttributes }, ['sup', { contenteditable: 'false' }, String(node.attrs.marker)], ['i', 0]],
});

const mark = (name: string, tag: string, also: string[] = [], keys: string[] = []) => Mark.create({
  name, parseHTML: () => [tag, ...also].map((t) => ({ tag: t })), renderHTML: () => [tag, 0],
  addKeyboardShortcuts() { return Object.fromEntries(keys.map((k) => [k, () => this.editor.commands.toggleMark(name)])); },
});
const Link = Mark.create({
  name: 'link', inclusive: false, priority: 1000,
  addAttributes: () => ({ href: { default: null }, name: { default: null }, dataRef: { default: null, parseHTML: (el: HTMLElement) => el.getAttribute('data-ref'), renderHTML: () => ({}) } }),
  parseHTML: () => [{ tag: 'a' }],
  renderHTML: ({ mark: m }) => {
    const href = safeHref(m.attrs.href), out: Record<string, string> = {};
    if (href) { out.href = href; if (!/^[#/]/.test(href)) out.rel = 'noopener nofollow ugc'; }
    if (m.attrs.name) out.id = String(m.attrs.name);
    if (m.attrs.dataRef) out['data-ref'] = String(m.attrs.dataRef);
    return ['a', out, 0];
  },
});
const colour = (name: string, css: string, prop: 'color' | 'backgroundColor') => Mark.create({
  name, addAttributes: () => ({ color: { default: null, parseHTML: (el: HTMLElement) => safeColor(el.style[prop]), renderHTML: (a: any) => { const c = safeColor(a.color); return c ? { style: `${css}:${c}` } : {}; } } }),
  parseHTML: () => [{ tag: 'span', consuming: false, getAttrs: (el: any) => (safeColor(el.style[prop]) ? null : false) }],
  renderHTML: ({ HTMLAttributes }) => ['span', HTMLAttributes, 0],
});

export const extensions = [
  Doc, Source, pane('heText', 'he'), pane('enText', 'en'), TextBlock, Media,
  Paragraph, Heading, Blockquote, Pre, BulletList, OrderedList, ListItem, Table, TableRow, TableCell, Rule, HardBreak, Footnote, Text,
  Link, mark('bold', 'b', ['strong'], ['Mod-b']), mark('italic', 'i', ['em'], ['Mod-i']), mark('underline', 'u', [], ['Mod-u']),
  mark('strike', 's', ['strike', 'del']), mark('superscript', 'sup'), mark('small', 'small'), mark('big', 'big'),
  colour('textColor', 'color', 'color'), colour('highlight', 'background-color', 'backgroundColor'),
];
export const schema = getSchema(extensions);
