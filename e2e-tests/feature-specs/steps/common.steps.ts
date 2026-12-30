// Shared step vocabulary: generic sentences any feature file may use without new code.
// The list is in e2e-tests/feature-specs/STEP-VOCABULARY.md; keep the two in sync.
// Feature-specific steps go in their own file (e.g. steps/library/reader.steps.ts).
import { Page } from '@playwright/test';
import { Given, When, Then, expect, Module } from './fixtures';
import { LANGUAGES, t } from '../../globals';
import { escapeRegExp, interfacePattern, interfaceText, isInterfaceKey } from '../../support/interfaceText';

// ---- Who the visitor is ---------------------------------------------------------------

Given('I am a logged-out visitor', async ({ visitor }) => {
  visitor.who = 'logged out';
});

Given('I am logged in', async ({ visitor }) => {
  visitor.who = 'logged in';
});

Given('I am logged in as staff', async ({ visitor }) => {
  visitor.who = 'staff';
});

Given('the interface language is {word}', async ({ visitor }, language: string) => {
  const lang = { english: LANGUAGES.EN, hebrew: LANGUAGES.HE }[language.toLowerCase()];
  if (!lang) throw new Error(`Unknown interface language "${language}" (use English or Hebrew)`);
  visitor.lang = lang;
});

// Quoted interface text may be a Weblate key ("area.element.role"): the step looks it up in the
// interface language. A quoted string that is not a key is plain text, matched as before.
const named = (text: string, language: string) => interfaceText(text, language);

// ---- Going places -----------------------------------------------------------------------

When('I open the {word} page {string}', async ({ visitor }, module: string, path: string) => {
  if (module !== 'Library' && module !== 'Voices' && module !== 'Developers') {
    throw new Error(`Unknown module "${module}" (use Library, Voices or Developers)`);
  }
  await visitor.goto(visitor.urlFor(module as Module, path));
});

When('I click the {string} link', async ({ visitor }, name: string) => {
  const page = await visitor.page();
  // A link that opens a new tab says so after its name, so a key matches the start of its name.
  const link = isInterfaceKey(name)
    ? page.getByRole('link', { name: new RegExp('^' + escapeRegExp(named(name, visitor.lang))) })
    : page.getByRole('link', { name, exact: true });
  await link.first().click();
});

When('I click the {string} button', async ({ visitor }, name: string) => {
  const page = await visitor.page();
  await page
    .getByRole('button', { name: named(name, visitor.lang), exact: true })
    .first()
    .click();
});

When('I press Escape', async ({ visitor }) => {
  await (await visitor.page()).keyboard.press('Escape');
});

// ---- What the visitor sees ---------------------------------------------------------------

// Interface text with a {placeholder} left open (a time) matches any text there, as a whole line.
const onPage = (page: Page, text: string, language: string) =>
  page.getByText(isInterfaceKey(text) ? interfacePattern(text, language) : text, { exact: false });

Then('I see {string}', async ({ visitor }, text: string) => {
  const page = await visitor.page();
  await expect(onPage(page, text, visitor.lang).first()).toBeVisible({ timeout: t(15000) });
});

// Same as "I see", for the second half of a sequence ("... and then I see ...").
Then('then I see {string}', async ({ visitor }, text: string) => {
  const page = await visitor.page();
  await expect(onPage(page, text, visitor.lang).first()).toBeVisible({ timeout: t(15000) });
});

Then('I do not see {string}', async ({ visitor }, text: string) => {
  const page = await visitor.page();
  await expect(onPage(page, text, visitor.lang)).toHaveCount(0, { timeout: t(15000) });
});

Then('I see a {string} link', async ({ visitor }, name: string) => {
  const page = await visitor.page();
  await expect(page.getByRole('link', { name: named(name, visitor.lang), exact: true }).first()).toBeVisible({
    timeout: t(15000),
  });
});

Then('I see a {string} button', async ({ visitor }, name: string) => {
  const page = await visitor.page();
  await expect(page.getByRole('button', { name: named(name, visitor.lang), exact: true }).first()).toBeVisible({
    timeout: t(15000),
  });
});

// Same check, worded with the button's name after the noun.
Then('I see a button {string}', async ({ visitor }, name: string) => {
  const page = await visitor.page();
  await expect(page.getByRole('button', { name: named(name, visitor.lang), exact: true }).first()).toBeVisible({
    timeout: t(15000),
  });
});

Then('the address contains {string}', async ({ visitor }, fragment: string) => {
  const page = await visitor.page();
  await expect(page).toHaveURL(new RegExp(fragment.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')), {
    timeout: t(15000),
  });
});

Then('the page title contains {string}', async ({ visitor }, fragment: string) => {
  const page = await visitor.page();
  await expect(page).toHaveTitle(new RegExp(fragment.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')), {
    timeout: t(15000),
  });
});
