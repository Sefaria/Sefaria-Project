// The editing canvas: TipTap with the C4 schema inside `.dp-markdown`, so article.css styles it as the public page
// (PLAN §2.11 "Edit shows TipTap with article.css"), a formatting toolbar and the "/" menu.
import type { Editor, JSONContent } from '@tiptap/core';
import { NodeSelection, Selection } from '@tiptap/pm/state';
import { EditorContent, useEditor } from '@tiptap/react';
import { BubbleMenu } from '@tiptap/react/menus';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { LOAD_META, dirtyKey } from '../markdown/dirty';
import { canvasExtensions } from './extensions';
import { filterSlashItems, slashQuery, type SlashItem, type SlashQuery } from './slash';
import { SlashMenu } from './SlashMenu';
import { Icon } from '../../reference/ui/icons';
import { PromptDialog } from '../ui/Dialog';
import { addColumn, addRow, deleteColumn, deleteRow, tableAt } from './table';
import styles from './Canvas.module.css';

export interface CanvasProps {
  /** The document to edit (from `parseMarkdown`). A new value replaces the document. */
  content: JSONContent;
  /** Accessible name of the editable region. */
  label: string;
  onReady?(editor: Editor): void;
  onChange?(editor: Editor): void;
}

interface MenuState {
  query: SlashQuery;
  items: SlashItem[];
  active: number;
  position: { top: number; left: number } | null;
}

function caretPosition(editor: Editor, pos: number): MenuState['position'] {
  try {
    const coords = editor.view.coordsAtPos(pos);
    const box = editor.view.dom.getBoundingClientRect();
    return { top: coords.bottom - box.top + 4, left: coords.left - box.left };
  } catch {
    return null; // no layout (tests)
  }
}

// Outside the component: BubbleMenu re-registers its plugin (a transaction, so a re-render) whenever this changes.
function showBubble({ editor, state }: { editor: Editor; state: Editor['state'] }): boolean {
  const { selection } = state;
  return (
    editor.isEditable && !selection.empty && !(selection instanceof NodeSelection) && !editor.isActive('codeBlock')
  );
}

export function Canvas({ content, label, onReady, onChange }: CanvasProps) {
  const menuId = useId();
  const [menu, setMenu] = useState<MenuState | null>(null);
  const menuRef = useRef<MenuState | null>(null);
  const dismissed = useRef<number | null>(null);
  const callbacks = useRef({ onReady, onChange });
  useEffect(() => {
    callbacks.current = { onReady, onChange };
  });
  const [, setTick] = useState(0);
  const [linkFor, setLinkFor] = useState<{ from: number; to: number } | null>(null);
  const editorRef = useRef<Editor | null>(null);

  const updateMenu = useCallback((editor: Editor) => {
    const query = slashQuery(editor.state);
    if (!query || dismissed.current === query.range.from) {
      if (!query) dismissed.current = null;
      menuRef.current = null;
      setMenu(null);
      return;
    }
    const items = filterSlashItems(query.query);
    const position = caretPosition(editor, query.range.from);
    const previous = menuRef.current;
    const active =
      previous && previous.query.range.from === query.range.from
        ? Math.min(previous.active, Math.max(items.length - 1, 0))
        : 0;
    const next = { query, items, active, position };
    menuRef.current = next;
    setMenu(next);
  }, []);

  const pick = useCallback((editor: Editor, item: SlashItem) => {
    const current = menuRef.current;
    if (!current) return;
    menuRef.current = null;
    setMenu(null);
    item.run(editor, current.query.range);
  }, []);

  const editor = useEditor({
    extensions: canvasExtensions(),
    content,
    immediatelyRender: true,
    // TipTap would inject a <style> element, which the CSP forbids (style-src 'self'); its rules are in editor.css.
    injectCSS: false,
    shouldRerenderOnTransaction: false,
    editorProps: {
      attributes: {
        'aria-label': label,
        'aria-multiline': 'true',
        role: 'textbox',
        class: styles.prose ?? '',
      },
      handleKeyDown: (view, event) => {
        // Ctrl/Cmd+Home and +End go to the document's start and end through the editor's own selection. Left to
        // the browser, the caret move is undone when it comes within ProseMirror's post-focus selection restore
        // (20 ms after focus), so a quick Ctrl+End after focusing typed at the start instead (DEV-EDIT-024/026/027).
        if (
          (event.ctrlKey || event.metaKey) &&
          !event.shiftKey &&
          !event.altKey &&
          (event.key === 'End' || event.key === 'Home')
        ) {
          const { doc, tr } = view.state;
          const target = event.key === 'End' ? Selection.atEnd(doc) : Selection.atStart(doc);
          view.dispatch(tr.setSelection(target).scrollIntoView());
          return true;
        }
        const current = menuRef.current;
        if (!current) return false;
        const count = current.items.length;
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
          if (!count) return true;
          const step = event.key === 'ArrowDown' ? 1 : -1;
          const next = { ...current, active: (current.active + step + count) % count };
          menuRef.current = next;
          setMenu(next);
          return true;
        }
        if (event.key === 'Enter' || event.key === 'Tab') {
          const item = current.items[current.active];
          if (!item || !editorRef.current) return false;
          pick(editorRef.current, item);
          return true;
        }
        if (event.key === 'Escape') {
          dismissed.current = current.query.range.from;
          menuRef.current = null;
          setMenu(null);
          view.focus();
          return true;
        }
        return false;
      },
    },
    onTransaction: ({ editor: e, transaction }) => {
      updateMenu(e);
      setTick((n) => n + 1);
      // Loading a page into the canvas is not an edit.
      if (transaction.docChanged && transaction.getMeta(dirtyKey) !== LOAD_META) callbacks.current.onChange?.(e);
    },
  });
  useEffect(() => {
    editorRef.current = editor;
    if (editor) callbacks.current.onReady?.(editor);
  }, [editor]);

  const loaded = useRef<JSONContent>(content);
  useEffect(() => {
    if (!editor || editor.isDestroyed || loaded.current === content) return;
    loaded.current = content;
    // A loaded document is the saved state: its blocks keep their source until edited, and loading is not undoable.
    editor
      .chain()
      .setMeta(dirtyKey, LOAD_META)
      .setMeta('addToHistory', false)
      .setContent(content, { emitUpdate: false })
      .run();
    callbacks.current.onReady?.(editor);
  }, [editor, content]);

  if (!editor) return null;
  const inTable = tableAt(editor) !== null;
  const mark = (name: string) => () => editor.chain().focus().toggleMark(name).run();
  const toggleLink = () => {
    if (editor.isActive('link')) {
      editor.chain().focus().extendMarkRange('link').unsetMark('link').run();
      return;
    }
    const { from, to } = editor.state.selection;
    setLinkFor({ from, to });
  };
  const applyLink = (href: string) => {
    const range = linkFor;
    setLinkFor(null);
    if (!range) return;
    const chain = editor.chain().focus().setTextSelection(range);
    if (range.from === range.to) {
      // Nothing was selected: the address itself becomes the link text.
      chain
        .insertContent({ type: 'text', text: href, marks: [{ type: 'link', attrs: { href, kind: 'inline' } }] })
        .run();
    } else chain.setMark('link', { href, kind: 'inline' }).run();
  };
  const textStyle = editor.isActive('heading', { level: 1 })
    ? 'h1'
    : editor.isActive('heading', { level: 2 })
      ? 'h2'
      : editor.isActive('heading', { level: 3 })
        ? 'h3'
        : editor.isActive('paragraph')
          ? 'p'
          : '';
  const setTextStyle = (value: string) => {
    const chain = editor.chain().focus();
    if (value === 'p') chain.setNode('paragraph').run();
    else chain.setNode('heading', { level: Number(value.slice(1)) }).run();
  };
  const list = (type: 'bulletList' | 'orderedList') => () => editor.chain().focus().toggleList(type, 'listItem').run();
  // "Insert" opens the block menu ("/") on a new line below the cursor, or on the current line when it is empty.
  const insertBlock = () => {
    const { selection } = editor.state;
    const { $from } = selection;
    const chain = editor.chain().focus();
    if (selection instanceof NodeSelection) {
      // A selected image or embed: the new line goes after it, not in its place.
      chain.insertContentAt(selection.to, { type: 'paragraph', content: [{ type: 'text', text: '/' }] }).run();
      return;
    }
    if ($from.parent.isTextblock && $from.parent.content.size > 0) chain.setTextSelection($from.end()).splitBlock();
    chain.insertContent('/').run();
  };
  const markButtons = (
    <>
      <button
        type="button"
        aria-label="Bold"
        title="Bold (Ctrl+B)"
        aria-pressed={editor.isActive('bold')}
        onClick={mark('bold')}
      >
        <b aria-hidden="true">B</b>
      </button>
      <button
        type="button"
        aria-label="Italic"
        title="Italic (Ctrl+I)"
        aria-pressed={editor.isActive('italic')}
        onClick={mark('italic')}
      >
        <i aria-hidden="true">I</i>
      </button>
      <button
        type="button"
        aria-label="Strike"
        title="Strikethrough"
        aria-pressed={editor.isActive('strike')}
        onClick={mark('strike')}
      >
        <s aria-hidden="true">S</s>
      </button>
      <button
        type="button"
        aria-label="Code"
        title="Inline code"
        aria-pressed={editor.isActive('code')}
        onClick={mark('code')}
      >
        <code aria-hidden="true">{'</>'}</code>
      </button>
      <button
        type="button"
        aria-label="Link"
        title={editor.isActive('link') ? 'Remove the link' : 'Add a link'}
        aria-pressed={editor.isActive('link')}
        onClick={toggleLink}
      >
        <Icon name="link" className={styles.icon} />
      </button>
    </>
  );

  return (
    <div className={styles.canvas}>
      <div className={styles.toolbar} role="toolbar" aria-label="Formatting">
        <label className={styles.visuallyHidden} htmlFor={`${menuId}-style`}>
          Text style
        </label>
        <select
          id={`${menuId}-style`}
          className={styles.styleSelect}
          value={textStyle}
          disabled={!textStyle}
          onChange={(e) => setTextStyle(e.target.value)}
        >
          {!textStyle && <option value="">—</option>}
          <option value="p">Normal text</option>
          <option value="h1">Heading 1</option>
          <option value="h2">Heading 2</option>
          <option value="h3">Heading 3</option>
        </select>
        <span className={styles.divider} aria-hidden="true" />
        {markButtons}
        <span className={styles.divider} aria-hidden="true" />
        <button
          type="button"
          aria-label="Bulleted list"
          title="Bulleted list"
          aria-pressed={editor.isActive('bulletList')}
          onClick={list('bulletList')}
        >
          <Icon name="list" className={styles.icon} />
        </button>
        <button
          type="button"
          aria-label="Numbered list"
          title="Numbered list"
          aria-pressed={editor.isActive('orderedList')}
          onClick={list('orderedList')}
        >
          <Icon name="list-ordered" className={styles.icon} />
        </button>
        <span className={styles.divider} aria-hidden="true" />
        <button type="button" className={styles.insert} onClick={insertBlock}>
          <Icon name="plus" className={styles.icon} /> Insert
        </button>
        {inTable && (
          <span className={styles.tableTools} role="group" aria-label="Table">
            <button type="button" onClick={() => addRow(editor)}>
              Add row
            </button>
            <button type="button" onClick={() => addColumn(editor)}>
              Add column
            </button>
            <button type="button" onClick={() => deleteRow(editor)}>
              Delete row
            </button>
            <button type="button" onClick={() => deleteColumn(editor)}>
              Delete column
            </button>
          </span>
        )}
        <span className={styles.hint}>
          Tip: type <kbd>/</kbd> on a new line to add a heading, image, table, callout…
        </span>
      </div>
      <BubbleMenu editor={editor} className={styles.bubble} shouldShow={showBubble}>
        <div role="toolbar" aria-label="Selected text">
          {markButtons}
        </div>
      </BubbleMenu>
      <div className={`dp-markdown ${styles.surface}`}>
        <EditorContent editor={editor} />
        {menu && (
          <SlashMenu
            id={menuId}
            items={menu.items}
            active={menu.active}
            position={menu.position}
            onPick={(item) => pick(editor, item)}
            onHover={(index) => {
              const next = { ...menu, active: index };
              menuRef.current = next;
              setMenu(next);
            }}
          />
        )}
      </div>
      {linkFor && (
        <PromptDialog
          title="Add a link"
          label="Link address"
          submitLabel="Add link"
          placeholder="https://…"
          hint={
            <>
              A web address (https://…), a page on this site (/docs/…), or <code>doc:slug</code> / <code>ref:slug</code>{' '}
              for another page in the editor.
            </>
          }
          onCancel={() => {
            setLinkFor(null);
            editor.commands.focus();
          }}
          onSubmit={applyLink}
        />
      )}
    </div>
  );
}
