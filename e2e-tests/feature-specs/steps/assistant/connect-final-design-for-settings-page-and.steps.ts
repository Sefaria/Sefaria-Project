// Steps for the Library Assistant settings stories (features/assistant/*.feature).
//
// Nothing here depends on a real model or on real user data: the assistant's server and the
// account's on/off save are answered by a small stateful fake (support/assistantSettingsFake.ts),
// and "Given" steps set what it holds. Interface text in the specs is a Weblate key; the
// steps look it up in the interface language (support/interfaceText.ts).
import { expect } from '@playwright/test';
import { After, BeforeStep, Given, When, Then, Visitor } from '../fixtures';
import { t } from '../../../globals';
import { AssistantSettingsFake, MAX_INSTRUCTIONS } from '../../../support/assistantSettingsFake';
import {
  interfacePattern,
  interfacePatternsUnder,
  interfaceText,
  placeholderValue,
} from '../../../support/interfaceText';
import { LibraryAssistantSettingsPage } from '../../../pages/libraryAssistantSettingsPage';

const KEYS = {
  assistantSwitch: 'assistant_settings.assistant.label',
  editField: 'assistant_settings.profile.edit.label',
  editButton: 'assistant_settings.profile.edit.button',
  instructionsUpdate: 'assistant_settings.instructions.edit.button',
  learnMoreUrl: 'assistant_settings.personalized.learn_more.url',
  lastUpdated: 'assistant_settings.last_updated',
};
const HELP_CENTER = /^https:\/\/help\.sefaria\.org\//;

/** What the story has set up: the fake servers, and the tabs the page opened. */
type Setup = { fake: AssistantSettingsFake; openedTabs: import('@playwright/test').Page[] };

/** Installs the fake servers (and a stand-in for the Help Center) once, before the first page opens. */
async function setup(visitor: Visitor): Promise<Setup> {
  if (!visitor.notes.assistant) {
    const fake = new AssistantSettingsFake();
    await fake.install(visitor.context);
    await visitor.context.route(HELP_CENTER, (route) =>
      route.fulfill({ contentType: 'text/html', body: '<title>Help Center</title>' })
    );
    const openedTabs: Setup['openedTabs'] = [];
    visitor.context.on('page', (page) => openedTabs.push(page));
    await LibraryAssistantSettingsPage.adjustSettingsPage(visitor.context, {
      developerTab: true,
      language: () => visitor.lang,
    });
    visitor.notes.assistant = { fake, openedTabs } as Setup;
  }
  return visitor.notes.assistant as Setup;
}

const fakeOf = async (visitor: Visitor) => (await setup(visitor)).fake;

// The fake holds the answers that show an in-flight state ("Saving changes…", "Updating…").
// A step that checks that state ("I see" one of these keys) keeps them held, so it sees the state
// for certain; any other step lets them go first, so it sees what the answer brought. A click can
// finish before its call reaches the fake, so the hook first waits until every call the page has
// sent has arrived (the profile save is checked on arrival by the step that turns the switch off).
const IN_FLIGHT = ['assistant_settings.save_status.saving', 'assistant_settings.profile.edit.busy.button'];
BeforeStep(async ({ $step, visitor }) => {
  const setupDone = visitor.notes.assistant as Setup | undefined;
  const page = visitor.openPage;
  if (!setupDone || !page || IN_FLIGHT.some((key) => $step.title === `I see "${key}"`)) return;
  const { fake } = setupDone;
  const sent = (await AssistantSettingsFake.sentActions(page)).length;
  await expect
    .poll(() => fake.arrived, { timeout: t(10000), message: 'every call the page sent reached the fake' })
    .toBeGreaterThanOrEqual(sent);
  fake.releaseHeld();
});
// "I press Escape" is a shared step. Here it closes a dialog, which listens for Escape once its Cancel button has
// focus: a key sent sooner would be lost.
BeforeStep({ tags: '@sc-49404' }, async ({ $step, visitor }) => {
  if ($step.title !== 'I press Escape') return;
  await (await settingsPage(visitor)).expectFocus(text(visitor, 'developer.common.cancel.button'));
});
After(async ({ visitor }) => {
  (visitor.notes.assistant as Setup | undefined)?.fake.releaseHeld();
});

/** The writes (every action but get) the page has sent to the assistant's server. */
const writesSent = async (visitor: Visitor) =>
  (await AssistantSettingsFake.sentActions(await visitor.page())).filter((action) => action !== 'get').length;
const text = (visitor: Visitor, key: string, params = {}) => interfaceText(key, visitor.lang, params);
const ON_THE_TAB = '/settings/library-assistant';

/** The settings page object. On the Library Assistant tab it first waits for the tab to be drawn,
 *  with the assistant on (the stories' starting point). */
async function settingsPage(visitor: Visitor) {
  const settings = (await visitor.pm()).onLibraryAssistantSettings();
  if ((await visitor.page()).url().includes(ON_THE_TAB)) {
    await settings.expectLoaded(text(visitor, KEYS.assistantSwitch));
  }
  return settings;
}

async function openSettingsTab(visitor: Visitor, path: string) {
  await setup(visitor);
  await visitor.goto(visitor.urlFor('Library', path));
  const settings = await settingsPage(visitor);
  await settings.expectAssistantOn(text(visitor, KEYS.assistantSwitch));
}

// ---- Background and the account ------------------------------------------------------------

Given('the Library Assistant is on', async ({ visitor }) => {
  // The account has it on (checked when the settings page opens). The fakes are in place before
  // any page opens, so nothing is saved to the account. A story that acts before it has gone
  // anywhere acts on the Library Assistant settings.
  await setup(visitor);
  visitor.startPath = ON_THE_TAB;
});

Given('saving settings fails', async ({ visitor }) => {
  (await fakeOf(visitor)).accountSaveFails = true;
});

// ---- What the assistant's server holds -------------------------------------------------------------

Given('my profile is empty', async ({ visitor }) => {
  (await fakeOf(visitor)).setProfile('');
});

Given('my profile has a heading {string} with {string}', async ({ visitor }, heading: string, body: string) => {
  (await fakeOf(visitor)).setProfile(`# ${heading}\n${body}`);
});

Given('my profile was last changed by the assistant', async ({ visitor }) => {
  const fake = await fakeOf(visitor);
  fake.setProfile(fake.profile.text, 'la');
});

Given('my profile was last changed by the assistant, at my request', async ({ visitor }) => {
  const fake = await fakeOf(visitor);
  fake.setProfile(fake.profile.text, 'you_la');
});

Given('my profile was last changed by me', async ({ visitor }) => {
  const fake = await fakeOf(visitor);
  fake.setProfile(fake.profile.text, 'you');
});

Given('the assistant will refuse the next change', async ({ visitor }) => {
  (await fakeOf(visitor)).refuseNextEdit = true;
});

Given("the Library Assistant can't be reached", async ({ visitor }) => {
  (await fakeOf(visitor)).assistantServer = 'unreachable';
});

Given('I have made too many changes', async ({ visitor }) => {
  (await fakeOf(visitor)).tooManyChanges = true;
});

// ---- Opening ----------------------------------------------------------------------------------------

When('I open Settings', async ({ visitor }) => {
  await setup(visitor);
  await visitor.goto(visitor.urlFor('Library', '/settings/account'));
});

When('I open the Library Assistant settings', async ({ visitor }) => {
  await openSettingsTab(visitor, ON_THE_TAB);
});

// ---- Tabs --------------------------------------------------------------------------------------------

Then('I see a tab {string}', async ({ visitor }, label: string) => {
  await (await settingsPage(visitor)).expectTab(text(visitor, label));
});

Then(
  'I see the tabs {string}, {string} and {string} on one row',
  async ({ visitor }, first: string, second: string, third: string) => {
    await (await settingsPage(visitor)).expectTabsOnOneRow([first, second, third].map((k) => text(visitor, k)));
  }
);

Then('the {string} tab shows the Library Assistant star', async ({ visitor }, label: string) => {
  await (await settingsPage(visitor)).expectStar(text(visitor, label));
});

// ---- Sections, switches and the page's state ---------------------------------------------------------------

Then('the {string} section is in view', async ({ visitor }, title: string) => {
  await (await settingsPage(visitor)).expectSectionInView(text(visitor, title));
});

When('I turn off {string}', async ({ visitor }, name: string) => {
  const settings = await settingsPage(visitor);
  await settings.turnOff(text(visitor, name));
  if (name === KEYS.assistantSwitch) {
    // The assistant's switch is a Sefaria profile setting: the page sent it off.
    const fake = await fakeOf(visitor);
    await expect
      .poll(() => fake.accountSaves, { timeout: t(10000) })
      .toContainEqual({ settings: { library_assistant: false } });
  }
});

Then("the {string} section is grayed out and can't be used", async ({ visitor }, title: string) => {
  await (await settingsPage(visitor)).expectGroupUnusable(text(visitor, title));
});

Then('the profile is grayed out', async ({ visitor }) => {
  await (await settingsPage(visitor)).expectProfileGrayedOut();
});

Then("I can't use {string}", async ({ visitor }, name: string) => {
  const settings = await settingsPage(visitor);
  const writesBefore = await writesSent(visitor);
  await settings.expectButtonUnusable(text(visitor, name));
  // Out of use means a click does nothing: nothing is sent to the assistant's server. The page
  // would send it from the click handler itself, so once the click has run, it would be recorded.
  await settings.clickDisabledButton(text(visitor, name));
  expect(await writesSent(visitor), 'a click on the unusable button sent nothing').toBe(writesBefore);
});

Then("I can't type in {string}", async ({ visitor }, name: string) => {
  await (await settingsPage(visitor)).expectCannotType(text(visitor, name));
});

// ---- Learn more -----------------------------------------------------------------------------------------

Then('the Help Center opens in a new tab', async ({ visitor }) => {
  const { openedTabs } = await setup(visitor);
  const settingsTab = await visitor.page();
  const expected = text(visitor, KEYS.learnMoreUrl);
  await expect
    .poll(() => openedTabs.filter((tab) => tab !== settingsTab).map((tab) => tab.url()), { timeout: t(15000) })
    .toContain(expected);
  expect(HELP_CENTER.test(expected), 'the key points at the Help Center').toBe(true);
  expect(settingsTab.url(), 'the settings page is still open').toContain('/settings/');
});

// ---- The Profile ------------------------------------------------------------------------------------------

Then('I do not see any {string} text', async ({ visitor }, family: string) => {
  await (await settingsPage(visitor)).expectNoTextInProfile(interfacePatternsUnder(family, visitor.lang));
});

Then('I see the profile heading {string}', async ({ visitor }, heading: string) => {
  await (await settingsPage(visitor)).expectProfileHeading(heading);
});

Then('I still see my profile', async ({ visitor }) => {
  const fake = await fakeOf(visitor);
  const heading = fake.profile.text.match(/^#\s+(.+)$/m)![1];
  await (await settingsPage(visitor)).expectProfileShown(heading);
  expect(fake.callsTo('clear_profile'), 'nothing was cleared').toHaveLength(0);
});

// ---- Clear profile dialog ---------------------------------------------------------------------------------------

Then('I see a dialog {string}', async ({ visitor }, title: string) => {
  await (await settingsPage(visitor)).expectDialog(text(visitor, title));
});

Then('{string} has focus', async ({ visitor }, name: string) => {
  await (await settingsPage(visitor)).expectFocus(text(visitor, name));
});

Given('the {string} dialog is open', async ({ visitor }, title: string) => {
  await settingsPage(visitor);
  await visitor
    .page()
    .then((page) =>
      page.getByRole('button', { name: text(visitor, 'assistant_settings.profile.clear.button'), exact: true }).click()
    );
  const settings = await settingsPage(visitor);
  await settings.expectDialog(text(visitor, title));
  // The dialog takes focus and starts listening for Escape in the same moment: wait for it.
  await settings.expectFocus(text(visitor, 'developer.common.cancel.button'));
});

Then('the dialog is closed', async ({ visitor }) => {
  await (await settingsPage(visitor)).expectDialogClosed();
});

// Clearing text that was never saved has nothing to ask about: no dialog opens.
Then('I see no dialog', async ({ visitor }) => {
  await (await settingsPage(visitor)).expectDialogClosed();
});

Then('{string} is empty', async ({ visitor }, field: string) => {
  await (await settingsPage(visitor)).expectFieldValue(text(visitor, field), '');
});

When('I click the {string} button in the dialog', async ({ visitor }, name: string) => {
  await (await settingsPage(visitor)).clickInDialog(text(visitor, name));
});

// ---- Changing the profile on request --------------------------------------------------------------------------------

When('I type {string} in {string}', async ({ visitor }, typed: string, field: string) => {
  await (await settingsPage(visitor)).type(typed, text(visitor, field));
});

When('the change request is empty', async ({ visitor }) => {
  await (await settingsPage(visitor)).clear(text(visitor, KEYS.editField));
});

// ---- Instructions ------------------------------------------------------------------------------------------------------

When('I leave the field', async ({ visitor }) => {
  await (await settingsPage(visitor)).leaveField();
});

When('I update the instructions', async ({ visitor }) => {
  await (await settingsPage(visitor)).updateInstructions();
});

Then('after reloading the page I see {string} in {string}', async ({ visitor }, typed: string, field: string) => {
  const settings = await settingsPage(visitor);
  await settings.reload();
  await settingsPage(visitor);
  await settings.expectFieldValue(text(visitor, field), typed);
});

When('I type {int} characters in {string}', async ({ visitor }, count: number, field: string) => {
  await (await settingsPage(visitor)).type('x'.repeat(count), text(visitor, field));
});

Then('I see {string} with max {int}', async ({ visitor }, key: string, max: number) => {
  const page = await visitor.page();
  await expect(page.getByText(interfacePattern(key, visitor.lang, { max })).first()).toBeVisible({
    timeout: t(15000),
  });
});

Then('the instructions are not saved', async ({ visitor }) => {
  const fake = await fakeOf(visitor);
  const settings = await settingsPage(visitor);
  const page = await visitor.page();
  // Instructions are sent only by Update, which is out of use while the text is over the limit or empty,
  // and nothing is sent on leaving the field.
  await settings.expectInstructionsUpdateDisabled(text(visitor, KEYS.instructionsUpdate));
  await settings.leaveField();
  const sent = await AssistantSettingsFake.sentActions(page);
  expect(sent, 'no set_instructions write was sent').not.toContain('set_instructions');
  expect(fake.callsTo('set_instructions'), 'the server got no save').toHaveLength(0);
  expect(fake.instructions.text, 'the stored instructions are unchanged').toBe('');
  expect(fake.instructions.text.length).toBeLessThanOrEqual(MAX_INSTRUCTIONS);
});

Then(
  "the counter's spoken label is {string} with count {int} and max {int}",
  async ({ visitor }, key: string, count: number, max: number) => {
    await (await settingsPage(visitor)).expectCounterSpokenLabel(interfacePattern(key, visitor.lang, { count, max }));
  }
);

// ---- Hebrew ------------------------------------------------------------------------------------------------------------

Then('the last-updated line shows the date in Hebrew', async ({ visitor }) => {
  const key = `${KEYS.lastUpdated}.by_assistant`;
  await (
    await settingsPage(visitor)
  ).expectLastUpdatedTimeInHebrew(interfacePattern(key, visitor.lang), (line) =>
    placeholderValue(key, visitor.lang, 'time', line)
  );
});

Then('a switch that is on has its knob on the left', async ({ visitor }) => {
  await (await settingsPage(visitor)).expectOnSwitchKnobOnLeft();
});
