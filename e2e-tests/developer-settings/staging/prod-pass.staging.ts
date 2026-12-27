// Layout regressions from the Developer Settings prod pass: long text people type stays inside its box at every width,
// Hebrew alignment on phones and in key rows, and the publish form's dropdown following a rename. One project with a
// long name, organization, description, website and key name is made up front and deleted at the end.
import { Browser, BrowserContext, Page, expect, test } from '@playwright/test';
import { t } from '../../globals';

const EN = process.env.STAGING_URL!;
const HE = process.env.STAGING_URL_IL!;
const EMAIL = process.env.PLAYWRIGHT_DEV_USER_EMAIL || '';
const PASSWORD = process.env.PLAYWRIGHT_DEV_USER_PASSWORD || '';

const run = Date.now().toString(36);
const LONG = {
  name: `E2E-${run}-` + 'Longprojectnamewithoutanyspaces'.repeat(3),
  organization: 'Anorganizationnamethatkeepsgoing'.repeat(2),
  description: 'Adescriptionwithnospacesatall'.repeat(5).slice(0, 150),
  websiteUrl: `https://${'averyverylongsubdomainlabel'.repeat(2)}.${'anotherlonglabelhere'.repeat(2)}.org`,
  key: 'Akeynamewithnospacesthatrunsonandon'.repeat(2).slice(0, 100),
};
const WIDTHS = [320, 390, 1440];

test.describe.configure({ mode: 'serial' });

/** A signed-in context on one site. Each site has its own session cookie, so each signs in. */
async function signIn(browser: Browser, base: string, width = 1440): Promise<{ context: BrowserContext; page: Page }> {
  const context = await browser.newContext({ baseURL: base, viewport: { width, height: 900 } });
  // Without the cookie, a browser in Israel is sent from the English sign-in page to the Hebrew one.
  await context.addCookies([
    {
      name: 'interfaceLang',
      value: base === HE ? 'hebrew' : 'english',
      domain: '.' + new URL(base).hostname.replace(/^www\./, ''),
      path: '/',
    },
  ]);
  const page = await context.newPage();
  await page.goto('/login');
  const status = await page.evaluate(
    async ([email, password]) => {
      const csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
      const r = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
        body: JSON.stringify({ email, password }),
      });
      return r.status;
    },
    [EMAIL, PASSWORD]
  );
  expect(status, 'sign-in (a 401 means the account is gone: re-create it after the Sunday restore)').toBe(200);
  // A signed-in account is sent to the site of its saved interface language, so save this site's language.
  await page.goto(`/interface/${base === HE ? 'hebrew' : 'english'}`);
  return { context, page };
}

/** A same-origin call to the developer API with the page's cookies and CSRF token. */
async function api(page: Page, method: string, path: string, body?: unknown) {
  return page.evaluate(
    async ([method, path, body]) => {
      const csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
      const r = await fetch('/api/developer/' + path, {
        method: method as string,
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      return { status: r.status, json: await r.json().catch(() => null) };
    },
    [method, path, body] as const
  );
}

async function openHome(page: Page) {
  await page.goto('/settings/developer');
  const card = page.locator('.devE-project', { has: page.locator('.devE-projName', { hasText: LONG.name }) });
  await expect(card).toBeVisible({ timeout: t(45000) });
  return card;
}

/** Every box in the card that holds typed text, measured against the card and the window in one pass. */
async function overflow(page: Page, name: string) {
  return page.evaluate((name) => {
    const card = [...document.querySelectorAll('.devE-project')].find((c) =>
      (c.querySelector('.devE-projName')?.textContent || '').includes(name)
    )!;
    const box = card.getBoundingClientRect();
    const out: string[] = [];
    const doc = document.documentElement;
    if (doc.scrollWidth > doc.clientWidth + 1)
      out.push(`page scrolls sideways: ${doc.scrollWidth} > ${doc.clientWidth}`);
    for (const sel of ['.devE-projName', '.devE-desc', '.devE-siteLink', '.devE-keyName']) {
      for (const el of card.querySelectorAll(sel)) {
        const r = el.getBoundingClientRect();
        if (!r.width) continue; // hidden at this width
        if (r.left < box.left - 1 || r.right > box.right + 1) {
          out.push(
            `${sel} ${Math.round(r.left)}..${Math.round(r.right)} outside card ${Math.round(box.left)}..${Math.round(box.right)}`
          );
        }
      }
    }
    return out;
  }, name);
}

let projectId = '';

test.beforeAll(async ({ browser }) => {
  test.skip(!EMAIL || !PASSWORD, 'PLAYWRIGHT_DEV_USER_EMAIL and PLAYWRIGHT_DEV_USER_PASSWORD are not set');
  const { context, page } = await signIn(browser, EN);
  const { key: _label, ...fields } = LONG;
  const project = await api(page, 'POST', 'projects', {
    project: { ...fields, purpose: 'personal', aiAssisted: false, visibility: 'private' },
  });
  expect(project.status, JSON.stringify(project.json)).toBe(200);
  projectId = project.json.projectId;
  const key = await api(page, 'POST', `projects/${projectId}/keys`, { label: LONG.key });
  expect(key.status, JSON.stringify(key.json)).toBe(200);
  await context.close();
});

test.afterAll(async ({ browser }) => {
  if (!projectId) return;
  const { context, page } = await signIn(browser, EN);
  await api(page, 'DELETE', `projects/${projectId}`);
  await context.close();
});

for (const [lang, base] of [
  ['en', EN],
  ['he', HE],
] as const) {
  for (const width of WIDTHS) {
    test(`${lang} ${width}px: long project and key text stays inside the card`, async ({ browser }) => {
      const { context, page } = await signIn(browser, base, width);
      await openHome(page);
      expect(await overflow(page, LONG.name)).toEqual([]);
      await context.close();
    });
  }
}

test('en 320px and 1440px: the delete-key window does not scroll sideways for a long key name', async ({ browser }) => {
  for (const width of [320, 1440]) {
    const { context, page } = await signIn(browser, EN, width);
    const card = await openHome(page);
    const del = card.locator('[data-agent-action="delete-key"]').first();
    await del.focus();
    await del.press('Enter');
    const dialog = page.locator('.devE-deleteModal');
    await expect(dialog).toBeVisible({ timeout: t(10000) });
    const sideways = await dialog.evaluate((el) => el.scrollWidth - el.clientWidth);
    expect(sideways, `at ${width}px`).toBeLessThanOrEqual(1);
    await page.keyboard.press('Escape');
    await context.close();
  }
});

test('he 390px: the page title and the profile email line up on the right', async ({ browser }) => {
  const { context, page } = await signIn(browser, HE, 390);
  await openHome(page);
  const gaps = await page.evaluate(() => {
    const gap = (sel: string, within: string) => {
      const el = document.querySelector(sel);
      const box = document.querySelector(within);
      if (!el || !box) return null;
      const range = document.createRange();
      range.selectNodeContents(el);
      return Math.round(box.getBoundingClientRect().right - range.getBoundingClientRect().right);
    };
    return {
      title: gap('.devE-pageHeader h1', '.devE-pageHeader'),
      // the email's text against its own box: text-align decides where the text sits
      email: gap('.devE-profileEmail', '.devE-profileEmail'),
    };
  });
  expect(gaps.title, 'title text to the right edge of the header').not.toBeNull();
  expect(gaps.title!).toBeLessThanOrEqual(2);
  expect(gaps.email, 'email text to the right edge of its line').not.toBeNull();
  expect(gaps.email!).toBeLessThanOrEqual(2);
  await context.close();
});

test('he 1440px: an English key name sits on the right of its cell', async ({ browser }) => {
  const { context, page } = await signIn(browser, HE, 1440);
  const card = await openHome(page);
  const name = card.locator('.devE-keyNameText').first();
  await expect(name).toBeVisible();
  const sides = await name.evaluate((el) => {
    const cell = el.closest('td')!.getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents(el);
    const text = range.getBoundingClientRect();
    return { left: text.left - cell.left, right: cell.right - text.right };
  });
  expect(sides.right, JSON.stringify(sides)).toBeLessThan(sides.left + 1);
  await context.close();
});

test('en 1440px: the publish form dropdown follows a renamed project', async ({ browser }) => {
  const { context, page } = await signIn(browser, EN, 1440);
  const card = await openHome(page);
  const publish = card.locator('[data-agent-action="publish-project"]');
  await publish.focus();
  await publish.press('Enter');
  const picker = page.locator('#devESharePick .sefaria-select-value');
  // The picked project shows as a summary until its Edit button opens the fields.
  const projectSection = page.locator('section[aria-labelledby="devEShareProj"]');
  await projectSection.locator('.devE-summaryEdit').click({ timeout: t(45000) });
  const nameField = page.locator('#devEProjName');
  await expect(nameField).toBeVisible({ timeout: t(10000) });
  const renamed = `Renamed ${run}`;
  await nameField.fill(renamed);
  // The dropdown waits 2 seconds after typing stops; nothing is saved.
  await expect(picker).toHaveText(renamed, { timeout: t(10000) });
  await context.close();
});
