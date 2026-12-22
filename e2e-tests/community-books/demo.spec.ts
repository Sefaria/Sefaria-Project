/*
 * PURPOSE: A narrated, video-recorded walkthrough of the Community Books flow, for a viewer who has never seen it:
 * upload a .docx on Voices, preview its structure, confirm, read it as the uploader (pending banner), see that
 * the public gets a 404, approve it as staff (API only: there is no approve button in the UI yet) and see it public.
 *
 * Run it from the branch against the cauldron:
 *   git fetch origin && git checkout <this branch> && npm ci && npx playwright install chromium
 *   SANDBOX_URL=https://www.community-books.cauldron.sefaria.org \
 *     PLAYWRIGHT_USER_EMAIL=... PLAYWRIGHT_USER_PASSWORD=... \
 *     PLAYWRIGHT_SUPERUSER_EMAIL=... PLAYWRIGHT_SUPERUSER_PASSWORD=... \
 *     DEMO_HEADED=1 CI=1 npm run demo:community-books
 * The staff credentials are optional (without them the last step only explains moderation). Leave DEMO_HEADED
 * unset to run headless. The video lands in e2e-tests/e2e-test-logs/demo/ and its path is printed at the end.
 * DEMO_CLEANUP=1 removes the book afterwards, but only on the local stack; on a cauldron the title is printed.
 * The book is kept by default, so the demo leaves something to look at.
 */
import { test, expect, request as playwrightRequest, Page } from '@playwright/test';
import { execFileSync } from 'child_process';
import path from 'path';
import { goToPageWithUser } from '../utils';
import { BROWSER_SETTINGS, LANGUAGES } from '../globals';
import { MODULE_URLS } from '../constants';
import { CommunityBooksPage } from './communityBooksPage';
import { bookDocx } from './docx';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const LIBRARY = MODULE_URLS.EN.LIBRARY;
const DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
const HAS_STAFF = !!(process.env.PLAYWRIGHT_SUPERUSER_EMAIL && process.env.PLAYWRIGHT_SUPERUSER_PASSWORD);
const TOTAL_STEPS = 8;

// Titles may not contain hyphens or periods; Index capitalises the first letter.
const RUN_ID = Date.now().toString(36).slice(-5);
const BOOK_TITLE = `Demo ${RUN_ID} Book`;
const CHAPTERS = [
  {
    title: 'The Road to the Study House',
    sections: [
      { title: 'Morning Light', text: 'Before sunrise the lanes were quiet, and the first students walked toward the study house with their books under their arms.' },
      { title: 'The Open Door', text: 'The door was never locked. Anyone who wished to learn could sit at the long table and open a page.' },
    ],
  },
  {
    title: 'Questions at the Long Table',
    sections: [
      { title: 'Asking Well', text: 'A good question is a gift to the whole room, because it lets everyone think a little further than before.' },
      { title: 'Writing It Down', text: 'At the end of the day each student wrote down one idea to carry home and share with a neighbor.' },
    ],
  },
];
const bookPath = (title: string) => `/${encodeURIComponent(title.replace(/ /g, '_'))}`;

const BANNER_STYLE =
  'position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:2147483647;max-width:90%;' +
  'padding:14px 28px;border-radius:10px;background:rgba(10,20,40,0.88);color:#fff;' +
  'font:600 26px/1.3 system-ui,sans-serif;text-align:center;pointer-events:none;';

/** Shows a large caption banner at the top of the page (it survives navigation) and holds it long enough to read. */
async function caption(page: Page, text: string, holdMs = 2500) {
  await page.evaluate(
    ([message, style]) => {
      sessionStorage.setItem('demoCaption', message);
      let banner = document.getElementById('demo-caption');
      if (!banner) {
        banner = document.createElement('div');
        banner.id = 'demo-caption';
        banner.setAttribute('style', style);
        document.documentElement.appendChild(banner);
      }
      banner.textContent = message;
    },
    [text, BANNER_STYLE],
  );
  await page.waitForTimeout(holdMs);
}

test('Community books: a narrated walkthrough from upload to public', async ({ context }) => {
  test.setTimeout(10 * 60 * 1000);
  // Re-show the current caption after every navigation, so it stays on screen while the step runs.
  await context.addInitScript((style) => {
    document.addEventListener('DOMContentLoaded', () => {
      const message = sessionStorage.getItem('demoCaption');
      if (!message || document.getElementById('demo-caption')) return;
      const banner = document.createElement('div');
      banner.id = 'demo-caption';
      banner.setAttribute('style', style);
      banner.textContent = message;
      document.documentElement.appendChild(banner);
    });
  }, BANNER_STYLE);

  const captions: string[] = [];
  let step = 0;
  const say = async (page: Page, text: string, holdMs?: number) => {
    const line = `${++step}/${TOTAL_STEPS} · ${text}`;
    captions.push(line);
    await caption(page, line, holdMs);
  };

  // 1. Log in and open the upload page
  const page = await goToPageWithUser(context, `${MODULE_URLS.EN.VOICES}/community-upload`, BROWSER_SETTINGS.enUser);
  const form = new CommunityBooksPage(page, LANGUAGES.EN);
  await expect(page.getByLabel('Book Title (English)')).toBeVisible({ timeout: 30000 });
  await page.locator('.cookiesNotification .int-en div[role=button]').first().click({ timeout: 3000 }).catch(() => {});
  await say(page, 'Log in and open the upload page on Voices');

  // 2. Fill in the form
  await say(page, 'Describe the book: titles, structure, language, license');
  await page.getByLabel('Book Title (English)').fill(BOOK_TITLE);
  await page.getByLabel('Book Title (Hebrew)').fill(`ספר הדגמה ${RUN_ID}`);
  await page.getByLabel('Chapters + Sections').check();
  await page.locator('#language').selectOption('en');
  await page.locator('#descEn').fill('A short demo book: two chapters, two sections each, written to show the upload flow.');
  await page.locator('#license').selectOption({ index: 0 });
  await page.waitForTimeout(1500);
  await page.getByLabel(/I have read the/).check();
  await page.getByLabel(/I agree to the Sefaria Terms of Service/).check();

  // 3. Attach the .docx
  await say(page, 'Attach a Word document: Heading 2 = chapter, Heading 3 = section');
  await page.locator('input[type="file"]').setInputFiles({
    name: 'demo-book.docx',
    mimeType: DOCX_MIME,
    buffer: bookDocx(CHAPTERS),
  });
  await page.waitForTimeout(1500);

  // 4. Upload and preview
  await say(page, 'Upload & Preview: check the detected structure before submitting', 1500);
  const uploaded = await form.submitForPreview();
  expect(uploaded.status).toBe(200);
  await form.expectPreviewChapters(CHAPTERS.map((chapter) => chapter.title));
  await caption(page, `${step}/${TOTAL_STEPS} · The preview shows every chapter and its word count`, 4000);

  // 5. Confirm
  await say(page, 'Confirm Submission: the book is stored as Pending Review', 1500);
  const confirmed = await form.confirm();
  expect(confirmed.status).toBe(201);
  expect(confirmed.body.index_title).toBe(BOOK_TITLE);
  await form.expectSubmittedMessage();
  await page.waitForTimeout(3000);

  // 6. The uploader reads it in the Library
  await page.goto(`${LIBRARY}${bookPath(BOOK_TITLE)}`, { waitUntil: 'domcontentloaded' });
  await expect(page.locator('.communityBookStatusBanner')).toContainText('Pending Review', { timeout: 30000 });
  await say(page, 'The uploader reads it in the Library, with a Pending Review banner', 4000);
  await page.getByRole('link', { name: 'Start Reading' }).click();
  await expect(page.getByText(CHAPTERS[0].sections[0].text.slice(0, 40)).first()).toBeVisible({ timeout: 30000 });
  await caption(page, `${step}/${TOTAL_STEPS} · The uploader can read the text, section by section`, 3500);

  // 7. An anonymous visitor: the same context with its cookies cleared, so it stays in the one video
  await context.clearCookies();
  const hidden = await page.request.get(`${LIBRARY}${bookPath(BOOK_TITLE)}`);
  expect(hidden.status()).toBe(404);
  await page.goto(`${LIBRARY}${bookPath(BOOK_TITLE)}`, { waitUntil: 'domcontentloaded' });
  await say(page, 'A logged-out visitor opens the same page: not public yet (404)', 4000);
  await expect(page.getByText(CHAPTERS[0].sections[0].text.slice(0, 40))).toHaveCount(0);

  // 8. Moderation
  let finalStatus = 'Pending Review, waiting for a moderator';
  if (HAS_STAFF) {
    await say(page, 'A moderator approves it (an API call as the staff user; there is no approve button yet)', 3500);
    const admin = await playwrightRequest.newContext({
      baseURL: LIBRARY,
      ignoreHTTPSErrors: true,
      storageState: path.join(__dirname, '..', BROWSER_SETTINGS.enAdmin.file),
    });
    const { cookies } = await admin.storageState();
    const csrf = cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
    const approved = await admin.post(`/api/community-books/${encodeURIComponent(BOOK_TITLE)}/approve`, {
      headers: { 'X-CSRFToken': csrf, Referer: `${LIBRARY}/` },
    });
    expect(approved.status()).toBe(200);
    expect((await approved.json()).status).toBe('approved');
    await admin.dispose();
    await expect
      .poll(async () => (await page.request.get(`${LIBRARY}/api/texts/${encodeURIComponent(`${BOOK_TITLE} 1`)}?context=0`)).status(), {
        timeout: 120000,
      })
      .toBe(200);
    await page.goto(`${LIBRARY}${bookPath(`${BOOK_TITLE} 1`)}`, { waitUntil: 'domcontentloaded' });
    // A cold or caching pod can leave the first render on "Loading..."; reload until the text shows.
    await expect(async () => {
      if (!(await page.getByText(CHAPTERS[0].sections[0].text.slice(0, 40)).first().isVisible())) {
        await page.reload({ waitUntil: 'domcontentloaded' });
      }
      await expect(page.getByText(CHAPTERS[0].sections[0].text.slice(0, 40)).first()).toBeVisible({ timeout: 15000 });
    }).toPass({ timeout: 120000 });
    await caption(page, `${step}/${TOTAL_STEPS} · Approved: the logged-out visitor now reads the book`, 4500);
    finalStatus = 'approved and public';
  } else {
    await say(page, 'Next, a moderator approves the book (no staff login in this run); then it is public', 4000);
  }

  const done = `Done · the book is ${finalStatus}`;
  captions.push(done);
  await caption(page, done, 3500);

  console.log(`[demo] book title: ${BOOK_TITLE}`);
  console.log(`[demo] captions:\n${captions.join('\n')}`);
  const video = page.video();
  await context.close(); // flushes the video file
  console.log(`[demo] video: ${video ? await video.path() : '(none)'}`);

  if (process.env.DEMO_CLEANUP === '1') {
    const local = /^https?:\/\/(localhost|127\.0\.0\.1)(:|\/|$)/.test(process.env.SANDBOX_URL ?? '');
    if (local) {
      execFileSync(path.join(REPO_ROOT, 'venv/bin/python'), ['scripts/community_books_e2e_cleanup.py', '--prefix', `Demo ${RUN_ID}`], {
        cwd: REPO_ROOT,
        encoding: 'utf8',
      });
      console.log('[demo] book removed from the local stack');
    } else {
      console.log(`[demo] cauldron run: clean up in the pod with the book title "${BOOK_TITLE}"`);
    }
  }
});
