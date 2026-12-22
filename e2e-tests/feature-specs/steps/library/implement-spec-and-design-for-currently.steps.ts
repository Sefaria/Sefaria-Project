// Steps for features/library/implement-spec-and-design-for-currently.feature (Currently Learning).
// Plumbing only: locators, waits and test data live in the CurrentlyLearningPage page object.
//
// Test data
// - Logged in: the scenario's first data step empties the test account's reading history and resets
//   its prompts, then reads are posted to /api/profile/sync with their own time.
//   The account is the suite's shared test user, so two of these scenarios running at once (or one
//   beside another suite that reads history) change each other's data: run this feature with one
//   worker, or give each worker its own account.
// - Logged out: reads go through the app's own Sefaria.saveUserHistory, with the page clock set to
//   the time of each read.
// - Time: steps that need seconds to pass use the page clock, installed by a Given step before the
//   page under test loads.
import { Given, When, Then, After, expect, Visitor } from '../fixtures';
import { testUser, t, LANGUAGES } from '../../../globals';
import type { CurrentlyLearningPage, PromptState, Read, SignInProvider } from '../../../pages/currentlyLearningPage';

const MINUTE = 60;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

// Texts every Sefaria library has, for "I have read N texts".
const BOOKS = [
  'Genesis',
  'Exodus',
  'Leviticus',
  'Numbers',
  'Deuteronomy',
  'Joshua',
  'Judges',
  'I Samuel',
  'II Samuel',
  'I Kings',
  'II Kings',
  'Isaiah',
  'Jeremiah',
  'Ezekiel',
  'Hosea',
  'Joel',
  'Amos',
  'Jonah',
  'Micah',
  'Psalms',
  'Proverbs',
  'Job',
  'Ruth',
  'Esther',
  'Daniel',
  'Ezra',
  'Nehemiah',
  'Ecclesiastes',
  'Lamentations',
  'Song of Songs',
];

// Long index titles, for a row too narrow for its title; the first one this library has is used.
const LONG_TITLE_REFS = [
  'Mishneh Torah, Sanhedrin and the Penalties within Their Jurisdiction 1:1',
  'Mishneh Torah, Foreign Worship and Customs of the Nations 1:1',
  'Mishneh Torah, Positive Mitzvot 1',
];

type ReadSpec = { ref: string; ago?: number; at?: number; versions?: Record<string, unknown>; secondary?: boolean };
type NotedRead = Read & { book: string };

const now = () => Math.floor(Date.now() / 1000);
const bookOf = (ref: string) => ref.replace(/\s+[\d:.\-ab]+$/, '');
const pathOf = (ref: string) => `/${ref.replace(/[ :]/g, '.')}`;
const cl = async (visitor: Visitor): Promise<CurrentlyLearningPage> => (await visitor.pm()).onCurrentlyLearning();
const reads = (visitor: Visitor) => (visitor.notes.reads ??= []) as NotedRead[];
const loggedIn = (visitor: Visitor) => visitor.who === 'logged in';

/** Once per scenario, before its first data: a logged-in reader starts with no history and fresh prompts. */
async function prepare(visitor: Visitor, prompts: PromptState = {}): Promise<CurrentlyLearningPage> {
  await visitor.page();
  const page = await cl(visitor);
  if (visitor.notes.prepared) return page;
  visitor.notes.prepared = true;
  visitor.notes.startedAt = now();
  if (loggedIn(visitor)) {
    await page.expectLoggedIn();
    await page.resetAccount(prompts, { keepHistoryOff: !!visitor.notes.historyOff });
  } else if (Object.keys(prompts).length) {
    await page.setAnonPrompts(prompts);
  }
  return page;
}

async function setPrompts(visitor: Visitor, prompts: PromptState): Promise<CurrentlyLearningPage> {
  const fresh = !visitor.notes.prepared;
  const page = await prepare(visitor, prompts);
  if (!fresh) await (loggedIn(visitor) ? page.setAccountPrompts(prompts) : page.setAnonPrompts(prompts));
  return page;
}

/** The reader read these, each `ago` seconds ago (or at `at`), in the order given. */
async function read(visitor: Visitor, specs: ReadSpec[]): Promise<void> {
  const page = await prepare(visitor);
  const stamp = now();
  const added: NotedRead[] = specs.map(({ ref, ago = 2, at, versions, secondary }) => ({
    ref,
    at: at ?? stamp - ago,
    versions,
    secondary,
    book: bookOf(ref),
  }));
  // Reads from the past drive prompts that count time: fake the clock before the reader loads.
  if (added.some((r) => stamp - r.at > MINUTE)) await page.installClock();
  reads(visitor).push(...added);
  await (loggedIn(visitor) ? page.saveAccountReads(added) : page.saveAnonReads(reads(visitor)));
}

/** `count` reads of different texts, oldest first, `spacing` seconds apart, the newest `newestAgo` seconds ago. */
function otherTexts(visitor: Visitor, count: number, spacing = 2, newestAgo = 2): ReadSpec[] {
  const used = new Set(reads(visitor).map((r) => r.book));
  const books = BOOKS.filter((book) => !used.has(book)).slice(0, count);
  if (books.length < count) throw new Error(`Only ${books.length} unused texts left for "${count} texts"`);
  return books.map((book, i) => ({ ref: `${book} 1:1`, ago: newestAgo + (count - 1 - i) * spacing }));
}

const inOrder = (refs: string[]): ReadSpec[] => refs.map((ref, i) => ({ ref, ago: 2 + (refs.length - 1 - i) * 2 }));

/** Reads still kept by a logged-out browser: within 14 days, newest first. */
const keptReads = (visitor: Visitor) =>
  [...reads(visitor)].filter((r) => now() - r.at < 14 * DAY).sort((a, b) => b.at - a.at);

async function openReader(visitor: Visitor, path: string): Promise<void> {
  await visitor.goto(visitor.urlFor('Library', path));
}

/** Read Exodus 3:1 two hours ago, come back at 3:12: the welcome back card shows. */
async function seeWelcomeCard(visitor: Visitor): Promise<CurrentlyLearningPage> {
  await read(visitor, [{ ref: 'Exodus 3:1', ago: 2 * HOUR }]);
  await openReader(visitor, '/Exodus.3.12');
  const page = await cl(visitor);
  await page.expectPromptVisible('card');
  return page;
}

async function seeFirstReadNote(visitor: Visitor): Promise<void> {
  const page = await setPrompts(visitor, { firstReadShown: false });
  await page.installClock();
  await openReader(visitor, '/Genesis.1');
  await page.passSeconds(31);
  await page.expectPromptVisible('note');
}

/** Logged out: Take me there on the welcome back card, then the sign-up step 1.5 seconds later. */
async function seeSignUpStep(visitor: Visitor, path = '/Exodus.3.1'): Promise<void> {
  const page = await seeWelcomeCard(visitor);
  await page.clickText('currently_learning.welcome.go_button');
  await page.passSeconds(2);
  await page.expectPromptVisible('step');
  await page.expectPath(path);
}

/**
 * Log in through the log-in page. The places kept by the browser are held back while the account is
 * emptied, then put back, so the page load that follows is the first one that can move them.
 */
async function logIn(visitor: Visitor, { historyOff = false } = {}): Promise<void> {
  await visitor.page();
  const page = await cl(visitor);
  const kept = await page.takeAnonHistoryCookies();
  page.countNativeDialogs();
  await visitor.goto(visitor.urlFor('Library', '/login'));
  await (await visitor.pm()).onLoginPage().loginAs(testUser);
  visitor.who = 'logged in';
  await page.expectLoggedIn();
  visitor.notes.prepared = true;
  visitor.notes.startedAt ??= now();
  visitor.notes.historyOff = historyOff;
  await page.resetAccount({}, { keepHistoryOff: historyOff });
  await page.restoreCookies(kept);
  await page.reload();
}

const NEEDS_SIGN_UP =
  'needs sign-up of a new account in the test environment: registration is behind a captcha, so the story ' +
  'cannot create an account (a captcha test key or a registration bypass for the test environment would do)';

// Whatever a scenario changed on the shared account that later scenarios must not inherit.
After(async ({ visitor }) => {
  if (!visitor.notes.historyOff && !visitor.notes.savedSomething) return;
  const page = await cl(visitor);
  if (visitor.notes.historyOff) await page.setReadingHistory(true);
  if (visitor.notes.savedSomething) await page.unsaveSince(visitor.notes.startedAt as number);
});

// ---- What I read ---------------------------------------------------------------------------

Given('I read {string} today', async ({ visitor }, ref: string) => {
  await read(visitor, [{ ref }]);
});

Given('I read {string}', async ({ visitor }, ref: string) => {
  await read(visitor, [{ ref }]);
});

Given('I have read {string}', async ({ visitor }, ref: string) => {
  await read(visitor, [{ ref }]);
});

Given('I read {string} on November {int} of this year', async ({ visitor }, ref: string, day: number) => {
  // 17:00 UTC is midday in the suite's time zone (America/New_York)
  await read(visitor, [{ ref, at: Date.UTC(new Date().getFullYear(), 10, day, 17) / 1000 }]);
});

Given('I read {string} on December {int} of last year', async ({ visitor }, ref: string, day: number) => {
  await read(visitor, [{ ref, at: Date.UTC(new Date().getFullYear() - 1, 11, day, 17) / 1000 }]);
});

Given('I read {string} {int} minutes ago', async ({ visitor }, ref: string, minutes: number) => {
  await read(visitor, [{ ref, ago: minutes * MINUTE }]);
});

Given('I read {string} {int} hours ago', async ({ visitor }, ref: string, hours: number) => {
  await read(visitor, [{ ref, ago: hours * HOUR }]);
});

Given('I read {string} {int} days ago', async ({ visitor }, ref: string, days: number) => {
  await read(visitor, [{ ref, ago: days * DAY }]);
});

Given('I read {string}, then {string}', async ({ visitor }, first: string, second: string) => {
  await read(visitor, inOrder([first, second]));
});

Given('I read {string}, then {string}, then {string}', async ({ visitor }, a: string, b: string, c: string) => {
  await read(visitor, inOrder([a, b, c]));
});

Given(
  'I read {string}, then {string}, then {string}, then {string}',
  async ({ visitor }, a: string, b: string, c: string, d: string) => {
    await read(visitor, inOrder([a, b, c, d]));
  }
);

Given('I read {string}, {string} and {string}', async ({ visitor }, a: string, b: string, c: string) => {
  await read(visitor, inOrder([a, b, c]));
});

Given('I read {string} in a non-default English version', async ({ visitor }, ref: string) => {
  const page = await prepare(visitor);
  const version = await page.nonDefaultEnglishVersion(ref);
  visitor.notes.version = version.versionTitle;
  await read(visitor, [{ ref, versions: { en: version } }]);
});

Given('I read a text with a title too long for its row', async ({ visitor }) => {
  const page = await prepare(visitor);
  const text = await page.firstExistingRef(LONG_TITLE_REFS);
  visitor.notes.longBook = text.book;
  await read(visitor, [{ ref: text.ref }]);
});

Given('I read a source sheet', async ({ visitor }) => {
  const page = await prepare(visitor);
  await read(visitor, [{ ref: `Sheet ${await page.anySheetId()}` }]);
});

Given(
  'I read {string} only in the resources panel beside {string}',
  async ({ visitor }, ref: string, beside: string) => {
    // The reader reports a text shown in the resources panel as a "secondary" read.
    await read(visitor, [
      { ref: beside, ago: 3 },
      { ref, secondary: true },
    ]);
  }
);

Given('I have read {int} texts', async ({ visitor }, count: number) => {
  await read(visitor, otherTexts(visitor, count));
});

Given('I have read {int} text', async ({ visitor }, count: number) => {
  await read(visitor, otherTexts(visitor, count));
});

Given('I have {int} activity entries', async ({ visitor }, count: number) => {
  // Each read is of a different text, so no two join into one entry.
  await read(visitor, otherTexts(visitor, count));
});

Given('then I read {int} other texts', async ({ visitor }, count: number) => {
  await read(visitor, otherTexts(visitor, count, MINUTE, 5 * MINUTE));
});

Given('I read {int} texts, the oldest {int} hours ago', async ({ visitor }, count: number, hours: number) => {
  const texts = otherTexts(visitor, count, 20 * MINUTE, 20 * MINUTE);
  texts[0].ago = hours * HOUR;
  await read(visitor, texts);
});

Given('I read one more text {int} days ago', async ({ visitor }, days: number) => {
  const [text] = otherTexts(visitor, 1);
  await read(visitor, [{ ...text, ago: days * DAY }]);
});

Given('I have read nothing', async ({ visitor }) => {
  const page = await prepare(visitor);
  if (!loggedIn(visitor)) await page.expectNoAnonHistory();
});

Given('no place has ever been saved for me', async ({ visitor }) => {
  const page = await setPrompts(visitor, { firstReadShown: false });
  await page.installClock();
  if (!loggedIn(visitor)) await page.expectNoAnonHistory();
});

Given('I have seen the first-read note', async ({ visitor }) => {
  const page = await setPrompts(visitor, { firstReadShown: true });
  await page.installClock();
});

Given('I have saved nothing', async ({ visitor }) => {
  const page = await prepare(visitor);
  await page.unsaveEverything();
});

Given('I am logged in with reading history off', async ({ visitor }) => {
  visitor.who = 'logged in';
  visitor.notes.historyOff = true;
  await prepare(visitor);
  // Load again: the page that was open was rendered while history was still on.
  await visitor.goto(visitor.urlFor('Library'));
});

// ---- Windows ---------------------------------------------------------------------------------

Given('my window is {int} pixels wide', async ({ visitor }, width: number) => {
  await visitor.page();
  await (await cl(visitor)).setWindowWidth(width);
});

Given('my desktop window is {int} pixels wide', async ({ visitor }, width: number) => {
  await visitor.page();
  await (await cl(visitor)).setWindowWidth(width);
});

When('I rotate the phone to landscape', async ({ visitor }) => {
  await (await cl(visitor)).rotateToLandscape();
});

When('I reload the page', async ({ visitor }) => {
  await (await cl(visitor)).reload();
});

// ---- Interface text --------------------------------------------------------------------------

Then('I see the interface text {string}', async ({ visitor }, key: string) => {
  await (await cl(visitor)).expectTextVisible(key);
});

Then('I do not see the interface text {string}', async ({ visitor }, key: string) => {
  await (await cl(visitor)).expectTextHidden(key);
});

When('I click the interface text {string}', async ({ visitor }, key: string) => {
  const page = await cl(visitor);
  if (key === 'connections_panel.save_to_favorites') visitor.notes.savedSomething = loggedIn(visitor);
  await page.clickText(key);
});

Then(
  'I see the interface text {string} above the interface text {string}',
  async ({ visitor }, upper: string, lower: string) => {
    await (await cl(visitor)).expectTextAbove(upper, lower);
  }
);

Then('I see the interface text {string} with the count {string}', async ({ visitor }, key: string, count: string) => {
  await (await cl(visitor)).expectAllHistoryCount(key, count);
});

Then('I see the interface text {string} followed by {string}', async ({ visitor }, key: string, value: string) => {
  await (await cl(visitor)).expectTextFollowedBy(key, value);
});

Then(
  'after {float} seconds I see the interface text {string} followed by {string}',
  async ({ visitor }, seconds: number, key: string, value: string) => {
    const page = await cl(visitor);
    await page.passSeconds(seconds);
    await page.expectPromptVisible('step');
    await page.expectTextFollowedBy(key, value);
  }
);

Then('I see a link with the interface text {string}', async ({ visitor }, key: string) => {
  await (await cl(visitor)).expectLinkWithText(key);
});

Then(
  'I see a link with the interface text {string} that goes to {string}',
  async ({ visitor }, key: string, href: string) => {
    await (await cl(visitor)).expectLinkWithText(key, href);
  }
);

// ---- Rows ------------------------------------------------------------------------------------

Then('the row for {string} shows the place {string}', async ({ visitor }, book: string, place: string) => {
  await (await cl(visitor)).expectRowPlace(book, place);
});

Then('the row for {string} shows the interface text {string}', async ({ visitor }, book: string, key: string) => {
  await (await cl(visitor)).expectRowDayText(book, key);
});

Then(
  'the row for {string} shows the place {string} and the interface text {string}',
  async ({ visitor }, book: string, place: string, key: string) => {
    const page = await cl(visitor);
    await page.expectRowPlace(book, place);
    await page.expectRowDayText(book, key);
  }
);

Then(
  'the row for {string} does not show the day or the interface text {string}',
  async ({ visitor }, book: string, key: string) => {
    visitor.notes.row = book;
    await (await cl(visitor)).expectRowHidesDayAndLabel(book, key);
  }
);

Then('a screen reader hears the day and the interface text {string} for that row', async ({ visitor }, key: string) => {
  await (await cl(visitor)).expectScreenReaderHearsDayAndLabel(visitor.notes.row as string, key);
});

Then('the row for {string} shows {string}', async ({ visitor }, book: string, day: string) => {
  await (await cl(visitor)).expectRowDay(book, day);
});

Then("the row for {string} shows {string} with last year's year", async ({ visitor }, book: string, day: string) => {
  const lastYear = new Date().getFullYear() - 1;
  await (await cl(visitor)).expectRowDay(book, new RegExp(`^${day}, ${lastYear}$`));
});

Then('the row for {string} shows its place in Hebrew numbering', async ({ visitor }, book: string) => {
  await (await cl(visitor)).expectRowPlaceInHebrew(book);
});

Then('the row for {string} has no expand control', async ({ visitor }, book: string) => {
  await (await cl(visitor)).expectRowHasNoExpandControl(book);
});

Then("the row's title ends with {string}", async ({ visitor }, ending: string) => {
  expect(ending, 'the only ending a row can be cut off with').toBe('…');
  await (await cl(visitor)).expectRowTitleEllipsized(visitor.notes.longBook as string);
});

Then('the row has no hover text', async ({ visitor }) => {
  await (await cl(visitor)).expectRowHasNoHoverText(visitor.notes.longBook as string);
});

When('I click the row for {string}', async ({ visitor }, book: string) => {
  await (await cl(visitor)).clickRow(book);
});

Then('the rows are {string} then {string}', async ({ visitor }, first: string, second: string) => {
  await (await cl(visitor)).expectRowBooks([first, second]);
});

Then('there is one row for {string}', async ({ visitor }, book: string) => {
  await (await cl(visitor)).expectRowsFor(book, 1);
});

Then('the first row is {string}', async ({ visitor }, book: string) => {
  await (await cl(visitor)).expectFirstRow(book);
});

Then('I do not see a row for the sheet', async ({ visitor }) => {
  await (await cl(visitor)).expectNoRowFor('Sheet');
});

Then('I do not see a row for {string}', async ({ visitor }, title: string) => {
  await (await cl(visitor)).expectNoRowFor(title);
});

Then('I see {int} rows', async ({ visitor }, count: number) => {
  await (await cl(visitor)).expectRowCount(count);
});

Then('I see {int} row', async ({ visitor }, count: number) => {
  await (await cl(visitor)).expectRowCount(count);
});

Then('I see {int} row, for {string}', async ({ visitor }, count: number, book: string) => {
  const page = await cl(visitor);
  await page.expectRowCount(count);
  await page.expectFirstRow(book);
});

Then('I see {int} rows, one per text', async ({ visitor }, count: number) => {
  const page = await cl(visitor);
  await page.expectRowCount(count);
  await page.expectOneRowPerText();
});

Then('I see no rows', async ({ visitor }) => {
  await (await cl(visitor)).expectNoRows();
});

Then('the sample rows are hidden from screen readers', async ({ visitor }) => {
  await (await cl(visitor)).expectSampleRowsHiddenFromScreenReaders();
});

// ---- Reader ----------------------------------------------------------------------------------

Then('the reader opens at {string}', async ({ visitor }, ref: string) => {
  await (await cl(visitor)).expectReaderAt(ref);
});

Then('the reader is at {string}', async ({ visitor }, ref: string) => {
  await (await cl(visitor)).expectReaderAt(ref);
});

Then('the same English version is open', async ({ visitor }) => {
  await (await cl(visitor)).expectVersionOpen(visitor.notes.version as string);
});

When('I scroll to {string} and stay there', async ({ visitor, $testInfo }, ref: string) => {
  // The reader saves a place only after its reader has stayed on it, in real time here: the page
  // was opened by a shared step, before any clock could be installed.
  $testInfo.setTimeout(t(120000));
  const page = await prepare(visitor);
  const saved = page.waitForReadSaved(ref);
  await page.scrollToSegment(ref);
  await saved;
});

When('I open the Library page {string} without moving', async ({ visitor, $testInfo }, path: string) => {
  $testInfo.setTimeout(t(120000));
  const page = await prepare(visitor);
  // "/Genesis.6" is saved as the section "Genesis 6"; the server keeps its first segment.
  const saved = page.waitForReadSaved(path.replace(/^\//, '').replace(/\./g, ' '));
  await openReader(visitor, path);
  await saved;
});

When('I open the library homepage in a compare panel', async ({ visitor }) => {
  const panel = (await visitor.pm()).onResourcePanel();
  await panel.clickFirstSegmentToOpen();
  await panel.toolsButton('Compare Text').click();
});

Then('the compare panel does not show the interface text {string}', async ({ visitor }, key: string) => {
  await (await cl(visitor)).expectComparePanelWithoutText(key);
});

When(
  'I open {string} in the left panel and {string} in the right panel',
  async ({ visitor }, left: string, right: string) => {
    // The address's first panel is the leading one: left in English, right in Hebrew.
    const [first, second] = visitor.lang === LANGUAGES.HE ? [right, left] : [left, right];
    await openReader(visitor, `${pathOf(first)}?${new URLSearchParams({ p2: pathOf(second).slice(1) })}`);
    await (await cl(visitor)).expectPanelsSideBySide(left, right);
  }
);

When('I open a page of {string} that shows the translation banner', async ({ visitor }, ref: string) => {
  const page = await cl(visitor);
  await page.showTranslationBannerOnNextLoad();
  await openReader(visitor, `${pathOf(ref)}?lang=bi`);
  await page.expectTranslationBanner();
});

When('I arrive at {string} from a Google search result', async ({ visitor }, path: string) => {
  await (await cl(visitor)).arriveFrom(visitor.urlFor('Library', path), 'https://www.google.com/');
});

Then('I see the mobile site header and the multi-panel reader', async ({ visitor }) => {
  await (await cl(visitor)).expectMobileHeaderWithMultiPanelReader();
});

// ---- Homepage section ------------------------------------------------------------------------

Then('I see {int} Currently Learning cards', async ({ visitor }, count: number) => {
  await (await cl(visitor)).expectHomeItems('card', count);
});

Then('I see {int} Currently Learning card', async ({ visitor }, count: number) => {
  await (await cl(visitor)).expectHomeItems('card', count);
});

Then('I see {int} Currently Learning card, for {string}', async ({ visitor }, count: number, book: string) => {
  await (await cl(visitor)).expectHomeItems('card', count, book);
});

Then('I see {int} Currently Learning rows', async ({ visitor }, count: number) => {
  await (await cl(visitor)).expectHomeItems('row', count);
});

Then('I see {int} Currently Learning row', async ({ visitor }, count: number) => {
  await (await cl(visitor)).expectHomeItems('row', count);
});

Then('I see {int} Currently Learning row, for {string}', async ({ visitor }, count: number, book: string) => {
  await (await cl(visitor)).expectHomeItems('row', count, book);
});

Then('I see {int} Currently Learning cards in one row', async ({ visitor }, count: number) => {
  await (await cl(visitor)).expectHomeCardsInOneRow(count);
});

Then('the third text is not shown', async ({ visitor }) => {
  const third = [...reads(visitor)].sort((a, b) => b.at - a.at)[2];
  await (await cl(visitor)).expectHomeDoesNotShow(third.book);
});

Then('I see {string} and not {string} in Currently Learning', async ({ visitor }, shown: string, hidden: string) => {
  const page = await cl(visitor);
  await page.expectHomeShows([shown]);
  await page.expectHomeDoesNotShow(hidden);
});

Then(
  'my Currently Learning shows {string}, {string} and {string}',
  async ({ visitor }, a: string, b: string, c: string) => {
    await (await cl(visitor)).expectHomeShows([a, b, c]);
  }
);

Then('the sign-up line starts with the interface text {string}', async ({ visitor }, key: string) => {
  await (await cl(visitor)).expectSignUpLineStartsWith(key);
});

Then('the sign-up prompt has no close button', async ({ visitor }) => {
  await (await cl(visitor)).expectSignUpPromptHasNoCloseButton();
});

// ---- History icon and list -------------------------------------------------------------------

Then('I see the history icon', async ({ visitor }) => {
  await (await cl(visitor)).expectHistoryIcon();
});

Then('I do not see the history icon', async ({ visitor }) => {
  await (await cl(visitor)).expectNoHistoryIcon();
});

Then(
  'I see the history icon in the site header next to the interface text {string}',
  async ({ visitor }, key: string) => {
    expect(key, 'the header icon the history icon sits beside').toBe('common.saved');
    const page = await cl(visitor);
    await page.expectHistoryIcon();
    await page.expectHistoryIconNextToSaved();
  }
);

Then('I see the history icon at the end of the site header', async ({ visitor }) => {
  await (await cl(visitor)).expectHistoryIconEndsMobileHeader();
});

Then('the history icon is where the toggle was', async ({ visitor }) => {
  await (await cl(visitor)).expectHistoryIconEndsMobileHeader();
});

Then('I see the history icon in the reader bar', async ({ visitor }) => {
  await (await cl(visitor)).expectHistoryIconInReaderBar();
});

Then('the history icon is in its active state', async ({ visitor }) => {
  await (await cl(visitor)).expectHistoryIconActive();
});

When('I click the history icon', async ({ visitor }) => {
  await (await cl(visitor)).clickHistoryIcon();
});

When('I open the history list', async ({ visitor }) => {
  await visitor.page();
  await (await cl(visitor)).openHistoryList();
});

Given('the history list is open', async ({ visitor }) => {
  await visitor.page();
  await (await cl(visitor)).openHistoryList();
});

When('I close the history list', async ({ visitor }) => {
  await (await cl(visitor)).closeHistoryList();
});

Then('the history list is closed', async ({ visitor }) => {
  await (await cl(visitor)).expectHistoryListClosed();
});

Then('the history list opens as a dropdown', async ({ visitor }) => {
  await (await cl(visitor)).expectDropdownOpen();
});

Then('the history list opens as a side sheet from the trailing edge over a dimmed page', async ({ visitor }) => {
  await (await cl(visitor)).expectDrawerOpen('trailing');
});

Then('the side sheet opens from the left edge', async ({ visitor }) => {
  await (await cl(visitor)).expectDrawerOpen('left');
});

When('I click the × button', async ({ visitor }) => {
  await (await cl(visitor)).clickDrawerClose();
});

When('I press Escape', async ({ visitor }) => {
  await (await cl(visitor)).pressEscape();
});

When('I tap outside the sheet', async ({ visitor }) => {
  await (await cl(visitor)).tapOutsideDrawer();
});

When('I press Tab past the last control in the sheet', async ({ visitor }) => {
  await (await cl(visitor)).tabPastLastDrawerControl();
});

Then('focus moves to the first control in the sheet', async ({ visitor }) => {
  await (await cl(visitor)).expectFocusOnFirstDrawerControl();
});

Then(
  'the rows fill the sheet above the interface text {string} without overlapping it',
  async ({ visitor }, key: string) => {
    const page = await cl(visitor);
    await page.expectTextVisible(key);
    await page.expectRowsFitAboveAllHistory();
    visitor.notes.rowsBeforeRotation = (await page.rowBooks()).length;
  }
);

Then(
  'the rows are measured again and still fit above the interface text {string}',
  async ({ visitor }, key: string) => {
    const page = await cl(visitor);
    await page.expectTextVisible(key);
    await page.expectRowsFitAboveAllHistory();
    // A shorter sheet holds fewer rows: the count changed, so the rows were measured again.
    expect((await page.rowBooks()).length).toBeLessThan(visitor.notes.rowsBeforeRotation as number);
  }
);

// ---- Sign-up and sign-in ---------------------------------------------------------------------

Then('I see the Google, Apple and email sign-in buttons', async ({ visitor }) => {
  await (await cl(visitor)).expectSignInButtons();
});

const clickSignIn =
  (provider: SignInProvider) =>
  async ({ visitor }: { visitor: Visitor }) => {
    visitor.notes.provider = provider;
    await (await cl(visitor)).clickSignInButton(provider);
  };

When('I click the Google sign-in button', clickSignIn('google'));

When('I click the Apple sign-in button', clickSignIn('apple'));

When('I click the email sign-in button', clickSignIn('email'));

Then("I am on Google's log-in, which logs in or creates an account", async ({ visitor }) => {
  await (await cl(visitor)).expectProviderLogin('google');
});

Then("I am on Apple's log-in, which logs in or creates an account", async ({ visitor }) => {
  await (await cl(visitor)).expectProviderLogin('apple');
});

Then('I am on the registration page', async ({ visitor }) => {
  await (await cl(visitor)).expectOnSignUpPage();
});

Then('I am on the sign-up page', async ({ visitor }) => {
  await (await cl(visitor)).expectOnSignUpPage();
});

Then('signing up brings me back to {string}', async ({ visitor }, path: string) => {
  // As far as the story can go without creating an account: sign-up was told where to come back to.
  await (await cl(visitor)).expectNextIs(path);
});

Then('finishing brings me back to {string}', async ({ visitor }, path: string) => {
  const page = await cl(visitor);
  const provider = visitor.notes.provider as SignInProvider;
  if (provider === 'email') {
    await page.expectNextIs(path);
  } else {
    await page.expectProviderWillReturnTo(provider, path);
  }
});

When('I sign up', async ({ visitor }) => {
  const page = await cl(visitor);
  await page.expectOnSignUpPage();
  throw new Error(`"I sign up" ${NEEDS_SIGN_UP}`);
});

Then('I am back on {string}', async ({ visitor }, path: string) => {
  await (await cl(visitor)).expectPath(path);
});

Then('I am asked to log in', async ({ visitor }) => {
  await (await cl(visitor)).expectAskedToLogIn();
});

When('I log in', async ({ visitor }) => {
  await logIn(visitor);
});

When('I log in to an account with reading history off', async ({ visitor }) => {
  await logIn(visitor, { historyOff: true });
});

Then('no dialog asks which texts to move', async ({ visitor }) => {
  await (await cl(visitor)).expectNoDialogAsked();
});

Then('the browser no longer keeps logged-out places', async ({ visitor }) => {
  await (await cl(visitor)).expectNoAnonHistory();
});

Then("my account's history has {string} at {string}", async ({ visitor }, book: string, place: string) => {
  const page = await cl(visitor);
  const items = await page.expectRecentBooks((books) => books.includes(book), `the account has ${book}`);
  expect(items.find((item) => item.book === book)!.ref).toBe(`${book} ${place}`);
});

Then("my account's history has the {int} most recent texts", async ({ visitor }, count: number) => {
  const expected = keptReads(visitor)
    .slice(0, count)
    .map((r) => r.book);
  expect(expected).toHaveLength(count);
  await (
    await cl(visitor)
  ).expectRecentBooks(
    (books) => expected.every((book) => books.includes(book)),
    `the account has ${expected.join(', ')}`
  );
});

Then(
  'it does not have the oldest of the {int} or the one from {int} days ago',
  async ({ visitor }, count: number, days: number) => {
    const oldest = keptReads(visitor)[count - 1];
    const expired = reads(visitor).filter((r) => now() - r.at >= days * DAY);
    expect(expired.length, `reads from ${days} days ago`).toBeGreaterThan(0);
    const { items } = await (await cl(visitor)).recentBooks();
    const books = items.map((item) => item.book);
    for (const book of [oldest.book, ...expired.map((r) => r.book)]) expect(books).not.toContain(book);
  }
);

Then("my account's history does not have {string}", async ({ visitor }, book: string) => {
  const page = await cl(visitor);
  await page.expectNoAnonHistory();
  // With history off the account answers with no history at all, so turn it on to look.
  if (visitor.notes.historyOff) {
    await page.setReadingHistory(true);
    visitor.notes.historyOff = false;
  }
  const { items } = await page.recentBooks();
  expect(items.map((item) => item.book)).not.toContain(book);
});

// ---- History page ----------------------------------------------------------------------------

Then('the interface text {string} tab is selected', async ({ visitor }, key: string) => {
  await (await cl(visitor)).expectHistoryTabSelected(key);
});

Then(
  'I see the entries {string}, {string}, {string} in that order',
  async ({ visitor }, a: string, b: string, c: string) => {
    await (await cl(visitor)).expectActivityEntries([a, b, c]);
  }
);

Then('I do not see an entry for {string}', async ({ visitor }, ref: string) => {
  await (await cl(visitor)).expectNoActivityEntry(ref);
});

Then('I see {int} entries', async ({ visitor }, count: number) => {
  await (await cl(visitor)).expectActivityEntryCount(count);
});

Then('I see an empty-state line instead of rows', async ({ visitor }) => {
  await (await cl(visitor)).expectEmptyStateLine();
});

Then('the interface text {string} tab has a star icon', async ({ visitor }, key: string) => {
  await (await cl(visitor)).expectNavTabIcon(key, 'star');
});

Then('the interface text {string} tab has a history icon', async ({ visitor }, key: string) => {
  await (await cl(visitor)).expectNavTabIcon(key, 'history');
});

Then('the interface text {string} tab has a pen icon', async ({ visitor }, key: string) => {
  await (await cl(visitor)).expectNavTabIcon(key, 'pen');
});

Then('I see one history list that loads more as I scroll', async ({ visitor }) => {
  await (await cl(visitor)).expectOneListThatLoadsOnScroll();
});

// ---- First-read note -------------------------------------------------------------------------

Given('I see the first-read note', async ({ visitor }) => {
  await seeFirstReadNote(visitor);
});

When('I stay {int} seconds', async ({ visitor }, seconds: number) => {
  await (await cl(visitor)).passSeconds(seconds);
});

When('{int} seconds pass', async ({ visitor }, seconds: number) => {
  await (await cl(visitor)).passSeconds(seconds);
});

When('I hover over the note for {int} seconds', async ({ visitor }, seconds: number) => {
  const page = await cl(visitor);
  await page.hoverPrompt('note');
  await page.passSeconds(seconds);
});

When("I click the note's close button", async ({ visitor }) => {
  await (await cl(visitor)).closePrompt();
});

Then('the note points to the history icon', async ({ visitor }) => {
  await (await cl(visitor)).expectPromptPointsToIcon('note');
});

// ---- Welcome back card -----------------------------------------------------------------------

Given('I see the welcome back card', async ({ visitor }) => {
  await seeWelcomeCard(visitor);
});

Then('the card has a close button', async ({ visitor }) => {
  await (await cl(visitor)).expectPromptHasCloseButton();
});

Then('the card points to the history icon', async ({ visitor }) => {
  await (await cl(visitor)).expectPromptPointsToIcon('card');
});

Then('the welcome back card points to the history icon in the site header', async ({ visitor }) => {
  await (await cl(visitor)).expectPromptPointsToIcon('card', 'header');
});

Then('I see the history icon inside the card', async ({ visitor }) => {
  await (await cl(visitor)).expectHistoryIconInsideCard();
});

Then('the welcome back card names {string}', async ({ visitor }, ref: string) => {
  await (await cl(visitor)).expectWelcomeCardNames(ref);
});

Then('the welcome back card is in front of the translation banner', async ({ visitor }) => {
  await (await cl(visitor)).expectCardInFrontOfTranslationBanner();
});

When("I click the card's close button", async ({ visitor }) => {
  await (await cl(visitor)).closePrompt();
});

When("I stay long enough for this visit's place to be saved", async ({ visitor }) => {
  // The reader saves a place once its reader has stayed on it; 40 seconds covers the wait.
  await (await cl(visitor)).passSeconds(40);
});

Given('I closed the welcome back card on another device', async ({ visitor }) => {
  // What the other device leaves behind: the stop, kept on the account.
  await setPrompts(visitor, { welcomeDone: true });
});

Given(
  'the welcome back card has appeared {int} times and I did nothing with it',
  async ({ visitor }, times: number) => {
    await setPrompts(visitor, { welcomeShown: times });
  }
);

Given(
  'I opened {string} earlier today, saw the welcome back card and did nothing with it',
  async ({ visitor }, path: string) => {
    await openReader(visitor, path);
    await (await cl(visitor)).expectPromptVisible('card');
  }
);

Given('a sign-up modal shows on the next page load', async ({ visitor }) => {
  await visitor.page();
  await (await cl(visitor)).showModalOnNextLoad();
});

Given('a campaign banner shows on the next page load', async ({ visitor }) => {
  await visitor.page();
  await (await cl(visitor)).showStrapiMessageOnNextLoad('banner');
});

Given('a interrupting message shows on the next page load', async ({ visitor }) => {
  await visitor.page();
  await (await cl(visitor)).showStrapiMessageOnNextLoad('modal');
});

When('I close the sign-up modal', async ({ visitor }) => {
  await (await cl(visitor)).closeModal();
});

When('I close the campaign banner', async ({ visitor }) => {
  await (await cl(visitor)).closeStrapiMessage('banner');
});

When('I close the interrupting message', async ({ visitor }) => {
  await (await cl(visitor)).closeStrapiMessage('modal');
});

// ---- Sign-up step ----------------------------------------------------------------------------

Then('the card hides while the reader moves to {string}', async ({ visitor }, ref: string) => {
  await (await cl(visitor)).expectCardHiddenWhileReaderMovesTo(ref);
});

Given('I see the sign-up step', async ({ visitor }) => {
  await seeSignUpStep(visitor);
});

Given('I see the sign-up step on {string}', async ({ visitor }, path: string) => {
  await seeSignUpStep(visitor, path);
});

Given('I saw the sign-up step on {string}', async ({ visitor }, path: string) => {
  await seeSignUpStep(visitor, path);
});

When('I move keyboard focus into the sign-up step and wait {int} seconds', async ({ visitor }, seconds: number) => {
  const page = await cl(visitor);
  await page.focusInsidePrompt('step');
  await page.passSeconds(seconds);
});

// ---- Saving ----------------------------------------------------------------------------------

Then("the reader's save button is an outline star", async ({ visitor }) => {
  const page = await cl(visitor);
  visitor.notes.startedAt ??= now();
  // The shared account may still have this passage saved by an earlier run.
  await page.ensureReaderPassageUnsaved();
  await page.expectReaderSaveButton('outline');
});

When("I click the reader's save button", async ({ visitor }) => {
  visitor.notes.savedSomething = loggedIn(visitor);
  await (await cl(visitor)).clickReaderSaveButton();
});

Then('it becomes a filled star', async ({ visitor }) => {
  await (await cl(visitor)).expectReaderSaveButton('filled');
});

Then('the reader header still has its star save button', async ({ visitor }) => {
  const page = await cl(visitor);
  await page.ensureReaderPassageUnsaved();
  await page.expectReaderSaveButton('outline');
});

Then("the site header's Saved icon is a star", async ({ visitor }) => {
  await (await cl(visitor)).expectHeaderSavedIconIsStar();
});

When('I open the mobile menu', async ({ visitor }) => {
  await (await visitor.pm()).onMobileHamburger().openMenu();
});

Then('the interface text {string} item has a star icon', async ({ visitor }, key: string) => {
  await (await cl(visitor)).expectMenuItemHasStar(key);
});

Then('the reader bar has the menu, the title, the history icon and display settings', async ({ visitor }) => {
  await (await cl(visitor)).expectPhoneReaderBarItems();
});

Then('the reader bar has no save button', async ({ visitor }) => {
  await (await cl(visitor)).expectNoReaderBarSaveButton();
});

Given('I open the resources panel for {string}', async ({ visitor }, ref: string) => {
  const page = await cl(visitor);
  visitor.notes.startedAt ??= now();
  // Start from "not saved": the shared account may still have it from an earlier run.
  if (loggedIn(visitor) && (await page.unsave(ref))) await page.reload();
  await (await visitor.pm()).onResourcePanel().clickSegment(ref);
});

Given('I have saved {string} from the resources panel', async ({ visitor }, ref: string) => {
  visitor.notes.startedAt ??= now();
  visitor.notes.savedSomething = true;
  await openReader(visitor, pathOf(ref).replace(/\.\d+$/, ''));
  await (await visitor.pm()).onResourcePanel().clickSegment(ref);
  const page = await cl(visitor);
  if (!(await page.isSaveToFavoritesPressed())) await page.clickSaveToFavorites();
  await page.expectSaved(ref, true);
});

Then('{string} in the versions open is in my Saved', async ({ visitor }, ref: string) => {
  await (await cl(visitor)).expectSavedInOpenVersions(ref);
});

Then('{string} is no longer in my Saved', async ({ visitor }, ref: string) => {
  await (await cl(visitor)).expectSaved(ref, false);
});

Then('I see the interface text {string} with a filled star and a check', async ({ visitor }, key: string) => {
  await (await cl(visitor)).expectSaveToFavoritesState(key, true);
});

Then('there is no tooltip', async ({ visitor }) => {
  await (await cl(visitor)).expectSaveToFavoritesHasNoTooltip();
});

Then('the Save sign-up modal opens', async ({ visitor }) => {
  await (await cl(visitor)).expectSaveSignUpModal();
});

When("I save from the desktop reader's star", async ({ visitor }) => {
  await openReader(visitor, '/Genesis.1');
  await (await cl(visitor)).clickReaderSaveButton();
});

When('I save from a topic page', async ({ visitor }) => {
  await openReader(visitor, '/topics/shabbat');
  await (await cl(visitor)).clickFirstSaveButton();
});

When('I save from a sheet in Voices', async ({ visitor }) => {
  await visitor.page();
  const page = await cl(visitor);
  await visitor.goto(visitor.urlFor('Voices', `/sheets/${await page.anySheetId()}`));
  await page.clickFirstSaveButton();
});

Then(
  'the Save sign-up modal opens with the Currently Learning pitch and the white star and history icons',
  async ({ visitor }) => {
    await (await cl(visitor)).expectSaveSignUpModal({ withCurrentlyLearningPitch: true });
  }
);

// ---- Language toggle -------------------------------------------------------------------------

Then('the site header has no language toggle', async ({ visitor }) => {
  await (await cl(visitor)).expectNoLanguageToggleInSiteHeader();
});

Then('the language toggle is beside the page title', async ({ visitor }) => {
  await (await cl(visitor)).expectLanguageToggleBesideTitle();
});

Then('there is no language toggle', async ({ visitor }) => {
  await (await cl(visitor)).expectNoLanguageToggle();
});

// Stubs added by CI (build/ci/bdd-stubs) for e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature.
Given('today is December {int}, {int}', async ({ visitor }, arg: number, arg1: number) => {
  // Step: And today is December 21, 2026
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:42:5
  throw new Error('Step not implemented yet: And today is December 21, 2026');
});

Given('I read {string} on November {int}, {int}', async ({ visitor }, arg: string, arg1: number, arg2: number) => {
  // Step: And I read "Genesis 6:3" on November 29, 2026
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:43:5
  throw new Error('Step not implemented yet: And I read "Genesis 6:3" on November 29, 2026');
});

Given('I read {string} on January {int}, {int}', async ({ visitor }, arg: string, arg1: number, arg2: number) => {
  // Step: And I read "Exodus 3:1" on January 5, 2026
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:44:5
  throw new Error('Step not implemented yet: And I read "Exodus 3:1" on January 5, 2026');
});

Given('I read {string} on December {int}, {int}', async ({ visitor }, arg: string, arg1: number, arg2: number) => {
  // Step: And I read "Leviticus 1:1" on December 30, 2025
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:45:5
  throw new Error('Step not implemented yet: And I read "Leviticus 1:1" on December 30, 2025');
});

Given('today is January {int}, {int}', async ({ visitor }, arg: number, arg1: number) => {
  // Step: And today is January 5, 2027
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:55:5
  throw new Error('Step not implemented yet: And today is January 5, 2027');
});

Then('the row for {string} does not show {string}', async ({ visitor }, arg: string, arg1: string) => {
  // Step: And the row for "Genesis" does not show "2026"
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:59:5
  throw new Error('Step not implemented yet: And the row for "Genesis" does not show "2026"');
});

When('I click the chapter {string} link', async ({ visitor }, arg: string) => {
  // Step: And I click the chapter "6" link
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:129:5
  throw new Error('Step not implemented yet: And I click the chapter "6" link');
});

When('I stay on it without scrolling for {int} seconds', async ({ visitor }, arg: number) => {
  // Step: And I stay on it without scrolling for 10 seconds
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:130:5
  throw new Error('Step not implemented yet: And I stay on it without scrolling for 10 seconds');
});

Given('I opened the history list earlier on this page', async ({ visitor }) => {
  // Step: And I opened the history list earlier on this page
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:455:5
  throw new Error('Step not implemented yet: And I opened the history list earlier on this page');
});

Given('my history is slow to load', async ({ visitor }) => {
  // Step: And my history is slow to load
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:456:5
  throw new Error('Step not implemented yet: And my history is slow to load');
});

Then('I see the row for {string} at once', async ({ visitor }, arg: string) => {
  // Step: Then I see the row for "Genesis" at once
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:458:5
  throw new Error('Step not implemented yet: Then I see the row for "Genesis" at once');
});

Then('I never see the interface text {string}', async ({ visitor }, arg: string) => {
  // Step: And I never see the interface text "currently_learning.loading"
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:459:5
  throw new Error('Step not implemented yet: And I never see the interface text "currently_learning.loading"');
});

Given('since then I read {string} in another tab', async ({ visitor }, arg: string) => {
  // Step: And since then I read "Exodus 3:1" in another tab
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:467:5
  throw new Error('Step not implemented yet: And since then I read "Exodus 3:1" in another tab');
});

Then('then the first row is {string}', async ({ visitor }, arg: string) => {
  // Step: And then the first row is "Exodus"
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:470:5
  throw new Error('Step not implemented yet: And then the first row is "Exodus"');
});

Then('when my history arrives I see the row for {string}', async ({ visitor }, arg: string) => {
  // Step: And when my history arrives I see the row for "Genesis"
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:485:5
  throw new Error('Step not implemented yet: And when my history arrives I see the row for "Genesis"');
});

Given('my history fails to load', async ({ visitor }) => {
  // Step: And my history fails to load
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:492:5
  throw new Error('Step not implemented yet: And my history fails to load');
});

When('my history loads again', async ({ visitor }) => {
  // Step: When my history loads again
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:497:5
  throw new Error('Step not implemented yet: When my history loads again');
});

Then('I see the row for {string}', async ({ visitor }, arg: string) => {
  // Step: Then I see the row for "Genesis"
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:499:5
  throw new Error('Step not implemented yet: Then I see the row for "Genesis"');
});

Given('my history now fails to load', async ({ visitor }) => {
  // Step: And my history now fails to load
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:523:5
  throw new Error('Step not implemented yet: And my history now fails to load');
});

When('I click the Texts link in the site header', async ({ visitor }) => {
  // Step: And I click the Texts link in the site header
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:535:5
  throw new Error('Step not implemented yet: And I click the Texts link in the site header');
});

Given('I have read no texts', async ({ visitor }) => {
  // Step: And I have read no texts
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:600:5
  throw new Error('Step not implemented yet: And I have read no texts');
});

Given('I have read a source sheet', async ({ visitor }) => {
  // Step: And I have read a source sheet
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:601:5
  throw new Error('Step not implemented yet: And I have read a source sheet');
});

Then(
  'I do not see the interface text {string} for the first {int} seconds',
  async ({ visitor }, arg: string, arg1: number) => {
    // Step: Then I do not see the interface text "currently_learning.welcome.title" for the first 2 seconds
    // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:727:5
    throw new Error(
      'Step not implemented yet: Then I do not see the interface text "currently_learning.welcome.title" for the first 2 seconds'
    );
  }
);

Then('within {int} seconds I see the interface text {string}', async ({ visitor }, arg: number, arg1: string) => {
  // Step: And within 5 seconds I see the interface text "currently_learning.welcome.title"
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:728:5
  throw new Error(
    'Step not implemented yet: And within 5 seconds I see the interface text "currently_learning.welcome.title"'
  );
});

Then(
  "the modal's line for readers who already have an account has at least {float}:{int} contrast",
  async ({ visitor }, arg: number, arg1: number) => {
    // Step: And the modal's line for readers who already have an account has at least 4.5:1 contrast
    // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:1141:5
    throw new Error(
      "Step not implemented yet: And the modal's line for readers who already have an account has at least 4.5:1 contrast"
    );
  }
);

Then("that line's sign-in link is underlined", async ({ visitor }) => {
  // Step: And that line's sign-in link is underlined
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:1142:5
  throw new Error("Step not implemented yet: And that line's sign-in link is underlined");
});

When('I move keyboard focus to the history icon', async ({ visitor }) => {
  // Step: And I move keyboard focus to the history icon
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:1219:5
  throw new Error('Step not implemented yet: And I move keyboard focus to the history icon');
});

When('I move keyboard focus to the Currently Learning card for {string}', async ({ visitor }, arg: string) => {
  // Step: And I move keyboard focus to the Currently Learning card for "Genesis"
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:1219:5
  throw new Error('Step not implemented yet: And I move keyboard focus to the Currently Learning card for "Genesis"');
});

When('I move keyboard focus to the interface text {string}', async ({ visitor }, arg: string) => {
  // Step: And I move keyboard focus to the interface text "currently_learning.all_history_link"
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:1219:5
  throw new Error(
    'Step not implemented yet: And I move keyboard focus to the interface text "currently_learning.all_history_link"'
  );
});

Then("it shows the browser's blue focus ring", async ({ visitor }) => {
  // Step: Then it shows the browser's blue focus ring
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:1220:5
  throw new Error("Step not implemented yet: Then it shows the browser's blue focus ring");
});

Then('a screen reader hears the interface text {string}', async ({ visitor }, arg: string) => {
  // Step: Then a screen reader hears the interface text "currently_learning.welcome.title"
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:1235:5
  throw new Error(
    'Step not implemented yet: Then a screen reader hears the interface text "currently_learning.welcome.title"'
  );
});

Then('keyboard focus has not moved into the card', async ({ visitor }) => {
  // Step: And keyboard focus has not moved into the card
  // From: e2e-tests/feature-specs/features/library/implement-spec-and-design-for-currently.feature:1236:5
  throw new Error('Step not implemented yet: And keyboard focus has not moved into the card');
});
