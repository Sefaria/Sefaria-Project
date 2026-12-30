import { Editor, Extension, type NodeViewRendererProps } from '@tiptap/core';
import { UndoRedo, Dropcursor, Gapcursor } from '@tiptap/extensions';
import { Node as PMNode, Slice } from '@tiptap/pm/model';
import { NodeSelection, Plugin, PluginKey, TextSelection } from '@tiptap/pm/state';
import { Decoration, DecorationSet } from '@tiptap/pm/view';
import { extensions } from '../shared/schema.ts';
import { convertBlock, htmlToBlocks } from '../shared/convert.ts';
import { eachDir } from '../shared/dir.ts';
import { mediaInfo } from '../shared/text.ts';
import type { Sheet } from '../shared/types.ts';
import './editor.css';

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const h = (tag: string, props: Record<string, any> = {}, ...kids: (Node | string)[]) => { const e = document.createElement(tag); for (const k in props) k in e ? ((e as any)[k] = props[k]) : e.setAttribute(k, props[k]); e.append(...kids); return e; };
const sheet: Sheet & { base: string; colours: Record<string, string> } = JSON.parse($('sheet').textContent!);
let nextNode = sheet.nextNode;
const emptyPara = { type: 'paragraph' };

// ---- Blocks: move, indent, delete
type GetPos = () => number | undefined;
function moveBlock(getPos: GetPos, by: -1 | 1) {
  const { state, view } = editor, pos = getPos(); if (pos === undefined) return;
  const $pos = state.doc.resolve(pos), i = $pos.index(), node = state.doc.child(i), other = i + by;
  if (other < 0 || other >= state.doc.childCount) return;
  const to = by < 0 ? pos - state.doc.child(other).nodeSize : pos + state.doc.child(other).nodeSize;
  view.dispatch(state.tr.delete(pos, pos + node.nodeSize).insert(to, node).scrollIntoView());
}
function setAttr(getPos: GetPos, attrs: Record<string, unknown>) {
  const pos = getPos(); if (pos === undefined) return;
  const { state, view } = editor; view.dispatch(state.tr.setNodeMarkup(pos, undefined, { ...state.doc.nodeAt(pos)!.attrs, ...attrs }));
}
function removeBlock(getPos: GetPos) {
  const pos = getPos(); if (pos === undefined) return;
  const { state, view } = editor, n = state.doc.nodeAt(pos)!, tr = state.tr;
  if (state.doc.childCount === 1) tr.replaceWith(pos, pos + n.nodeSize, state.schema.nodeFromJSON({ type: 'textBlock', content: [emptyPara] })); else tr.delete(pos, pos + n.nodeSize);
  view.dispatch(tr); view.focus();
}

/** Frame around every block. The header is not part of the document, so it cannot be edited or copied by accident. */
function blockView({ node, getPos }: NodeViewRendererProps) {
  const gp = getPos as GetPos;
  const btn = (label: string, text: string, run: () => void) => h('button', { type: 'button', title: label, 'aria-label': label, textContent: text, onclick: run });
  const head = h('div', { className: 'blockHead', contentEditable: 'false' }), body = h('div', { className: 'body' });
  const tools = h('div', { className: 'blockTools', contentEditable: 'false' },
    h('span', { className: 'grip', title: 'Drag to move', 'data-drag-handle': '', textContent: '⠿' }),
    btn('Move up', '↑', () => moveBlock(gp, -1)), btn('Move down', '↓', () => moveBlock(gp, 1)),
    btn('Indent less', '⇤', () => setAttr(gp, { indent: Math.max(0, cur.attrs.indent - 1) })), btn('Indent more', '⇥', () => setAttr(gp, { indent: Math.min(3, cur.attrs.indent + 1) })),
    ...(node.type.name === 'source' ? [btn('Stacked or side by side', '◫', () => setAttr(gp, { layout: cur.attrs.layout === 'sideBySide' ? 'stacked' : 'sideBySide' }))] : []),
    btn('Delete block', '✕', () => removeBlock(gp)));
  const dom = h('section', {}, tools, head, body);
  let cur = node, shown = '';
  const draw = (n: PMNode) => {
    cur = n; const a = n.attrs, t = n.type.name;
    dom.className = `block ${t === 'source' ? (a.ref ? 'source' : 'bitext') : t === 'media' ? 'media' : a.kind}${a.indent ? ' in' + a.indent : ''}${dom.classList.contains('ProseMirror-selectednode') ? ' ProseMirror-selectednode' : ''}`;
    if (a.ref) dom.style.setProperty('--cat', sheet.colours[a.ref] ?? null);
    body.className = 'body' + (t === 'source' ? ' panes' : '') + (a.layout === 'sideBySide' ? ' side' : '');
    const key = JSON.stringify([a.ref, a.heRef, a.title, a.src]); if (key === shown) return; shown = key;
    head.replaceChildren();
    if (t === 'source' && a.ref) {
      const title = h('input', { className: 'sourceTitle', value: a.title ?? '', placeholder: 'Add a title…', 'aria-label': 'Source title', dir: 'auto', onchange: () => setAttr(gp, { title: title.value.trim() || null }) }) as HTMLInputElement;
      head.append(title, h('cite', { className: 'ref' }, h('span', { textContent: a.ref }), h('span', { textContent: a.heRef ?? '', lang: 'he', dir: 'rtl' })));
    }
    if (t === 'media') {
      const { kind, url, height } = mediaInfo(a.src);
      head.append(kind === 'image' ? h('img', { src: url, alt: '' }) : kind === 'audio' ? h('audio', { src: url, controls: true }) : kind === 'unknown' ? h('p', { className: 'missing', textContent: 'This media can’t be shown.' })
        : h('div', kind === 'video' ? { className: 'video' } : {}, h('iframe', { src: url, title: 'Media', loading: 'lazy', ...(height ? { height: String(height) } : {}) })));
    }
  };
  draw(node);
  return {
    dom, contentDOM: body,
    update: (n: PMNode) => { if (n.type !== cur.type) return false; draw(n); return true; },
    stopEvent: (e: Event) => { const t = e.target as HTMLElement; return !!t.closest?.('.blockHead') || (!!t.closest?.('.blockTools') && !t.closest('.grip')); },
    ignoreMutation: (m: any) => m.type !== 'selection' && !body.contains(m.target),
  };
}

const Sheets = Extension.create({
  name: 'sheets', priority: 200,
  addKeyboardShortcuts() {
    const list = () => this.editor.isActive('listItem');
    return {
      Enter: () => {
        const { $from, empty } = this.editor.state.selection;
        if (empty && list() && $from.parent.childCount === 0) return this.editor.commands.liftListItem('listItem');
        return list() && this.editor.commands.splitListItem('listItem');
      },
      Tab: () => { if (list()) this.editor.commands.sinkListItem('listItem'); else nextPane(1); return true; },
      'Shift-Tab': () => { if (list()) this.editor.commands.liftListItem('listItem'); else nextPane(-1); return true; },
      'Mod-Enter': () => { addBlock({ type: 'textBlock', content: [emptyPara] }); return true; },
      // Leave the editor with the keyboard: Tab is used for lists and for moving between Hebrew and English.
      Escape: () => { this.editor.commands.blur(); $('toolbar').querySelector('button')!.focus(); return true; },
      Backspace: () => {
        const { $from, empty } = this.editor.state.selection;
        // An empty text block disappears on Backspace; a source never does by accident.
        if (!empty || $from.depth !== 2 || $from.node(1).type.name !== 'textBlock' || $from.node(1).childCount !== 1 || $from.parent.content.size || this.editor.state.doc.childCount === 1) return false;
        removeBlock(() => $from.before(1)); return true;
      },
    };
  },
  addProseMirrorPlugins() {
    return [
      new Plugin({
        key: new PluginKey('dir'),
        state: {
          init: (_, s) => dirs(s.doc),
          apply: (tr, old) => (tr.docChanged ? dirs(tr.doc) : old),
        },
        props: { decorations(s) { return this.getState(s); } },
      }),
      // Every block needs its own number. New, split and pasted blocks get fresh ones; existing blocks keep theirs.
      new Plugin({
        key: new PluginKey('nodeNumbers'),
        appendTransaction: (trs, before, s) => {
          if (!trs.some((t) => t.docChanged)) return null;
          const was = new Set<PMNode>(); before.doc.forEach((n) => { was.add(n); });
          const count = new Map<number, number>(); s.doc.forEach((n) => { count.set(n.attrs.node, (count.get(n.attrs.node) ?? 0) + 1); });
          const kept = new Set<number>(); let tr = s.tr, changed = false;
          s.doc.forEach((n) => { if (was.has(n) && n.attrs.node != null) kept.add(n.attrs.node); });
          const seen = new Set<number>();
          s.doc.forEach((n, pos) => {
            const id = n.attrs.node, clash = id != null && count.get(id)! > 1 && (seen.has(id) || (kept.has(id) && !was.has(n)));
            if (id == null || clash) { tr = tr.setNodeAttribute(pos, 'node', nextNode++); changed = true; } else seen.add(id);
          });
          return changed ? tr : null;
        },
      }),
    ];
  },
});
/** Moves the cursor to the next or previous text area: Hebrew, English, next block. */
function nextPane(by: 1 | -1) {
  const { state, view } = editor, spots: number[] = [];
  state.doc.descendants((n, p) => { if (/^(heText|enText|textBlock)$/.test(n.type.name)) { spots.push(p + 1); return false; } return true; });
  const to = spots[spots.findLastIndex((p) => p <= state.selection.from) + by];
  if (to !== undefined) view.dispatch(state.tr.setSelection(TextSelection.near(state.doc.resolve(to))).scrollIntoView());
}
function dirs(doc: PMNode) {
  const out: Decoration[] = [];
  eachDir(doc, (n, dir, pos) => out.push(Decoration.node(pos, pos + n.nodeSize, { dir })));
  return DecorationSet.create(doc, out);
}

/** Pasted HTML goes through the same converter as old sheets, so Word and Google Docs come in clean. */
function paste(html: string): Slice | null {
  if (/data-pm-slice/.test(html)) return null; // copied from a sheet: keep it exactly
  const blocks = htmlToBlocks(html, { paste: true });
  return blocks.length ? new Slice(PMNode.fromJSON(editor.schema, { type: 'textBlock', content: blocks }).content, blocks[0].type === 'paragraph' ? 1 : 0, blocks.at(-1)!.type === 'paragraph' ? 1 : 0) : null;
}

const editor = new Editor({
  element: $('editor'),
  extensions: [...extensions.map((e) => (/^(source|textBlock|media)$/.test(e.name) ? (e as any).extend({ addNodeView: () => blockView }) : e)), Sheets, UndoRedo, Dropcursor, Gapcursor],
  content: sheet.doc,
  // A document that does not fit is reported, not quietly trimmed.
  enableContentCheck: true,
  onContentError: ({ error }) => { say('This sheet could not be opened safely, so editing is off.', true); console.error(error); editor?.setEditable(false); blocked = true; },
  editorProps: {
    attributes: { 'aria-label': 'Sheet', role: 'textbox', 'aria-multiline': 'true' },
    handlePaste: (view, event) => {
      const slice = paste(event.clipboardData?.getData('text/html') ?? '');
      if (!slice) return false;
      const tr = view.state.tr, after = view.state.doc.content.size - view.state.selection.to;
      tr.replaceSelection(slice);
      // Look backwards for the cursor. After a pasted list, ProseMirror's default would put it in the next source.
      tr.setSelection(TextSelection.near(tr.doc.resolve(tr.doc.content.size - after), -1));
      view.dispatch(tr.scrollIntoView().setMeta('paste', true)); return true;
    },
  },
  onUpdate: () => changed(),
  onTransaction: () => drawToolbar(),
});

// ---- Saving. Nothing is sent until the author changes something, and one save finishes before the next starts.
let revision = sheet.revision, dirty = false, saving = false, blocked = false, timer = 0;
const say = (t: string, bad = false) => { const s = $('status'); s.textContent = t; s.classList.toggle('bad', bad); };
function changed() { dirty = true; if (blocked) return; say('Editing…'); clearTimeout(timer); timer = window.setTimeout(saveNow, 900); }
async function saveNow() {
  if (saving || blocked || !dirty) return;
  saving = true; dirty = false; say('Saving…');
  try {
    const r = await fetch(`${sheet.base}/api/sheets/${sheet.id}`, { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ base: revision, title: title.value, summary: summary.value, doc: editor.getJSON() }) });
    const j = await r.json();
    if (r.status === 409) { blocked = true; dirty = true; say('This sheet was changed in another window. Your changes here are not saved. Copy what you need, then reload.', true); return; }
    if (!r.ok) throw new Error(j.error);
    revision = j.revision; say('Saved');
  } catch (e) { dirty = true; say('Not saved. Trying again…', true); clearTimeout(timer); timer = window.setTimeout(saveNow, 4000); return; }
  finally { saving = false; }
  if (dirty) changed();
}
window.addEventListener('beforeunload', (e) => { if (dirty || saving) e.preventDefault(); });

const title = $<HTMLTextAreaElement>('title'), summary = $<HTMLTextAreaElement>('summary');
for (const t of [title, summary]) { const fit = () => { t.style.height = 'auto'; t.style.height = t.scrollHeight + 'px'; }; t.addEventListener('input', () => { fit(); changed(); }); fit(); document.fonts?.ready.then(fit); }
title.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); editor.commands.focus('start'); } });

// ---- Adding blocks
function addBlock(json: any) {
  const { state, view } = editor, $f = state.selection.$from;
  const pos = $f.depth ? $f.after(1) : state.selection instanceof NodeSelection ? state.selection.to : state.doc.content.size;
  const node = PMNode.fromJSON(state.schema, json); node.check();
  const tr = state.tr.insert(pos, node); tr.setSelection(TextSelection.near(tr.doc.resolve(pos + 1))); view.dispatch(tr.scrollIntoView()); view.focus();
}
async function ask(label: string, value = ''): Promise<string | null> {
  const input = h('input', { value, 'aria-label': label, dir: 'auto' }) as HTMLInputElement;
  const d = h('dialog', {}, h('form', { method: 'dialog' }, h('label', {}, label, input), h('div', { className: 'row' }, h('button', { value: 'no', formNoValidate: true, textContent: 'Cancel' }), h('button', { value: 'ok', className: 'primary', textContent: 'OK' })))) as HTMLDialogElement;
  // Enter must submit OK, not the first button.
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); d.close('ok'); } });
  document.body.append(d); d.showModal(); input.select();
  return new Promise((done) => d.addEventListener('close', () => { d.remove(); done(d.returnValue === 'ok' ? input.value.trim() : null); }));
}
async function addSource() {
  const q = await ask('Source, in English or Hebrew (for example: Genesis 1:1 or בראשית א א)'); if (!q) return;
  const before = $('status').textContent!; say('Finding source…');
  try {
    const t = await (await fetch(sheet.base + '/api/lookup?ref=' + encodeURIComponent(q))).json(); if (t.error) throw new Error(t.error);
    // The same converter again, so a new source is identical to one that came from an old sheet.
    const b = convertBlock({ ref: t.ref, heRef: t.heRef, text: { he: t.he, en: t.en } }, 0)!; delete b.attrs!.node;
    sheet.colours[t.ref] = t.colour; say(before); addBlock(b);
  } catch (e) { say(`Couldn’t add “${q}”: ${(e as Error).message}`, true); }
}
function embedUrl(u: string) {
  const yt = /(?:youtube\.com\/(?:watch\?(?:.*&)?v=|shorts\/|embed\/)|youtu\.be\/)([\w-]{6,})/.exec(u); if (yt) return 'https://www.youtube.com/embed/' + yt[1];
  const vm = /vimeo\.com\/(\d+)/.exec(u); if (vm) return 'https://player.vimeo.com/video/' + vm[1];
  const sp = /open\.spotify\.com\/(?:embed\/)?(\w+)\/(\w+)/.exec(u); if (sp) return `https://open.spotify.com/embed/${sp[1]}/${sp[2]}`;
  if (/^https:\/\/soundcloud\.com\//.test(u)) return 'https://w.soundcloud.com/player/?url=' + encodeURIComponent(u);
  return u;
}
async function addMedia() {
  const u = await ask('Link to an image, YouTube, Vimeo, Spotify, SoundCloud or MP3'); if (!u) return;
  const src = embedUrl(u); if (mediaInfo(src).kind === 'unknown') return say('That link isn’t an image or a supported player.', true);
  addBlock({ type: 'media', attrs: { src }, content: [{ type: 'enText', content: [emptyPara] }] });
}
async function link() {
  const href = await ask('Link address (leave empty to remove)', editor.getAttributes('link').href ?? ''); if (href === null) return;
  const c = editor.chain().focus().extendMarkRange('link'); (href ? c.setMark('link', { href: /^[a-z]+:|^[/#]/i.test(href) ? href : 'https://' + href }) : c.unsetMark('link')).run();
}

// ---- Toolbar
/** Forces the direction of the paragraphs, headings and lists in the selection; pressing it again returns them to automatic. */
function setDir(dir: 'rtl' | 'ltr') {
  const { state, view } = editor, { from, to } = state.selection; let tr = state.tr; const off = dirIs(dir);
  state.doc.nodesBetween(from, to, (n, pos) => { if ('dir' in n.attrs) tr = tr.setNodeAttribute(pos, 'dir', off ? null : dir); });
  view.dispatch(tr); view.focus();
}
const dirIs = (dir: string) => { const { $from } = editor.state.selection; return $from.parent.attrs.dir === dir; };
type Tool = [string, string, () => unknown, (() => boolean)?];
const mk = (label: string, text: string, name: string): Tool => [label, text, () => editor.chain().focus().toggleMark(name).run(), () => editor.isActive(name)];
const TOOLS: (Tool | null)[] = [
  ['Undo', '↶', () => editor.chain().focus().undo().run()], ['Redo', '↷', () => editor.chain().focus().redo().run()], null,
  mk('Bold', 'B', 'bold'), mk('Italic', 'I', 'italic'), mk('Underline', 'U', 'underline'), ['Link', '🔗', link, () => editor.isActive('link')], null,
  ['Heading', 'H', () => editor.chain().focus().toggleNode('heading', 'paragraph').run(), () => editor.isActive('heading')],
  ['Bulleted list', '•', () => editor.chain().focus().toggleList('bulletList', 'listItem').run(), () => editor.isActive('bulletList')],
  ['Numbered list', '1.', () => editor.chain().focus().toggleList('orderedList', 'listItem').run(), () => editor.isActive('orderedList')],
  ['Quote', '❝', () => editor.chain().focus().toggleWrap('blockquote').run(), () => editor.isActive('blockquote')], null,
  ['Left to right', 'A→', () => setDir('ltr'), () => dirIs('ltr')], ['Right to left', '←א', () => setDir('rtl'), () => dirIs('rtl')], null,
  ['Add source', '+ Source', addSource], ['Add text', '+ Text', () => addBlock({ type: 'textBlock', content: [emptyPara] })],
  ['Add bilingual text', '+ א/A', () => addBlock({ type: 'source', content: [{ type: 'heText', content: [emptyPara] }, { type: 'enText', content: [emptyPara] }] })],
  ['Add media', '+ Media', addMedia],
];
const buttons: [HTMLElement, () => boolean][] = [];
for (const t of TOOLS) {
  if (!t) { $('toolbar').append(h('i', { className: 'sep' })); continue; }
  const b = h('button', { type: 'button', title: t[0], 'aria-label': t[0], textContent: t[1], onmousedown: (e: Event) => e.preventDefault(), onclick: t[2] });
  if (t[3]) buttons.push([b, t[3]]);
  $('toolbar').append(b);
}
function drawToolbar() { for (const [b, on] of buttons) b.setAttribute('aria-pressed', String(on())); }
drawToolbar();
Object.assign(window, { editor }); // for the tests
