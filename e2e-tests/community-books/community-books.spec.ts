/*
 * PURPOSE: Community books, end to end on the local e2e stack (scripts/community_books_e2e.sh up):
 *   - an uploader submits a book through the Voices page and sees it on the library host
 *   - nobody else can read it until a staff user approves it; then it renders and is listed
 *   - a repeated confirm returns the same book
 *   - hostile files are refused and create no book
 * Every title starts with a run id (e2e<run id>), and the spec ends by running the cleanup script.
 */
import { test, expect, request as playwrightRequest, APIRequestContext } from '@playwright/test';
import { execFileSync } from 'child_process';
import path from 'path';
import { goToPageWithUser } from '../utils';
import { BROWSER_SETTINGS, LANGUAGES, t } from '../globals';
import { MODULE_URLS } from '../constants';
import { CommunityBooksPage } from './communityBooksPage';
import { bookDocx, oversizedDocx, renamedBinary, zipBomb, zipWithoutDocument } from './docx';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const LIBRARY = MODULE_URLS.EN.LIBRARY;
const DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';

// Titles may not contain a hyphen and Index capitalises the first letter, so the run id is "E2e" plus a base-36 time.
const RUN_ID = `E2e${Date.now().toString(36)}`;
const BOOK_TITLE = `${RUN_ID} Alpha Book`;
const HOSTILE_PREFIX = `${RUN_ID} Hostile`;
const SECTION_TEXTS = ['First section text', 'Second section text'];
const CHAPTERS = [
  { title: 'Chapter One', sections: SECTION_TEXTS.map((text, i) => ({ title: `Section ${i + 1}`, text })) },
  { title: 'Chapter Two', sections: SECTION_TEXTS.map((text, i) => ({ title: `Part ${i + 1}`, text })) },
];

const bookPath = (title: string) => `/${encodeURIComponent(title.replace(/ /g, '_'))}`;
const sectionApiPath = (title: string) => `/api/texts/${encodeURIComponent(`${title} 1`)}?context=0`;

async function apiAs(profile: typeof BROWSER_SETTINGS.enUser | null): Promise<APIRequestContext> {
  return playwrightRequest.newContext({
    baseURL: LIBRARY,
    ignoreHTTPSErrors: true,
    storageState: profile ? path.join(__dirname, '..', profile.file) : undefined,
  });
}

/** POST as a logged-in user: Django wants the CSRF token as a header and a Referer on https. */
async function post(api: APIRequestContext, url: string, options: Record<string, unknown> = {}) {
  const { cookies } = await api.storageState();
  const csrf = cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  return api.post(url, { ...options, headers: { 'X-CSRFToken': csrf, Referer: `${LIBRARY}/` } });
}

function upload(api: APIRequestContext, title: string, file: Buffer, name = 'book.docx') {
  return post(api, '/api/community-books/upload', {
    multipart: {
      title_en: title,
      language: 'en',
      depth: '2',
      license: 'CC-BY',
      topics: '[]',
      file: { name, mimeType: DOCX_MIME, buffer: file },
    },
  });
}

function cleanup(args: string[]): string {
  const output = execFileSync(path.join(REPO_ROOT, 'venv/bin/python'), ['scripts/community_books_e2e_cleanup.py', ...args], {
    cwd: REPO_ROOT,
    encoding: 'utf8',
  });
  // Django prints startup warnings first; the script's own answer is the last line.
  return output.trim().split('\n').pop() ?? '';
}

test.describe('Community books — upload, moderation and hostile files', () => {
  test.describe.configure({ mode: 'serial' });

  let uploadToken = '';

  test.afterAll(async () => {
    // Books are removed through the model, so this also proves the cleanup script works on a real run.
    expect(Number(cleanup(['--prefix', RUN_ID]))).toBe(0);
    expect(Number(cleanup(['--prefix', RUN_ID, '--count-only']))).toBe(0);
  });

  test('CB-001: uploader uploads, previews, confirms (201) and the book renders', async ({ context }) => {
    test.setTimeout(t(120000));
    const page = await goToPageWithUser(context, `${MODULE_URLS.EN.VOICES}/community-upload`, BROWSER_SETTINGS.enUser);
    const form = new CommunityBooksPage(page, LANGUAGES.EN);

    await form.fillForm({
      titleEn: BOOK_TITLE,
      titleHe: `ספר בדיקה ${RUN_ID}`,
      file: { name: 'alpha.docx', mimeType: DOCX_MIME, buffer: bookDocx(CHAPTERS) },
    });
    const uploaded = await form.submitForPreview();
    expect(uploaded.status).toBe(200);
    uploadToken = uploaded.body.upload_token;
    expect(uploadToken).not.toBe('');
    await form.expectPreviewChapters(['Chapter One', 'Chapter Two']);

    const confirmed = await form.confirm();
    expect(confirmed.status).toBe(201);
    expect(confirmed.body.index_title).toBe(BOOK_TITLE);
    await form.expectSubmittedMessage();

    const library = new CommunityBooksPage(await context.newPage(), LANGUAGES.EN);
    const errors: string[] = [];
    library.page.on('pageerror', (error) => errors.push(error.message));
    await library.page.goto(`${LIBRARY}${bookPath(BOOK_TITLE)}`);
    await library.expectBookRendered(BOOK_TITLE);
    expect(errors).toEqual([]);
  });

  test('CB-002: anonymous visitors get 404 on the page, /api/texts and /api/index', async () => {
    const anonymous = await apiAs(null);
    for (const url of [bookPath(BOOK_TITLE), sectionApiPath(BOOK_TITLE), `/api/index/${encodeURIComponent(BOOK_TITLE)}`]) {
      const response = await anonymous.get(url);
      expect([url, response.status()]).toEqual([url, 404]);
    }
    await anonymous.dispose();
  });

  test('CB-002b: the uploader reads the unapproved book and its status banner; anonymous sees no text', async ({
    context,
    browser,
  }) => {
    test.setTimeout(t(120000));
    const bookUrl = `${LIBRARY}${bookPath(BOOK_TITLE)}`;
    const sectionUrl = `${LIBRARY}${bookPath(`${BOOK_TITLE} 1`)}`;

    const uploader = await goToPageWithUser(context, bookUrl, BROWSER_SETTINGS.enUser);
    const errors: string[] = [];
    uploader.on('pageerror', (error) => errors.push(error.message));
    await expect(uploader.locator('.communityBookStatusBanner')).toContainText('Pending Review', { timeout: t(30000) });
    await uploader.goto(sectionUrl);
    await expect(uploader.getByText(SECTION_TEXTS[0]).first()).toBeVisible({ timeout: t(30000) });
    expect(errors).toEqual([]);

    const anonymousContext = await browser.newContext({ ignoreHTTPSErrors: true });
    const anonymous = await anonymousContext.newPage();
    await anonymous.goto(sectionUrl);
    await expect(anonymous.getByText(SECTION_TEXTS[0])).toHaveCount(0);
    await anonymousContext.close();
  });

  test('CB-003: after the uploader fetched the same URL, an anonymous fetch still gets no text', async () => {
    const uploader = await apiAs(BROWSER_SETTINGS.enUser);
    await uploader.get(sectionApiPath(BOOK_TITLE));
    await uploader.get(bookPath(BOOK_TITLE));
    await uploader.dispose();

    const anonymous = await apiAs(null);
    const response = await anonymous.get(sectionApiPath(BOOK_TITLE));
    expect(response.status()).toBe(404);
    expect(await response.text()).not.toContain(SECTION_TEXTS[0]);
    await anonymous.dispose();
  });

  test('CB-004: confirming again with the same token returns the same book', async () => {
    const uploader = await apiAs(BROWSER_SETTINGS.enUser);
    const response = await post(uploader, '/api/community-books/confirm', { data: { upload_token: uploadToken } });
    expect(response.status()).toBe(200);
    expect((await response.json()).index_title).toBe(BOOK_TITLE);

    const mine = await (await uploader.get('/api/community-books/?mine=true')).json();
    expect(mine.books.filter((book: { title: string }) => book.title === BOOK_TITLE)).toHaveLength(1);
    await uploader.dispose();
  });

  test('CB-005: staff approve the book, and it renders publicly with a flat text array', async () => {
    const admin = await apiAs(BROWSER_SETTINGS.enAdmin);
    const approved = await post(admin, `/api/community-books/${encodeURIComponent(BOOK_TITLE)}/approve`);
    expect([approved.status(), (await approved.json()).status]).toEqual([200, 'approved']);
    await admin.dispose();

    const anonymous = await apiAs(null);
    await expect
      .poll(async () => (await anonymous.get(sectionApiPath(BOOK_TITLE))).status(), { timeout: t(60000) })
      .toBe(200);
    const body = await (await anonymous.get(sectionApiPath(BOOK_TITLE))).json();
    expect(body.text).toEqual(SECTION_TEXTS);
    expect((await anonymous.get(bookPath(BOOK_TITLE))).status()).toBe(200);
    await anonymous.dispose();
  });

  test('CB-006: the approved book is listed in the Community TOC within 60 seconds', async () => {
    test.setTimeout(t(120000));
    const anonymous = await apiAs(null);
    await expect
      .poll(
        async () => {
          const response = await anonymous.get('/api/index');
          if (response.status() !== 200) return '';
          const toc: { category?: string }[] = await response.json();
          return JSON.stringify(toc.find((node) => node.category === 'Community') ?? {});
        },
        { timeout: t(60000), intervals: [2000] },
      )
      .toContain(BOOK_TITLE);
    await anonymous.dispose();
  });

  const hostile: [string, string, () => Buffer, number][] = [
    ['CB-007: a renamed binary is rejected', 'Binary', renamedBinary, 400],
    ['CB-008: a zip bomb is rejected', 'Bomb', zipBomb, 400],
    ['CB-009: a zip without word/document.xml is rejected', 'NoDocument', zipWithoutDocument, 400],
    ['CB-010: an 11 MB file is rejected', 'Oversized', oversizedDocx, 400],
  ];

  for (const [name, label, build, status] of hostile) {
    test(name, async () => {
      test.setTimeout(t(120000));
      const uploader = await apiAs(BROWSER_SETTINGS.enUser);
      const response = await upload(uploader, `${HOSTILE_PREFIX} ${label}`, build());
      expect(response.status()).toBe(status);
      expect((await response.json()).error).toBeTruthy();
      await uploader.dispose();
    });
  }

  test('CB-011: no book exists for any hostile title', async () => {
    const admin = await apiAs(BROWSER_SETTINGS.enAdmin);
    const listing = await (await admin.get('/api/community-books/?limit=100')).json();
    const titles: string[] = listing.books.map((book: { title: string }) => book.title);
    expect(titles.filter((title) => title.startsWith(HOSTILE_PREFIX))).toEqual([]);
    expect(titles).toContain(BOOK_TITLE);
    await admin.dispose();
  });
});
