import './test/dom';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'vitest-axe';
import type { EditorConflictResponse, EditorPage, EditorTree, RevisionSummary } from '../contracts';
import { ApiError, ConflictError, EditorApi } from './api';
import { AUTOSAVE_DELAY_MS, EditorApp, type EditorBoot } from './EditorApp';

const BODY =
  '# Welcome\n\n<Callout icon="📘" theme="info">\nHello **there**.\n</Callout>\n\n| a | b |\n| - | - |\n| 1 | 2 |\n';

function summary(number: number, extra: Partial<RevisionSummary> = {}): RevisionSummary {
  return {
    number,
    source: 'editor',
    author: { id: 1, name: 'Staff' },
    createdAt: '2026-11-18T10:00:00Z',
    title: 'Welcome',
    isPublished: false,
    isDraft: false,
    ...extra,
  };
}

const TREE: EditorTree = {
  contractVersion: 1,
  section: 'docs',
  generation: 3,
  nodes: [
    {
      id: 1,
      kind: 'category',
      title: 'TECHNICAL DOCS',
      slug: null,
      hidden: false,
      deprecated: false,
      hasDraft: false,
      isPublished: true,
      method: null,
      operationId: null,
      children: [
        {
          id: 2,
          kind: 'page',
          title: 'Welcome',
          slug: 'welcome',
          hidden: false,
          deprecated: false,
          hasDraft: false,
          isPublished: true,
          method: null,
          operationId: null,
          children: [],
        },
      ],
    },
  ],
};

const PAGE: EditorPage = {
  contractVersion: 1,
  page: {
    id: 2,
    section: 'docs',
    kind: 'page',
    slug: 'welcome',
    parentId: 1,
    position: 0,
    operationId: null,
    path: '/docs/welcome',
    publishedRevision: 1,
    draftRevision: null,
    contentUpdatedAt: null,
  },
  revision: summary(1, { isPublished: true, source: 'import', author: null }),
  content: {
    title: 'Welcome',
    excerpt: 'Start here',
    bodyMd: BODY,
    hidden: false,
    deprecated: false,
    metadata: { title: '', description: '', robots: 'index' },
    next: { description: '', pages: [] },
    linkUrl: null,
    linkNewTab: false,
    fullscreen: false,
    apiConfig: null,
    endpoint: null,
  },
  spec: null,
};

const BOOT: EditorBoot = {
  contractVersion: 1,
  apiBase: '/_portal/editor',
  csrfUrl: '/_portal/csrf',
  user: { id: 1, name: 'Staff' },
  initial: { section: 'docs', slug: 'welcome' },
};

function fakeApi() {
  const api = new EditorApi({ fetch: vi.fn() });
  const spies = {
    tree: vi.spyOn(api, 'tree').mockResolvedValue(TREE),
    page: vi.spyOn(api, 'page').mockResolvedValue(PAGE),
    saveDraft: vi.spyOn(api, 'saveDraft').mockResolvedValue({
      contractVersion: 1,
      page: { ...PAGE.page, draftRevision: 2 },
      revision: summary(2, { isDraft: true }),
    }),
    publish: vi.spyOn(api, 'publish').mockResolvedValue({
      contractVersion: 1,
      page: { ...PAGE.page, publishedRevision: 2 },
      revision: summary(2, { isPublished: true }),
      generation: 4,
      url: 'http://developers.localhost/docs/welcome',
    }),
    revisions: vi
      .spyOn(api, 'revisions')
      .mockResolvedValue({ contractVersion: 1, pageId: 2, revisions: [summary(1, { isPublished: true })] }),
    restore: vi.spyOn(api, 'restore').mockResolvedValue({
      contractVersion: 1,
      page: PAGE.page,
      revision: summary(2, { isDraft: true, source: 'restore' }),
    }),
    preview: vi.spyOn(api, 'preview').mockResolvedValue({
      contractVersion: 1,
      title: 'Welcome',
      excerpt: 'Start here',
      bodyHtml: '<h1 class="dp-heading dp-heading-1" id="welcome"><span class="dp-heading-text">Welcome</span></h1>',
      toc: [],
      sanitizerRemovals: [],
    }),
  };
  return { api, spies };
}

async function open() {
  const { api, spies } = fakeApi();
  const view = render(<EditorApp boot={BOOT} api={api} />);
  await screen.findByDisplayValue('Welcome');
  await waitFor(() => expect(view.container.querySelector('.ProseMirror')).not.toBeNull());
  return { view, api, spies };
}

describe('EditorApp', () => {
  it('opens the page named in the address, with its tree, canvas and settings', async () => {
    const { spies } = await open();
    expect(spies.tree).toHaveBeenCalledWith('docs');
    expect(spies.page).toHaveBeenCalledWith(2);
    expect(screen.getByRole('navigation', { name: 'Pages' })).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Body of Welcome' })).toBeInTheDocument();
    // Settings stay out of the way until asked for.
    expect(screen.queryByRole('complementary', { name: 'Page details' })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Page settings' }));
    const drawer = screen.getByRole('complementary', { name: 'Page details' });
    expect(within(drawer).getByRole('heading', { name: 'Page settings' })).toBeInTheDocument();
    await userEvent.click(within(drawer).getByRole('button', { name: 'Close page settings' }));
    expect(screen.queryByRole('complementary', { name: 'Page details' })).toBeNull();
  });

  it('says whether the page has unsaved changes and saves them by itself', async () => {
    const { spies } = await open();
    expect(screen.getByText('Published')).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Title'), '!');
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument();
    await waitFor(() => expect(spies.saveDraft).toHaveBeenCalledTimes(1), { timeout: AUTOSAVE_DELAY_MS + 2000 });
    expect(spies.saveDraft.mock.calls[0]?.[1].content.title).toBe('Welcome!');
    expect(await screen.findByText('Draft saved · changes not published yet')).toBeInTheDocument();
  });

  it('saves an untouched body as the same Markdown, with the base revision', async () => {
    const { spies } = await open();
    await userEvent.type(screen.getByLabelText('Title'), '!');
    await userEvent.keyboard('{Control>}s{/Control}');
    expect(spies.saveDraft).toHaveBeenCalledWith(2, {
      baseRevision: 1,
      content: { ...PAGE.content, title: 'Welcome!', bodyMd: BODY },
    });
    expect(
      await screen.findByText(/Draft saved as revision 2\. Visitors still see the published page/)
    ).toBeInTheDocument();
  });

  it('Ctrl+S with nothing changed saves nothing', async () => {
    const { spies } = await open();
    await userEvent.keyboard('{Control>}s{/Control}');
    expect(await screen.findByText(/Nothing new to save/)).toBeInTheDocument();
    expect(spies.saveDraft).not.toHaveBeenCalled();
  });

  it('opening another page is not an edit: nothing is saved', async () => {
    const { api, spies } = fakeApi();
    const category = TREE.nodes[0]!;
    const second = { ...category.children[0]!, id: 3, title: 'Second', slug: 'second' };
    spies.tree.mockResolvedValue({ ...TREE, nodes: [{ ...category, children: [...category.children, second] }] });
    render(<EditorApp boot={BOOT} api={api} />);
    await screen.findByRole('textbox', { name: 'Body of Welcome' });
    spies.page.mockResolvedValue({
      ...PAGE,
      page: { ...PAGE.page, id: 3, slug: 'second', path: '/docs/second' },
      content: { ...PAGE.content, title: 'Second', bodyMd: 'Another body.\n' },
    });
    await userEvent.click(screen.getByRole('button', { name: 'Second' }));
    await waitFor(() =>
      expect(screen.getByRole('textbox', { name: 'Body of Second' })).toHaveTextContent('Another body.')
    );
    expect(screen.getByText('Published')).toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, AUTOSAVE_DELAY_MS + 300));
    expect(spies.saveDraft).not.toHaveBeenCalled();
  }, 15000);

  it('saves settings with the draft', async () => {
    const { spies } = await open();
    await userEvent.click(screen.getByRole('button', { name: 'Page settings' }));
    await userEvent.click(screen.getByLabelText('Hide this page'));
    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }));
    expect(spies.saveDraft.mock.calls[0]?.[1].content.hidden).toBe(true);
  });

  it('shows a conflict and can save on top of the newer revision', async () => {
    const { spies } = await open();
    const conflict: EditorConflictResponse = {
      error: { code: 'revision_conflict', message: 'Someone saved this page after you opened it.' },
      latest: summary(5, { author: { id: 9, name: 'Other' } }),
      generation: 3,
    };
    spies.saveDraft.mockRejectedValueOnce(new ConflictError(conflict));
    await userEvent.type(screen.getByLabelText('Title'), '!');
    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Revision 5 was saved by Other');
    await userEvent.click(within(alert).getByRole('button', { name: 'Save mine on top of theirs' }));
    expect(spies.saveDraft).toHaveBeenLastCalledWith(2, expect.objectContaining({ baseRevision: 5 }));
  });

  it('publishes: saves the changes as a draft first, then publishes it', async () => {
    const { spies } = await open();
    await userEvent.type(screen.getByLabelText('Title'), '!');
    await userEvent.click(screen.getByRole('button', { name: 'Publish' }));
    await waitFor(() => expect(spies.publish).toHaveBeenCalledWith(2, 2));
    expect(spies.saveDraft).toHaveBeenCalledTimes(1);
    const toast = await screen.findByText(/Published revision 2\. Visitors now see this version/);
    expect(within(toast).getByRole('link', { name: 'View the live page' })).toHaveAttribute(
      'href',
      'http://developers.localhost/docs/welcome'
    );
  });

  it('Preview shows the server rendering of the draft', async () => {
    const { spies } = await open();
    await userEvent.click(screen.getByRole('button', { name: 'Preview' }));
    expect(spies.preview).toHaveBeenCalledWith(expect.objectContaining({ pageId: 2, section: 'docs', kind: 'page' }));
    const article = await screen.findByRole('article', { name: 'Preview of the draft' });
    expect(within(article).getAllByRole('heading', { level: 1, name: 'Welcome' })).toHaveLength(2);
    expect(article.querySelector('.dp-markdown #welcome')).not.toBeNull();
  });

  it('waits for a save under way instead of dropping a click on Publish', async () => {
    const { spies } = await open();
    let finish: (value: Awaited<ReturnType<EditorApi['saveDraft']>>) => void = () => {};
    spies.saveDraft.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)));
    await userEvent.type(screen.getByLabelText('Title'), '!');
    await waitFor(() => expect(spies.saveDraft).toHaveBeenCalledTimes(1), { timeout: AUTOSAVE_DELAY_MS + 2000 });
    await userEvent.click(screen.getByRole('button', { name: 'Publish' }));
    expect(spies.publish).not.toHaveBeenCalled();
    await act(async () => {
      finish({ contractVersion: 1, page: { ...PAGE.page, draftRevision: 2 }, revision: summary(2, { isDraft: true }) });
    });
    await waitFor(() => expect(spies.publish).toHaveBeenCalledWith(2, 2));
    expect(spies.saveDraft).toHaveBeenCalledTimes(1);
  });

  it('keeps the canvas (and what was typed) while previewing', async () => {
    const { view } = await open();
    const canvas = view.container.querySelector('.ProseMirror');
    await userEvent.click(screen.getByRole('button', { name: 'Preview' }));
    await screen.findByRole('article', { name: 'Preview of the draft' });
    expect(screen.queryByRole('textbox', { name: 'Body of Welcome' })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Edit' }));
    expect(view.container.querySelector('.ProseMirror')).toBe(canvas);
  });

  it('restores on top of the draft it just saved, not the revision the page opened with', async () => {
    const { spies } = await open();
    await userEvent.type(screen.getByLabelText('Title'), '!');
    await userEvent.click(screen.getByRole('button', { name: 'History' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Restore revision 1 as a new draft' }));
    await waitFor(() => expect(spies.restore).toHaveBeenCalledWith(2, 1, 2));
  });

  it('lists revisions and restores one as a new draft', async () => {
    const { spies } = await open();
    await userEvent.click(screen.getByRole('button', { name: 'History' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Restore revision 1 as a new draft' }));
    expect(spies.restore).toHaveBeenCalledWith(2, 1, 1);
  });

  it('creates a page through a dialog, in the open page’s category', async () => {
    const { api } = await open();
    const create = vi.spyOn(api, 'create').mockResolvedValue(PAGE);
    await userEvent.click(screen.getByRole('button', { name: 'New page' }));
    const dialog = screen.getByRole('dialog', { name: 'New page' });
    expect(within(dialog).getByRole('button', { name: 'Create page' })).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText('Page title'), 'Getting started');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create page' }));
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({ section: 'docs', kind: 'page', parentId: 1, title: 'Getting started' })
    );
    expect(await screen.findByText(/Created “Getting started”/)).toBeInTheDocument();
  });

  it('asks before deleting a page', async () => {
    const { api } = await open();
    const remove = vi.spyOn(api, 'remove').mockResolvedValue(TREE);
    await userEvent.click(screen.getByRole('button', { name: 'Delete Welcome' }));
    const dialog = screen.getByRole('dialog', { name: 'Delete “Welcome”?' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(remove).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('button', { name: 'Delete Welcome' }));
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }));
    expect(remove).toHaveBeenCalledWith(2);
  });

  it('has no axe violations', async () => {
    const { view } = await open();
    await act(async () => {});
    expect(await axe(view.container, { iframes: false })).toHaveNoViolations();
  });
});

describe('EditorApi', () => {
  function respond(status: number, body: unknown) {
    return Promise.resolve(
      new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
    );
  }

  it('sends the CSRF token on unsafe requests only, same-origin', async () => {
    const fetchFn = vi.fn((url: string) =>
      url === '/_portal/csrf' ? respond(200, { csrfToken: 'tok' }) : respond(200, {})
    );
    const api = new EditorApi({ fetch: fetchFn as unknown as typeof fetch });
    await api.tree('docs');
    await api.publish(2, 3);
    const calls = fetchFn.mock.calls as unknown as [string, RequestInit][];
    const tree = calls.find(([url]) => url === '/_portal/editor/tree/docs')!;
    expect(tree[1].headers).not.toHaveProperty('X-CSRFToken');
    const publish = calls.find(([url]) => url === '/_portal/editor/pages/2/publish')!;
    expect(publish[1]).toMatchObject({ method: 'POST', credentials: 'same-origin', body: '{"revision":3}' });
    expect(publish[1].headers).toMatchObject({ 'X-CSRFToken': 'tok', 'Content-Type': 'application/json' });
  });

  it('turns a 409 into a ConflictError and other errors into ApiError', async () => {
    const conflict = { error: { code: 'tree_conflict', message: 'Changed.' }, latest: null, generation: 9 };
    const fetchFn = vi
      .fn()
      .mockImplementationOnce(() => respond(200, { csrfToken: 'tok' }))
      .mockImplementationOnce(() => respond(409, conflict))
      .mockImplementationOnce(() => respond(403, { error: { code: 'forbidden', message: 'Only staff.' } }));
    const api = new EditorApi({ fetch: fetchFn as unknown as typeof fetch });
    await expect(api.move(1, { parentId: null, position: 0, baseGeneration: 1 })).rejects.toMatchObject({
      name: 'ConflictError',
      conflict,
    });
    const error = await api.tree('docs').catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 403, code: 'forbidden', message: 'Only staff.' });
  });
});
