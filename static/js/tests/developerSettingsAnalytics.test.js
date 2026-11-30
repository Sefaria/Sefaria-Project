/**
 * Developer Settings analytics: the shared flow events (flow_started, step_started, step_completed, action_completed,
 * element_clicked) with flow = developer_settings. Spec: "API Keys Flow -- Generic Flow Events" (Nov 2026).
 */
import {
  ACCOUNT_SETTINGS,
  EMAIL_NEW,
  READY,
  SSO_NEW,
  advance,
  button,
  choose,
  cleanup,
  click,
  fakeServer,
  field,
  key,
  loadSettings,
  project,
  projectSection,
  renderElement,
  renderSettings,
  screen,
  type,
  within,
} from './developerSettingsTestUtils';

jest.mock('../sefaria/sefaria', () => require('./developerSettingsTestUtils').sefariaMock());
jest.mock('../sefaria/sefariaJquery', () => require('./developerSettingsTestUtils').jqueryMock());
jest.mock('../Misc', () => require('./developerSettingsTestUtils').miscMock());
jest.mock('../ProfilePic', () => ({ ProfilePic: () => null }));

let server = null;

/* step_started goes out a tick after a screen renders (see DeveloperE), so every helper here moves the clock on. */
const tick = () => advance(1);
const open = async (developer, tab = 'developer', extra) => {
  server = fakeServer(developer);
  const page = renderSettings(tab, developer, extra);
  await tick();
  return page;
};
const press = async (element) => {
  await click(element);
  await tick();
};

/* Every gtag event sent so far, as { name, ...params }, without the transport setting. */
const events = () => global.gtag.mock.calls.map(([, name, { transport_type, ...params }]) => ({ name, ...params }));
const named = (name) => events().filter((e) => e.name === name);
const steps = () => named('step_started').map((e) => e.step);
const actions = () => named('action_completed').map((e) => e.action + ':' + e.status);

beforeEach(() => {
  jest.useFakeTimers();
  loadSettings();
  global.gtag = jest.fn();
  window.scrollTo = jest.fn();
  Element.prototype.scrollIntoView = jest.fn();
  Object.defineProperty(navigator, 'clipboard', {
    value: { writeText: jest.fn(() => Promise.resolve()) },
    configurable: true,
  });
});

afterEach(() => {
  cleanup();
  jest.useRealTimers();
  delete global.gtag;
});

describe('setup, signed in with Google or Apple', () => {
  const toProjectStep = async () => {
    await open(SSO_NEW);
    await press(button('Get started'));
    await choose('What best describes you?', 'Very technical');
    await press(button('Continue'));
  };
  const fillProject = async () => {
    type(field(/Project name/), 'Daf Tracker');
    await choose('What are you building?', 'A personal project');
    type(field(/Short description/), 'Tracks the daf');
  };

  it('reports the whole funnel under one flow_id, in order', async () => {
    await toProjectStep();
    await fillProject();
    await press(button('Continue'));
    type(field(/API key name/), 'Website key');
    await press(button('Create API key'));

    const projectId = server.state.projects[0].id;
    const keyId = server.state.projects[0].keys[0].id;
    // The key step completes when the key comes back, while the loader is still up.
    expect(screen.getByText('Creating your key…')).toBeTruthy();
    expect(named('step_completed').map((e) => e.step)).toEqual(['welcome', 'about_you', 'project', 'create_key']);
    await advance(4000);
    await tick();

    const all = events();
    const flowId = all[0].flow_id;
    expect(all[0]).toEqual({
      name: 'flow_started',
      flow: 'developer_settings',
      flow_id: flowId,
      source: 'deep_link',
      attributes: '{"setup_status":"not_started","sign_in_method":"email"}',
    });
    expect(all.every((e) => e.flow === 'developer_settings' && e.flow_id === flowId)).toBe(true);
    expect(all.map((e) => e.name + ':' + (e.step || ''))).toEqual([
      'flow_started:',
      'step_started:welcome',
      'element_clicked:welcome',
      'step_completed:welcome',
      'step_started:about_you',
      'action_completed:about_you', // developer_enabled
      'action_completed:about_you', // profile_saved
      'step_completed:about_you',
      'step_started:project',
      'action_completed:project',
      'step_completed:project',
      'step_started:create_key',
      'action_completed:create_key',
      'step_completed:create_key',
      'step_started:developer_home',
    ]);
    // Each step names the one before it; the flow's first step has none. No step numbers are sent.
    expect(named('step_started').map((e) => [e.previous_step, e.step])).toEqual([
      [undefined, 'welcome'],
      ['welcome', 'about_you'],
      ['about_you', 'project'],
      ['project', 'create_key'],
      ['create_key', 'developer_home'],
    ]);
    expect(all.some((e) => 'step_number' in e || 'step_count' in e)).toBe(false);
    expect(named('element_clicked')[0]).toEqual(
      expect.objectContaining({ element_type: 'button', element_value: 'get_started' })
    );
    expect(named('step_completed').every((e) => e.result === 'submitted')).toBe(true);
    expect(named('action_completed')).toEqual([
      expect.objectContaining({ action: 'developer_enabled', status: 'success' }),
      expect.objectContaining({ action: 'profile_saved', status: 'success', item_type: 'profile' }),
      expect.objectContaining({
        action: 'project_created',
        status: 'success',
        item_type: 'project',
        item_id: projectId,
      }),
      expect.objectContaining({ action: 'key_created', status: 'success', item_type: 'key', item_id: keyId }),
    ]);
  });

  it('sends the technical level, as the option the person saw, and the project purpose', async () => {
    await toProjectStep();
    await fillProject();
    await press(button('Continue'));
    const aboutYou = named('step_completed').find((e) => e.step === 'about_you');
    expect(JSON.parse(aboutYou.attributes)).toEqual({ technical_level: 'very_technical', newsletter_opt_in: false });
    const created = named('action_completed').find((e) => e.action === 'project_created');
    expect(JSON.parse(created.attributes)).toEqual({ project_purpose: 'personal' });
  });

  it('never sends what people typed, or the key', async () => {
    await toProjectStep();
    await fillProject();
    await press(button('Continue'));
    type(field(/API key name/), 'Website key');
    await press(button('Create API key'));
    await advance(4000);
    await tick();
    const sent = JSON.stringify(global.gtag.mock.calls);
    for (const text of ['Daf Tracker', 'Tracks the daf', 'Website key', 'tova@example.org', 'sfr_']) {
      expect(sent).not.toContain(text);
    }
  });

  it('reports a key limited to a new website as website_added, key_created, key_restricted', async () => {
    await toProjectStep();
    await fillProject();
    await press(button('Continue'));
    type(field(/API key name/), 'Website key');
    await press(screen.getByRole('switch', { name: 'Limit this key to your website' }));
    type(field(/Your website/), 'daftracker.org');
    await press(button('Create API key'));
    await advance(4000);
    await tick();
    expect(actions().slice(-3)).toEqual(['website_added:success', 'key_created:success', 'key_restricted:success']);
    const created = named('action_completed').find((e) => e.action === 'key_created');
    expect(JSON.parse(created.attributes)).toEqual({ limited_to_website: true });
  });

  it('reports an unlimited key as limited_to_website false', async () => {
    await toProjectStep();
    await fillProject();
    await press(button('Continue'));
    type(field(/API key name/), 'Server key');
    await press(button('Create API key'));
    const created = named('action_completed').find((e) => e.action === 'key_created');
    expect(JSON.parse(created.attributes)).toEqual({ limited_to_website: false });
  });

  it('reports a failed key with a stable error code, no step_completed, and no repeat step_started', async () => {
    await toProjectStep();
    await fillProject();
    await press(button('Continue'));
    server.fail('POST', /^projects\/[^/]+\/keys$/, 400, 'A project can have at most 5 keys.');
    type(field(/API key name/), 'Website key');
    await press(button('Create API key'));
    await advance(4000);
    await tick();
    expect(field(/API key name/)).toBeTruthy(); // back on the form
    expect(named('action_completed').pop()).toEqual(
      expect.objectContaining({
        action: 'key_created',
        status: 'failure',
        error: 'key_limit_reached',
        step: 'create_key',
      })
    );
    expect(named('action_completed').pop().item_id).toBeUndefined();
    expect(named('step_completed').map((e) => e.step)).not.toContain('create_key');
    expect(steps().filter((s) => s === 'create_key')).toHaveLength(1);
  });

  it('reports Skip as step_completed with result skipped', async () => {
    await toProjectStep();
    await press(button('Skip for now'));
    expect(named('step_completed').pop()).toEqual(expect.objectContaining({ step: 'project', result: 'skipped' }));
    expect(steps().pop()).toBe('developer_home');
  });

  it('reports Back as a click, and the earlier step as started again', async () => {
    await toProjectStep();
    await press(button('Back'));
    expect(named('element_clicked').pop()).toEqual(expect.objectContaining({ element_value: 'back', step: 'project' }));
    expect(steps()).toEqual(['welcome', 'about_you', 'project', 'about_you']);
    expect(named('step_started').pop()).toEqual(
      expect.objectContaining({ step: 'about_you', previous_step: 'project' })
    );
    expect(named('step_completed').map((e) => e.step)).toEqual(['welcome', 'about_you']);
  });

  /* The browser's Back from Your project lands on the home, not About you (the profile is saved by then), unlike the
     step's own Back link. previous_step names the step that was left either way. */
  it("names the step left behind when the browser's Back button is used", async () => {
    await toProjectStep();
    window.history.back(); // jsdom delivers the popstate on a timer
    await advance(10);
    await tick();
    expect(named('step_started').pop()).toEqual(
      expect.objectContaining({ step: 'developer_home', previous_step: 'project' })
    );
    expect(named('element_clicked')).toHaveLength(1); // only get_started: the browser's button isn't a page click
  });
});

describe('setup with an email that needs confirming', () => {
  it('counts Confirm your email as step 1, then Check your email, then a resend', async () => {
    await open(EMAIL_NEW);
    await press(button('Get started'));
    expect(named('step_started').pop()).toEqual(
      expect.objectContaining({ step: 'confirm_email', previous_step: 'welcome' })
    );
    await press(button('Send confirmation link'));
    expect(actions()).toEqual(['confirmation_sent:success']);
    expect(named('step_completed').pop()).toEqual(expect.objectContaining({ step: 'confirm_email' }));
    expect(steps().pop()).toBe('confirm_email_sent');
    await advance(60000);
    await press(button('Resend link'));
    expect(actions()).toEqual(['confirmation_sent:success', 'confirmation_resent:success']);
    expect(named('action_completed').pop().step).toBe('confirm_email_sent');
  });

  it('reports the change-email link as a click before the user leaves', async () => {
    await open(EMAIL_NEW);
    await press(button('Get started'));
    await press(screen.getByRole('link', { name: 'Change it in Account Settings' }));
    expect(named('element_clicked').pop()).toEqual(
      expect.objectContaining({ element_type: 'link', element_value: 'change_email', step: 'confirm_email' })
    );
  });

  it('reports the daily limit as daily_limit', async () => {
    await open(EMAIL_NEW);
    server.fail('POST', 'confirmation', 429, "You've asked for 5 links today. Try again tomorrow.");
    await press(button('Get started'));
    await press(button('Send confirmation link'));
    expect(named('action_completed').pop()).toEqual(
      expect.objectContaining({ action: 'confirmation_sent', status: 'failure', error: 'daily_limit' })
    );
    expect(named('step_completed').map((e) => e.step)).toEqual(['welcome']);
  });
});

describe('the home page', () => {
  const WITH_KEY = () => ({
    ...READY,
    projects: [project(1, { websiteUrl: 'https://daftracker.org', keys: [key(1)] }), project(2, { keys: [key(2)] })],
  });

  it('starts a flow on the home page', async () => {
    await open(WITH_KEY());
    await tick();
    expect(events().map((e) => e.name + ':' + (e.step || e.source))).toEqual([
      'flow_started:deep_link',
      'step_started:developer_home',
    ]);
  });

  it('reports show (not hide) and copy as clicks on that key', async () => {
    await open(WITH_KEY());
    const row = within(projectSection('Project 1')).getByRole('row', { name: /Key 1/ });
    await press(within(row).getByRole('button', { name: 'Show key, Key 1' }));
    await press(within(row).getByRole('button', { name: 'Hide key, Key 1' }));
    await press(within(row).getByRole('button', { name: 'Copy key, Key 1' }));
    expect(named('element_clicked')).toEqual([
      expect.objectContaining({ element_value: 'show_key', item_type: 'key', item_id: 'k1', step: 'developer_home' }),
      expect.objectContaining({ element_value: 'copy_key', item_type: 'key', item_id: 'k1', step: 'developer_home' }),
    ]);
  });

  it('reports limiting, unlimiting and deleting a key', async () => {
    await open(WITH_KEY());
    const section = projectSection('Project 1');
    const toggle = within(section).getByRole('switch');
    await press(toggle);
    await press(toggle);
    await press(within(section).getByRole('button', { name: 'Delete key, Key 1' }));
    await press(button('Delete'));
    expect(named('action_completed')).toEqual([
      expect.objectContaining({ action: 'key_restricted', status: 'success', item_id: 'k1', step: 'developer_home' }),
      expect.objectContaining({ action: 'key_unrestricted', status: 'success', item_id: 'k1' }),
      expect.objectContaining({ action: 'key_deleted', status: 'success', item_id: 'k1' }),
    ]);
  });

  it('reports adding a website to limit a key as website_added, then key_restricted', async () => {
    await open(WITH_KEY());
    await press(within(projectSection('Project 2')).getByRole('switch'));
    type(field(/Your website/), 'example.org');
    await press(button('Limit key'));
    expect(named('action_completed')).toEqual([
      expect.objectContaining({ action: 'website_added', item_type: 'project', item_id: 'p2' }),
      expect.objectContaining({ action: 'key_restricted', item_type: 'key', item_id: 'k2' }),
    ]);
  });

  /* Opening a dialog is a click; closing it without saving is cancel. The action itself only comes from the server. */
  const clicks = () => named('element_clicked').map((e) => [e.element_value, e.element_type, e.item_type, e.item_id]);

  it('reports opening and cancelling the delete-key dialog, and no key_deleted', async () => {
    await open(WITH_KEY());
    await press(within(projectSection('Project 1')).getByRole('button', { name: 'Delete key, Key 1' }));
    await press(button('Cancel'));
    expect(clicks()).toEqual([
      ['delete_key', 'button', 'key', 'k1'],
      ['cancel_delete_key', 'button', 'key', 'k1'],
    ]);
    expect(named('action_completed')).toEqual([]);
  });

  it('reports the limit switch on a project with no website as limit_key, and its cancel', async () => {
    await open(WITH_KEY());
    await press(within(projectSection('Project 2')).getByRole('switch'));
    await press(button('Cancel'));
    expect(clicks()).toEqual([
      ['limit_key', 'switch', 'key', 'k2'],
      ['cancel_limit_key', 'button', 'key', 'k2'],
    ]);
  });

  it('reports Add website as add_website on the project, and its cancel', async () => {
    await open(WITH_KEY());
    await press(within(projectSection('Project 2')).getAllByRole('button', { name: 'Add website' })[0]);
    await press(button('Cancel'));
    expect(clicks()).toEqual([
      ['add_website', 'button', 'project', 'p2'],
      ['cancel_add_website', 'button', 'project', 'p2'],
    ]);
  });

  it('reports opening and cancelling the delete-project dialog', async () => {
    await open(WITH_KEY());
    await press(within(projectSection('Project 2')).getByRole('button', { name: 'Edit project details' }));
    await press(button('Delete this project'));
    await press(button('Cancel'));
    expect(clicks().slice(-2)).toEqual([
      ['delete_project', 'button', 'project', 'p2'],
      ['cancel_delete_project', 'button', 'project', 'p2'],
    ]);
    expect(named('action_completed')).toEqual([]);
  });

  it("sends the publish form's fixed answers over its three events, and nothing typed", async () => {
    await open({ ...READY, projects: [project(1, { websiteUrl: 'https://daftracker.org', keys: [key(1)] })] });
    await press(within(projectSection('Project 1')).getByRole('button', { name: 'Publish project' }));
    await click(field("Show my name with the project if it's featured"));
    await click(field('Learning & Study Tools'));
    await click(field('Visualization & Data Analysis'));
    type(field('Link to source code'), 'github.com/example/daf');
    type(field(/What inspired you/), 'My chavruta');
    await click(screen.getByRole('radio', { name: 'Yes' }));
    await click(screen.getByRole('radio', { name: 'About 100' }));
    await click(field("I've added the Powered by Sefaria logo"));
    await press(button('Submit for review'));
    await tick();

    const submitted = named('action_completed').find((e) => e.action === 'project_submitted');
    expect(JSON.parse(submitted.attributes)).toEqual({
      project_purpose: 'personal',
      monthly_users: 'about_100',
      built_with_ai: true,
    });
    const form = named('step_completed').find((e) => e.step === 'publish_form');
    expect(JSON.parse(form.attributes)).toEqual({ categories: 'learning,visualization', newsletter_opt_in: false });
    const done = named('step_started').find((e) => e.step === 'publish_submitted');
    expect(JSON.parse(done.attributes)).toEqual({
      show_name: true,
      has_source_code: true,
      added_logo: true,
      added_donate_link: false,
    });
    const sent = JSON.stringify(global.gtag.mock.calls);
    for (const text of ['github.com', 'My chavruta', 'daftracker']) {
      expect(sent).not.toContain(text);
    }
    for (const e of [submitted, form, done]) {
      expect(e.attributes.length).toBeLessThanOrEqual(100);
    }
  });

  it('reports Publish project and the docs links', async () => {
    await open(WITH_KEY());
    await press(within(projectSection('Project 1')).getByRole('button', { name: 'Publish project' }));
    expect(named('element_clicked').pop()).toEqual(
      expect.objectContaining({ element_value: 'publish_project', item_type: 'project', item_id: 'p1' })
    );
    expect(steps().pop()).toBe('publish_form');
    await press(button('Cancel'));
    await press(screen.getAllByRole('link', { name: /Technical documentation/ })[0]);
    expect(named('element_clicked').pop()).toEqual(
      expect.objectContaining({ element_type: 'link', element_value: 'api_docs', step: 'developer_home' })
    );
  });

  it('reports editing and deleting a project', async () => {
    await open(WITH_KEY());
    await press(within(projectSection('Project 2')).getByRole('button', { name: 'Edit project details' }));
    expect(steps().pop()).toBe('edit_project');
    type(field(/Short description/), 'New words');
    await press(button('Save project'));
    expect(named('action_completed').pop()).toEqual(
      expect.objectContaining({ action: 'project_updated', item_id: 'p2', step: 'edit_project' })
    );
    expect(named('step_completed').pop()).toEqual(expect.objectContaining({ step: 'edit_project' }));
    expect(steps().pop()).toBe('developer_home');
  });
});

describe('where a flow starts', () => {
  it('sends nothing while another settings tab is showing', async () => {
    await open({ ...READY, projects: [] }, 'account');
    await tick();
    expect(global.gtag).not.toHaveBeenCalled();
  });

  it('starts a new flow from the tab, and again on a click while already there', async () => {
    const page = await open({ ...READY, projects: [] }, 'account');
    await tick();
    await press(screen.getByRole('link', { name: 'Developer Settings' }));
    page.update({ tab: 'developer' });
    await tick();
    await press(screen.getByRole('link', { name: 'Developer Settings' }));
    const starts = named('flow_started');
    expect(starts.map((e) => e.source)).toEqual(['developer_tab', 'developer_tab']);
    expect(starts[0].flow_id).not.toBe(starts[1].flow_id);
    expect(named('step_started').map((e) => e.step + ':' + (e.flow_id === starts[0].flow_id ? 1 : 2))).toEqual([
      'developer_home:1',
      'developer_home:2',
    ]);
    // Starting over from the tab ends the first flow.
    expect(named('flow_ended')).toEqual([
      expect.objectContaining({ flow_id: starts[0].flow_id, exit: 'developer_tab', last_step: 'developer_home' }),
    ]);
  });

  it("labels the Powered by site's link share_link", async () => {
    loadSettings({ search: '?share' });
    global.gtag = jest.fn();
    await open({ ...READY, projects: [project(1)] });
    await tick();
    expect(named('flow_started')[0].source).toBe('share_link');
    expect(steps()).toEqual(['publish_form']);
  });

  it('labels Continue from the confirmation page confirm_email_link', async () => {
    loadSettings({ search: '?continue' });
    global.gtag = jest.fn();
    await open(SSO_NEW);
    await tick();
    expect(named('flow_started')[0].source).toBe('confirm_email_link');
  });

  it('starts a flow on the page the confirmation email opens', async () => {
    const { React, EmailConfirmedPage } = loadSettings();
    global.gtag = jest.fn();
    renderElement(React.createElement(EmailConfirmedPage));
    await tick();
    expect(events().map((e) => e.name + ':' + (e.source || e.step))).toEqual([
      'flow_started:confirm_email_link',
      'step_started:link_confirmed',
    ]);
  });
});

describe('where a flow ends', () => {
  it('ends with account_tab when the Account tab opens', async () => {
    const page = await open({ ...READY, projects: [] });
    const flowId = named('flow_started')[0].flow_id;
    page.update({ tab: 'account' });
    await tick();
    expect(named('flow_ended')).toEqual([
      expect.objectContaining({ flow_id: flowId, exit: 'account_tab', last_step: 'developer_home' }),
    ]);
  });

  it('ends with navigated when the settings page closes inside the app', async () => {
    await open(SSO_NEW);
    await press(button('Get started'));
    cleanup();
    expect(named('flow_ended')).toEqual([expect.objectContaining({ exit: 'navigated', last_step: 'about_you' })]);
  });

  it('ends with page_closed when the page goes away, and only once', async () => {
    await open({ ...READY, projects: [] });
    window.dispatchEvent(new Event('pagehide'));
    cleanup();
    expect(named('flow_ended')).toEqual([
      expect.objectContaining({ exit: 'page_closed', last_step: 'developer_home' }),
    ]);
  });
});

describe('Cancel, and saves the page stops before the server', () => {
  const toProjectStep = async () => {
    await open(SSO_NEW);
    await press(button('Get started'));
    await choose('What best describes you?', 'Very technical');
    await press(button('Continue'));
  };

  it('reports Cancel as cancel, not back', async () => {
    await open(SSO_NEW);
    await press(button('Get started'));
    await press(button('Cancel'));
    expect(named('element_clicked').pop()).toEqual(
      expect.objectContaining({ element_value: 'cancel', step: 'about_you' })
    );
  });

  it('reports an empty project form as project_created failing with missing_project_name', async () => {
    await toProjectStep();
    await press(button('Continue'));
    expect(server.state.projects || []).toHaveLength(0);
    expect(named('action_completed').pop()).toEqual(
      expect.objectContaining({
        action: 'project_created',
        status: 'failure',
        error: 'missing_project_name',
        step: 'project',
      })
    );
    expect(named('step_completed').map((e) => e.step)).toEqual(['welcome', 'about_you']);
  });

  it('reports an empty key name as key_created failing with missing_key_name', async () => {
    await toProjectStep();
    type(field(/Project name/), 'Daf Tracker');
    await choose('What are you building?', 'A personal project');
    type(field(/Short description/), 'Tracks the daf');
    await press(button('Continue'));
    await press(button('Create API key'));
    expect(named('action_completed').pop()).toEqual(
      expect.objectContaining({
        action: 'key_created',
        status: 'failure',
        error: 'missing_key_name',
        step: 'create_key',
      })
    );
  });

  it('reports a website that is not an address as invalid_website', async () => {
    await toProjectStep();
    type(field(/Project name/), 'Daf Tracker');
    await choose('What are you building?', 'A personal project');
    type(field(/Short description/), 'Tracks the daf');
    await press(button('Continue'));
    type(field(/API key name/), 'Website key');
    await press(screen.getByRole('switch', { name: 'Limit this key to your website' }));
    type(field(/Your website/), 'not a site');
    await press(button('Create API key'));
    expect(named('action_completed').pop()).toEqual(
      expect.objectContaining({ action: 'key_created', status: 'failure', error: 'invalid_website' })
    );
    expect(JSON.stringify(global.gtag.mock.calls)).not.toContain('not a site');
  });
});

describe('attributes', () => {
  const FlowAnalytics = () => require('../sefaria/flowAnalytics').default;
  const sentAttributes = () => named('element_clicked').pop().attributes;
  beforeEach(() => {
    FlowAnalytics().defineAttributes('test_flow', { size: ['small', 'large'], account: 'id' });
    FlowAnalytics().startFlow('test_flow', 'deep_link');
  });
  const click = (attributes) =>
    FlowAnalytics().elementClicked('test_flow', { elementType: 'button', elementValue: 'x', attributes });

  it('sends declared keys with allowed values as JSON', () => {
    click({ size: 'small', account: 42 });
    expect(JSON.parse(sentAttributes())).toEqual({ size: 'small', account: 42 });
  });

  it('drops undeclared keys and values outside the list, so typed text cannot get in', () => {
    click({ size: 'Daf Tracker', note: 'hello', account: 'tova@example.org' });
    expect(sentAttributes()).toBeUndefined();
    expect(JSON.stringify(global.gtag.mock.calls)).not.toContain('tova@example.org');
  });

  it('drops the whole object rather than send one GA4 would cut off at 100 characters', () => {
    FlowAnalytics().defineAttributes('test_flow', { a: 'id', b: 'id', c: 'id' });
    const long = '0123456789abcdef0123456789abcdef';
    click({ a: long, b: long, c: long });
    expect(sentAttributes()).toBeUndefined();
  });

  it('sends nothing for a flow that declared no attributes', () => {
    FlowAnalytics().startFlow('other_flow', 'deep_link');
    FlowAnalytics().elementClicked('other_flow', { elementValue: 'x', attributes: { size: 'small' } });
    expect(named('element_clicked').pop().attributes).toBeUndefined();
  });
});

describe('setup state on flow_started', () => {
  it.each([
    ['not_started', { developerEnabled: false }],
    ['in_progress', { developerEnabled: true, projects: [] }],
    ['in_progress', { developerEnabled: false, confirmationSentAt: '2026-11-29T10:00:00Z' }],
    ['in_progress', { developerEnabled: true, projects: [{ keys: [] }] }],
    ['complete', { developerEnabled: true, projects: [{ keys: [{ id: 'k1' }] }] }],
  ])('%s', (expected, state) => {
    const { setupStatus } = require('../developerSettingsAnalytics');
    expect(setupStatus(state)).toBe(expected);
  });

  it.each([
    [[], 'email'],
    [['google'], 'google'],
    [['apple'], 'apple'],
    [['apple', 'google'], 'google_and_apple'],
  ])('sign_in_method for %j is %s', (providers, expected) => {
    const { signInMethod } = require('../developerSettingsAnalytics');
    expect(signInMethod(providers)).toBe(expected);
  });

  it('sends setup_status and sign_in_method when a visit begins', async () => {
    await open(EMAIL_NEW);
    expect(JSON.parse(named('flow_started')[0].attributes)).toEqual({
      setup_status: 'not_started',
      sign_in_method: 'email',
    });
    cleanup();
    global.gtag.mockClear();
    loadSettings();
    await open({ ...READY, projects: [project(1, { keys: [key(1)] })] }, 'developer', {
      accountSettings: { ...ACCOUNT_SETTINGS, socialProviders: ['google'] },
    });
    expect(JSON.parse(named('flow_started')[0].attributes)).toEqual({
      setup_status: 'complete',
      sign_in_method: 'google',
    });
  });
});

describe('the confirmation link pages', () => {
  const show = async (status) => {
    const lib = loadSettings();
    global.gtag = jest.fn();
    server = fakeServer();
    renderElement(lib.React.createElement(lib.EmailLinkPage, { link: { status, key: 'abc123', account: 7 } }));
    await tick();
  };

  it.each([
    ['expired', 'link_expired'],
    ['already-confirmed', 'link_already_used'],
    ['not-account-email', 'link_wrong_address'],
    ['address-in-use', 'link_address_in_use'],
  ])('%s reports %s, tied to the account', async (status, step) => {
    await show(status);
    const [start] = named('flow_started');
    expect(start).toEqual(expect.objectContaining({ source: 'confirm_email_link', attributes: '{"account_id":7}' }));
    expect(steps()).toEqual([step]);
  });

  it('reports a new link as confirmation_resent, then Check your email', async () => {
    await show('expired');
    await press(button('Send a new link'));
    expect(named('action_completed')).toEqual([
      expect.objectContaining({ action: 'confirmation_resent', status: 'success', attributes: '{"account_id":7}' }),
    ]);
    expect(named('step_started').pop()).toEqual(
      expect.objectContaining({ step: 'new_link_sent', previous_step: 'link_expired' })
    );
    expect(JSON.stringify(global.gtag.mock.calls)).not.toContain('abc123');
  });

  it('ties the confirmed page to the account too', async () => {
    const lib = loadSettings();
    global.gtag = jest.fn();
    renderElement(lib.React.createElement(lib.EmailConfirmedPage, { link: { status: 'confirmed', account: 7 } }));
    await tick();
    expect(named('flow_started')[0].attributes).toBe('{"account_id":7}');
    expect(steps()).toEqual(['link_confirmed']);
  });
});

describe('the secret guard', () => {
  it('drops any field that holds a key value, and sends the rest', () => {
    const FlowAnalytics = require('../sefaria/flowAnalytics').default;
    FlowAnalytics.startFlow('test_flow', 'deep_link');
    FlowAnalytics.elementClicked('test_flow', {
      elementType: 'button',
      elementValue: 'copy_key',
      itemType: 'key',
      itemId: 'sfr_' + 'A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6',
    });
    const sent = named('element_clicked').pop();
    expect(sent).toEqual(expect.objectContaining({ element_value: 'copy_key', item_type: 'key' }));
    expect(sent.item_id).toBeUndefined();
    expect(JSON.stringify(global.gtag.mock.calls)).not.toContain('sfr_A1b2');
  });

  it('drops the shown prefix of a key too', () => {
    const FlowAnalytics = require('../sefaria/flowAnalytics').default;
    FlowAnalytics.startFlow('test_flow', 'deep_link');
    FlowAnalytics.elementClicked('test_flow', {
      elementType: 'button',
      elementValue: 'copy_key',
      itemId: 'sfr_a1B2c3',
    });
    expect(named('element_clicked').pop().item_id).toBeUndefined();
  });
});

describe('when analytics itself breaks, the page still works', () => {
  it('finishes setup and shows the key when gtag throws on every call', async () => {
    global.gtag = jest.fn(() => {
      throw new Error('blocked');
    });
    await open(SSO_NEW);
    await press(button('Get started'));
    await choose('What best describes you?', 'Very technical');
    await press(button('Continue'));
    type(field(/Project name/), 'Daf Tracker');
    await choose('What are you building?', 'A personal project');
    type(field(/Short description/), 'Tracks the daf');
    await press(button('Continue'));
    type(field(/API key name/), 'Website key');
    await press(button('Create API key'));
    await advance(4000);
    await tick();
    expect(server.state.projects[0].keys).toHaveLength(1);
    expect(screen.getAllByText('Website key').length).toBeGreaterThan(0);
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('passes the answer through when it lacks the id analytics wanted', async () => {
    const DeveloperAnalytics = require('../developerSettingsAnalytics').default;
    const answer = await DeveloperAnalytics.track(Promise.resolve(undefined), 'key_created', {
      itemType: 'key',
      itemId: (data) => data.keyId,
    });
    expect(answer).toBeUndefined();
    expect(named('action_completed').pop()).toEqual(
      expect.objectContaining({ action: 'key_created', status: 'success', item_type: 'key' })
    );
  });

  it('still works with no gtag at all (an ad blocker removed it)', async () => {
    delete global.gtag;
    await open(SSO_NEW);
    await press(button('Get started'));
    expect(screen.getByRole('button', { name: 'Continue' })).toBeTruthy();
  });
});

describe('errorCode', () => {
  const { errorCode } = require('../developerSettingsAnalytics');
  const err = (message, status) => Object.assign(new Error(message), status ? { status } : {});
  it.each([
    ['Wait a minute before asking for another email.', 429, 'rate_limited'],
    ["You've asked for 5 links today. Try again tomorrow.", 429, 'daily_limit'],
    ['A project can have at most 5 keys.', 400, 'key_limit_reached'],
    ['An account can have at most 10 projects. To add more, contact hello@sefaria.org.', 400, 'project_limit_reached'],
    ['The website is not a valid web address.', 400, 'invalid_website'],
    ['Something new.', 500, 'http_500'],
    ['', undefined, 'network_error'],
  ])('%s -> %s', (message, status, code) => {
    expect(errorCode(err(message, status))).toBe(code);
  });
});
