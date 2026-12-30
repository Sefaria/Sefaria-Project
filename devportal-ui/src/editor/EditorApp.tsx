// The staff editor (PLAN §2.11; the ReadMe experience of research/notes/NOTES_editor_screenshot.md): sections, the
// page tree, the canvas with Edit/Preview, page settings or revision history in a drawer, drafts saved automatically
// (and with Save draft or Ctrl/Cmd+S), Publish, and conflict handling. Written for people who do not write code:
// plain words, no browser prompts, and the page's state always in view.
import type { Editor, JSONContent } from '@tiptap/core';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type {
  EditorPage,
  EditorPreviewResponse,
  EditorTree,
  RevisionContent,
  RevisionSummary,
  Section,
} from '../contracts';
import { ApiError, ConflictError, EditorApi } from './api';
import { Canvas } from './canvas/Canvas';
import { EditorServicesContext } from './canvas/services';
import { parseMarkdown } from './markdown/parse';
import { serializeMarkdown } from './markdown/serialize';
import { Icon } from '../reference/ui/icons';
import { EndpointHeader } from './panels/EndpointHeader';
import { EndpointPanel } from './panels/EndpointPanel';
import { RevisionHistory } from './panels/RevisionHistory';
import { SettingsPanel } from './panels/SettingsPanel';
import { findNode } from './tree/flatten';
import { PageTree } from './tree/PageTree';
import { ConfirmDialog, PromptDialog } from './ui/Dialog';
import styles from './EditorApp.module.css';

export interface EditorBoot {
  contractVersion: 1;
  apiBase: string;
  csrfUrl: string;
  user: { id: number; name: string } | null;
  initial: { section: Section; slug: string | null };
}

const SECTIONS: { id: Section; label: string }[] = [
  { id: 'docs', label: 'Docs' },
  { id: 'reference', label: 'API Reference' },
  { id: 'page', label: 'Custom Pages' },
];

type Notice = { kind: 'info' | 'error'; text: string; link?: { href: string; label: string } } | null;

/** How long the editor waits after the last change before it saves a draft by itself. */
export const AUTOSAVE_DELAY_MS = 2000;

type CreateKind = 'page' | 'category' | 'link';

const CREATE_TITLES: Record<CreateKind, { title: string; label: string; submit: string }> = {
  page: { title: 'New page', label: 'Page title', submit: 'Create page' },
  category: { title: 'New category', label: 'Category name', submit: 'Create category' },
  link: { title: 'New link', label: 'Link title (shown in the sidebar)', submit: 'Create link' },
};

function message(error: unknown): string {
  if (error instanceof ApiError) {
    const fields = Object.entries(error.fields)
      .map(([k, v]) => `${k}: ${v.join(' ')}`)
      .join('; ');
    return fields ? `${error.message} (${fields})` : error.message;
  }
  return error instanceof Error ? error.message : 'Something went wrong.';
}

export interface EditorAppProps {
  boot: EditorBoot;
  api?: EditorApi;
}

export function EditorApp({ boot, api: givenApi }: EditorAppProps) {
  const api = useMemo(
    () => givenApi ?? new EditorApi({ apiBase: boot.apiBase, csrfUrl: boot.csrfUrl }),
    [givenApi, boot]
  );
  const [section, setSection] = useState<Section>(boot.initial.section);
  const [tree, setTree] = useState<EditorTree | null>(null);
  const [page, setPage] = useState<EditorPage | null>(null);
  const [content, setContent] = useState<RevisionContent | null>(null);
  const [doc, setDoc] = useState<JSONContent | null>(null);
  const [mode, setMode] = useState<'edit' | 'view'>('edit');
  const [drawer, setDrawer] = useState<'settings' | 'history' | null>(null);
  const [preview, setPreview] = useState<EditorPreviewResponse | null>(null);
  const [revisions, setRevisions] = useState<RevisionSummary[] | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [conflict, setConflict] = useState<ConflictError | null>(null);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  // Every edit bumps the counter; a save clears "changed" only if no edit came in while it ran.
  const [edits, setEdits] = useState(0);
  const [savedEdits, setSavedEdits] = useState(0);
  const changed = edits !== savedEdits;
  const [creating, setCreating] = useState<{ kind: CreateKind; parentId: number | null } | null>(null);
  const [deleting, setDeleting] = useState<number | null>(null);
  const editorRef = useRef<Editor | null>(null);
  const initialSlug = useRef(boot.initial.slug);
  // The save under way and the edit count it covers: whoever needs the saved page waits for it.
  const inFlight = useRef<{ promise: Promise<RevisionSummary | null>; covered: number } | null>(null);
  // Answers that arrive late (a save, a publish, an earlier click) apply only to the page they were for.
  const openPageId = useRef<number | null>(null);
  const opening = useRef(0);
  useEffect(() => {
    openPageId.current = page?.page.id ?? null;
  });

  const markChanged = useCallback(() => setEdits((n) => n + 1), []);

  const loadTree = useCallback(
    async (which: Section) => {
      try {
        const next = await api.tree(which);
        setTree(next);
        return next;
      } catch (error) {
        setNotice({ kind: 'error', text: message(error) });
        return null;
      }
    },
    [api]
  );

  const openPage = useCallback(
    async (id: number) => {
      const request = ++opening.current;
      try {
        const next = await api.page(id);
        if (request !== opening.current) return; // a later click won
        setPage(next);
        setContent(next.content);
        setDoc(parseMarkdown(next.content.bodyMd));
        setEdits(0);
        setSavedEdits(0);
        setPreview(null);
        setRevisions(null);
        setConflict(null);
        setMode('edit');
        setDrawer((d) => (d === 'history' ? null : d));
      } catch (error) {
        setNotice({ kind: 'error', text: message(error) });
      }
    },
    [api]
  );

  useEffect(() => {
    let cancelled = false;
    api
      .tree(section)
      .then((next) => {
        if (cancelled) return;
        setTree(next);
        const slug = initialSlug.current;
        if (!slug) return;
        initialSlug.current = null;
        const node = findNode(next.nodes, (n) => n.slug === slug);
        if (node) void openPage(node.id);
      })
      .catch((error: unknown) => {
        if (!cancelled) setNotice({ kind: 'error', text: message(error) });
      });
    return () => {
      cancelled = true;
    };
  }, [section, api, openPage]);

  const currentContent = useCallback((): RevisionContent | null => {
    if (!content) return null;
    const editor = editorRef.current;
    // A category or link has no canvas: the editor left from the last page must not supply its body.
    const bodyMd = editor && !editor.isDestroyed ? serializeMarkdown(editor.state.doc) : content.bodyMd;
    return { ...content, bodyMd };
  }, [content]);

  /**
   * Saves the draft. `quiet` is the autosave: no message on success (the status line says "Draft saved").
   * Returns the saved revision, or null when nothing could be saved.
   */
  async function save(
    base: number | null = page?.revision?.number ?? null,
    quiet = false
  ): Promise<RevisionSummary | null> {
    if (!page || inFlight.current) return null;
    const body = currentContent();
    if (!body) return null;
    const { id } = page.page;
    const covered = edits;
    const write = async () => {
      try {
        const saved = await api.saveDraft(id, { baseRevision: base, content: body });
        if (openPageId.current !== id) return saved.revision;
        setPage((p) => (p ? { ...p, page: saved.page, revision: saved.revision, content: body } : p));
        setContent((c) => (c === content ? body : c));
        setSavedEdits(covered);
        setConflict(null);
        if (!quiet) {
          setNotice({
            kind: 'info',
            text: `Draft saved as revision ${saved.revision.number}. Visitors still see the published page until you publish.`,
          });
        }
        void loadTree(section);
        return saved.revision;
      } catch (error) {
        if (error instanceof ConflictError) setConflict(error);
        else setNotice({ kind: 'error', text: `Could not save your changes: ${message(error)}` });
        return null;
      }
    };
    setSaving(true);
    if (!quiet) setBusy(true);
    const promise = write();
    inFlight.current = { promise, covered };
    try {
      return await promise;
    } finally {
      inFlight.current = null;
      setSaving(false);
      if (!quiet) setBusy(false);
    }
  }

  /**
   * The revision that holds everything typed so far: waits for a save under way, and saves what it did not cover.
   * Null when that could not be saved. Callers use its number, not `page.revision`, which a save just changed.
   */
  async function latestSaved(): Promise<RevisionSummary | null> {
    if (!page) return null;
    const flight = inFlight.current;
    if (flight) {
      const revision = await flight.promise;
      return !revision || flight.covered === edits ? revision : save(revision.number, true);
    }
    return changed || !page.revision ? save(undefined, true) : page.revision;
  }

  // Autosave: a draft is saved a moment after the last change (not while a conflict waits for a decision).
  const saveRef = useRef(save);
  const saveNowRef = useRef(saveNow);
  const changedRef = useRef(changed);
  useEffect(() => {
    saveRef.current = save;
    saveNowRef.current = saveNow;
    changedRef.current = changed;
  });
  useEffect(() => {
    if (!changed || conflict || !page) return;
    const timer = window.setTimeout(() => void saveRef.current(undefined, true), AUTOSAVE_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [edits, changed, conflict, page]);

  // Ctrl/Cmd+S saves now; leaving the editor with unsaved changes asks first.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault();
        saveNowRef.current();
      }
    };
    const onUnload = (event: BeforeUnloadEvent) => {
      if (inFlight.current || changedRef.current) event.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    window.addEventListener('beforeunload', onUnload);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('beforeunload', onUnload);
    };
  }, []);

  // Info messages go away by themselves; errors stay until dismissed.
  useEffect(() => {
    if (notice?.kind !== 'info') return;
    const timer = window.setTimeout(() => setNotice((n) => (n === notice ? null : n)), 8000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  /** Saves pending changes before leaving the page; false when they could not be saved. */
  async function settle(): Promise<boolean> {
    if (!page || (!changed && !inFlight.current)) return true;
    return (await latestSaved()) !== null;
  }

  async function publish() {
    if (!page) return;
    if (!changed && !inFlight.current && page.revision?.isPublished) {
      setNotice({ kind: 'info', text: 'This version is already published. Make a change, then publish again.' });
      return;
    }
    // Unsaved changes are saved as a draft first; then the newest revision is published.
    const revision = await latestSaved();
    if (!revision) return;
    setBusy(true);
    try {
      const { id } = page.page;
      const result = await api.publish(id, revision.number);
      setPage((p) => (p?.page.id === id ? { ...p, page: result.page, revision: result.revision } : p));
      setNotice({
        kind: 'info',
        text: `Published revision ${result.revision.number}. Visitors now see this version.`,
        link: { href: result.url, label: 'View the live page' },
      });
      void loadTree(section);
    } catch (error) {
      if (error instanceof ConflictError) setConflict(error);
      else setNotice({ kind: 'error', text: `Could not publish: ${message(error)}` });
    } finally {
      setBusy(false);
    }
  }

  /** The "Save draft" button and Ctrl/Cmd+S: with nothing new to save it only says where things stand. */
  function saveNow() {
    if (!page) return;
    if (changed || !page.revision) {
      void save();
      return;
    }
    setNotice({
      kind: 'info',
      text: page.revision.isPublished
        ? 'Nothing new to save: this page is the published version.'
        : `Draft saved as revision ${page.revision.number}. Visitors still see the published page until you publish.`,
    });
  }

  async function showView() {
    const body = currentContent();
    if (!page || !body) return;
    setMode('view');
    setPreview(null);
    try {
      setPreview(
        await api.preview({ section: page.page.section, kind: page.page.kind, pageId: page.page.id, content: body })
      );
    } catch (error) {
      setNotice({ kind: 'error', text: message(error) });
    }
  }

  async function showHistoryFor(id: number) {
    setDrawer('history');
    setRevisions(null);
    try {
      setRevisions((await api.revisions(id)).revisions);
    } catch (error) {
      setNotice({ kind: 'error', text: message(error) });
    }
  }

  async function restore(number: number) {
    if (!page) return;
    const latest = await latestSaved();
    if (!latest) return;
    setBusy(true);
    try {
      const result = await api.restore(page.page.id, number, latest.number);
      setNotice({ kind: 'info', text: `Revision ${number} restored as draft revision ${result.revision.number}.` });
      await openPage(page.page.id);
      await showHistoryFor(page.page.id);
    } catch (error) {
      if (error instanceof ConflictError) setConflict(error);
      else setNotice({ kind: 'error', text: message(error) });
    } finally {
      setBusy(false);
    }
  }

  async function create(kind: CreateKind, parentId: number | null, title: string) {
    setCreating(null);
    let parent = parentId;
    if (kind !== 'category' && parent === null && section !== 'page') {
      // A page or link in docs and reference belongs to a category: the open page's, else the first.
      const categories = tree?.nodes ?? [];
      const selected = page
        ? categories.find((c) => c.id === page.page.id || findNode(c.children, (n) => n.id === page.page.id))
        : null;
      parent = (selected ?? categories[0])?.id ?? null;
    }
    if (!(await settle())) return;
    try {
      const created = await api.create({ section, kind, parentId: parent, position: null, title, slug: null });
      await loadTree(section);
      await openPage(created.page.id);
      if (kind === 'link') setDrawer('settings');
      setNotice({
        kind: 'info',
        text:
          kind === 'link'
            ? `Created “${title}”. Add its address in Page settings, then publish.`
            : `Created “${title}”. It is not public until you publish it.`,
      });
    } catch (error) {
      setNotice({ kind: 'error', text: message(error) });
    }
  }

  async function move(id: number, projection: { parentId: number | null; position: number }) {
    if (!tree) return;
    try {
      setTree(
        await api.move(id, {
          parentId: projection.parentId,
          position: projection.position,
          baseGeneration: tree.generation,
        })
      );
    } catch (error) {
      if (error instanceof ConflictError) {
        setNotice({
          kind: 'error',
          text: 'Someone else changed the page list while you were working. It has been reloaded; try the move again.',
        });
        await loadTree(section);
      } else setNotice({ kind: 'error', text: message(error) });
    }
  }

  async function remove(id: number) {
    setDeleting(null);
    try {
      setTree(await api.remove(id));
      if (page?.page.id === id) {
        setPage(null);
        setDoc(null);
        setEdits(0);
        setSavedEdits(0);
      }
      setNotice({ kind: 'info', text: 'Deleted.' });
    } catch (error) {
      setNotice({ kind: 'error', text: message(error) });
    }
  }

  async function changeSlug(slug: string) {
    if (!page) return;
    const { id } = page.page;
    const next = await api.settings(id, { slug });
    setPage((p) => (p?.page.id === id ? { ...p, page: next.page } : p));
    void loadTree(section);
  }

  const isEndpoint = page?.page.kind === 'endpoint';
  const editableBody =
    page && page.page.kind !== 'category' && page.page.kind !== 'link' && page.page.kind !== 'tag_group';
  const services = useMemo(() => ({ upload: (file: File) => api.upload(file) }), [api]);
  const deletingNode = deleting !== null && tree ? findNode(tree.nodes, (n) => n.id === deleting) : null;
  const updateContent = (next: RevisionContent) => {
    setContent(next);
    markChanged();
  };

  // What the status line says about the open page.
  let status: { text: string; tone: 'muted' | 'warn' | 'ok' } | null = null;
  if (page) {
    if (saving) status = { text: 'Saving…', tone: 'muted' };
    else if (changed) status = { text: 'Unsaved changes', tone: 'warn' };
    else if (page.page.publishedRevision === null)
      status = {
        text: page.revision ? 'Draft saved · not published yet' : 'New page · not published yet',
        tone: 'warn',
      };
    else if (page.revision && !page.revision.isPublished)
      status = { text: 'Draft saved · changes not published yet', tone: 'warn' };
    else status = { text: 'Published', tone: 'ok' };
  }

  return (
    <EditorServicesContext.Provider value={services}>
      <div className={styles.app}>
        <header className={styles.topbar}>
          <span className={styles.brand}>
            Developers on Sefaria <span className={styles.brandTag}>Editor</span>
          </span>
          <nav aria-label="Sections" className={styles.sections}>
            {SECTIONS.map((s) => (
              <button
                key={s.id}
                type="button"
                aria-pressed={section === s.id}
                onClick={async () => {
                  if (s.id === section || !(await settle())) return;
                  setSection(s.id);
                  setPage(null);
                  setDoc(null);
                }}
              >
                {s.label}
              </button>
            ))}
          </nav>
          {page && (
            <div className={styles.actions}>
              {status && (
                <span
                  className={`${styles.status} ${status.tone === 'warn' ? styles.statusWarn : status.tone === 'ok' ? styles.statusOk : ''}`}
                  aria-live="polite"
                >
                  {status.text}
                </span>
              )}
              <div role="group" aria-label="Mode" className={styles.toggle}>
                <button type="button" aria-pressed={mode === 'edit'} onClick={() => setMode('edit')}>
                  Edit
                </button>
                <button type="button" aria-pressed={mode === 'view'} onClick={showView}>
                  Preview
                </button>
              </div>
              <button
                type="button"
                className={styles.iconButton}
                aria-pressed={drawer === 'history'}
                onClick={() => (drawer === 'history' ? setDrawer(null) : void showHistoryFor(page.page.id))}
              >
                <Icon name="clock" className={styles.buttonIcon} /> History
              </button>
              <button
                type="button"
                className={styles.iconButton}
                aria-pressed={drawer === 'settings'}
                onClick={() => setDrawer(drawer === 'settings' ? null : 'settings')}
              >
                <Icon name="settings" className={styles.buttonIcon} /> Page settings
              </button>
              <button type="button" disabled={busy || saving} onClick={saveNow}>
                Save draft
              </button>
              <button type="button" className={styles.primary} disabled={busy} onClick={publish}>
                Publish
              </button>
            </div>
          )}
          {boot.user && <span className={styles.user}>{boot.user.name}</span>}
        </header>

        {conflict && (
          <div className={styles.conflict} role="alert">
            <p>
              {conflict.message}
              {conflict.conflict.latest && (
                <>
                  {' '}
                  Revision {conflict.conflict.latest.number} was saved
                  {conflict.conflict.latest.author ? ` by ${conflict.conflict.latest.author.name}` : ''}.
                </>
              )}{' '}
              Automatic saving is paused until you choose.
            </p>
            <button type="button" className={styles.conflictButton} onClick={() => page && openPage(page.page.id)}>
              Load their version (discard mine)
            </button>
            {conflict.conflict.latest && (
              <button
                type="button"
                className={styles.conflictButton}
                onClick={() => save(conflict.conflict.latest?.number ?? null)}
              >
                Save mine on top of theirs
              </button>
            )}
          </div>
        )}

        <div className={`${styles.body} ${drawer && page ? styles.withDrawer : ''}`}>
          <aside className={styles.sidebar}>
            {tree ? (
              <PageTree
                tree={tree}
                selectedId={page?.page.id ?? null}
                onSelect={async (id) => {
                  if (id === page?.page.id) return;
                  if (!(await settle())) return;
                  void openPage(id);
                }}
                onCreate={(parentId, kind) => setCreating({ kind, parentId })}
                onMove={move}
                onDelete={(id) => setDeleting(id)}
              />
            ) : (
              <p className={styles.placeholder}>Loading pages…</p>
            )}
          </aside>

          <main className={styles.main} aria-label="Page">
            {!page || !content ? (
              <div className={styles.empty}>
                <h1>Choose a page to edit</h1>
                <p>
                  Pick a page in the list on the left, or create a new one. Your changes are saved as a draft as you
                  type; visitors see them only after you publish.
                </p>
              </div>
            ) : (
              <>
                {mode === 'view' && (
                  <article className={`dp-article ${styles.view}`} aria-label="Preview of the draft">
                    <p className={styles.previewNote}>
                      Preview: this is how the page will look once published.{' '}
                      <button type="button" className={styles.textButton} onClick={() => setMode('edit')}>
                        Back to editing
                      </button>
                    </p>
                    {preview ? (
                      <>
                        <header className="dp-docs-header">
                          <h1 className="dp-docs-header__title">{preview.title}</h1>
                          {preview.excerpt && <div className="dp-docs-header__excerpt">{preview.excerpt}</div>}
                        </header>
                        {/* Rendered and sanitized by the server's Markdown pipeline (the public page's rendering). */}
                        <div className="dp-markdown" dangerouslySetInnerHTML={{ __html: preview.bodyHtml }} />
                        {preview.sanitizerRemovals.length > 0 && (
                          <p className={styles.previewNote}>
                            Removed when rendered: {preview.sanitizerRemovals.join(', ')}
                          </p>
                        )}
                      </>
                    ) : (
                      <p className={styles.placeholder}>Rendering…</p>
                    )}
                  </article>
                )}
                {/* Hidden, not unmounted, while previewing: the canvas keeps what was typed and its undo history. */}
                <article className={`dp-article ${styles.edit}`} hidden={mode === 'view'}>
                  {!isEndpoint ? (
                    <header className="dp-docs-header">
                      <label className={styles.visuallyHidden} htmlFor="dp-editor-title">
                        Title
                      </label>
                      <input
                        id="dp-editor-title"
                        className={`dp-docs-header__title ${styles.titleInput}`}
                        value={content.title}
                        placeholder="Page title"
                        onChange={(e) => updateContent({ ...content, title: e.target.value })}
                      />
                      {page.page.kind !== 'category' && (
                        <>
                          <label className={styles.visuallyHidden} htmlFor="dp-editor-excerpt">
                            Subtitle
                          </label>
                          <textarea
                            id="dp-editor-excerpt"
                            className={`dp-docs-header__excerpt ${styles.excerptInput}`}
                            placeholder="Add a subtitle (optional)"
                            rows={2}
                            value={content.excerpt}
                            onChange={(e) => updateContent({ ...content, excerpt: e.target.value })}
                          />
                        </>
                      )}
                    </header>
                  ) : (
                    <EndpointHeader page={page} content={content} onChange={updateContent} />
                  )}
                  {page.page.kind === 'link' && (
                    <p className={styles.previewNote}>
                      A link is a sidebar entry that goes to another address. Set the address in{' '}
                      <button type="button" className={styles.textButton} onClick={() => setDrawer('settings')}>
                        Page settings
                      </button>
                      .
                    </p>
                  )}
                  {page.page.kind === 'category' && (
                    <p className={styles.previewNote}>
                      A category groups pages in the sidebar. Its name is the only thing to edit; add pages with the +
                      next to it in the list.
                    </p>
                  )}
                  {editableBody && doc && (
                    <Canvas
                      content={doc}
                      label={`Body of ${content.title}`}
                      onReady={(editor) => {
                        editorRef.current = editor;
                      }}
                      onChange={markChanged}
                    />
                  )}
                </article>
              </>
            )}
          </main>

          {page && content && drawer && (
            <aside className={styles.drawer} aria-label="Page details">
              <button
                type="button"
                className={styles.drawerClose}
                aria-label={drawer === 'history' ? 'Close revision history' : 'Close page settings'}
                onClick={() => setDrawer(null)}
              >
                <Icon name="x" className={styles.buttonIcon} />
              </button>
              {drawer === 'history' ? (
                <RevisionHistory revisions={revisions} busy={busy} onRestore={restore} />
              ) : isEndpoint ? (
                <EndpointPanel page={page} content={content} onChange={updateContent} />
              ) : (
                <SettingsPanel
                  key={page.page.id}
                  page={page}
                  content={content}
                  onChange={updateContent}
                  onSlug={changeSlug}
                />
              )}
            </aside>
          )}
        </div>

        <div className={styles.toasts}>
          {notice && (
            <div
              className={`${styles.toast} ${notice.kind === 'error' ? styles.toastError : ''}`}
              role={notice.kind === 'error' ? 'alert' : 'status'}
            >
              <span>
                {notice.text}
                {notice.link && (
                  <>
                    {' '}
                    <a href={notice.link.href} target="_blank" rel="noreferrer">
                      {notice.link.label}
                    </a>
                  </>
                )}
              </span>
              <button type="button" className={styles.toastClose} aria-label="Dismiss" onClick={() => setNotice(null)}>
                <Icon name="x" className={styles.buttonIcon} />
              </button>
            </div>
          )}
        </div>

        {creating && (
          <PromptDialog
            title={CREATE_TITLES[creating.kind].title}
            label={CREATE_TITLES[creating.kind].label}
            submitLabel={CREATE_TITLES[creating.kind].submit}
            hint={
              creating.kind === 'category'
                ? 'A category is a heading in the sidebar that groups pages.'
                : 'You can change it later. The page stays private until you publish it.'
            }
            onCancel={() => setCreating(null)}
            onSubmit={(title) => void create(creating.kind, creating.parentId, title)}
          />
        )}
        {deleting !== null && (
          <ConfirmDialog
            title={`Delete “${deletingNode?.title ?? 'this page'}”?`}
            confirmLabel="Delete"
            danger
            onCancel={() => setDeleting(null)}
            onConfirm={() => void remove(deleting)}
          >
            Visitors who open its address will get a “page not found”. Its history is kept, but you cannot undo this
            here.
          </ConfirmDialog>
        )}
      </div>
    </EditorServicesContext.Provider>
  );
}
