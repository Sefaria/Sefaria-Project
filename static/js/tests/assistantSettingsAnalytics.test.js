/* Testing done using Jest */
// Analytics of the Library Assistant tab of Settings (assistantSettingsAnalytics.js): one flow per visit
// (flow = assistant_settings), action_completed for every server answer, element_clicked for the clicks with no
// outcome of their own. Spec: "Personalized LA Responses: Analytics Events" (Dec 2026).
import React from 'react';
import ReactDOM from 'react-dom';
import { act, Simulate } from 'react-dom/test-utils';
import LibraryAssistantSettings from '../LibraryAssistantSettings';

jest.mock('../sefaria/sefaria', () => {
  const en = jest.requireActual('../sefaria/i18n/interface/en.json');
  return {
    __esModule: true,
    default: { interfaceLang: 'english', _: (k) => k, _keyedString: (id) => en[id], _v: (text) => text.en },
  };
});
jest.mock('../sefaria/sefariaJquery', () => ({
  __esModule: true,
  get default() {
    return global.$;
  },
}));
jest.mock('../Misc', () => ({
  __esModule: true,
  InterfaceText: ({ text, children }) => (text ? text.en : (children ?? null)),
}));

const BASE = 'https://la.example/api';
const state = (over = {}) => ({
  instructions: { text: '', enabled: true, updatedAt: null },
  profile: { text: '# A\nB', sections: [], enabled: true, updatedAt: null, updatedBy: null, revision: 0 },
  labEnabled: false,
  testing: { showPlainResponse: false, updateEveryMessage: false },
  ...over,
});
const reply = (body, status = 200) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
const jqXHR = () => {
  const req = { fail: jest.fn((fn) => ((req.failFn = fn), req)) };
  return req;
};

let container;
let events;
const flush = () => act(() => new Promise((r) => setTimeout(r, 0)));
const render = async (props = {}) => {
  container = document.createElement('div');
  document.body.appendChild(container);
  await act(async () => {
    ReactDOM.render(
      <LibraryAssistantSettings
        chatbot_user_token="tok"
        chatbot_api_base_url={BASE}
        libraryAssistantEnabled={true}
        {...props}
      />,
      container
    );
  });
  await flush();
};
const rerender = (props) =>
  act(async () => {
    ReactDOM.render(
      <LibraryAssistantSettings
        chatbot_user_token="tok"
        chatbot_api_base_url={BASE}
        libraryAssistantEnabled={true}
        {...props}
      />,
      container
    );
  });
const q = (sel) => container.querySelector(sel);
const byText = (sel, text) => [...container.querySelectorAll(sel)].find((e) => e.textContent.includes(text));
const type = (el, value) => act(async () => Simulate.change(el, { target: { value } }));
const check = (el, checked) => act(async () => Simulate.change(el, { target: { checked } }));
const named = (name) => events.filter((e) => e.name === name);
const actionsSent = () => named('action_completed').map(({ action, status, error }) => ({ action, status, error }));

beforeEach(() => {
  events = [];
  window.gtag = (command, name, params) => {
    if (command === 'event') events.push({ name, ...params });
  };
  global.fetch = jest.fn(() => reply(state()));
  global.$ = { post: jest.fn(() => jqXHR()) };
  global.$.ajax = jest.fn((opts) => global.$.post(opts.url, opts.data, opts.success));
});
afterEach(() => {
  if (container && container.isConnected) {
    ReactDOM.unmountComponentAtNode(container);
    container.remove();
  }
  delete window.gtag;
});

describe('the flow', () => {
  it('starts when the tab is shown and ends when another tab is, every event carrying its flow_id', async () => {
    await render();
    const [started] = named('flow_started');
    expect(started).toMatchObject({ flow: 'assistant_settings', source: 'direct' });
    expect(started.flow_id).toBeTruthy();

    await act(async () => Simulate.click(byText('#about-personalization a', 'Learn more')));
    expect(named('element_clicked')[0]).toMatchObject({
      flow: 'assistant_settings',
      flow_id: started.flow_id,
      element_type: 'link',
      element_value: 'learn_more',
    });

    await rerender({ active: false });
    expect(named('flow_ended')[0]).toMatchObject({ flow_id: started.flow_id, exit: 'settings_tab' });

    // Back by the tab: a new visit
    await rerender({ active: true });
    const again = named('flow_started')[1];
    expect(again.source).toBe('settings_tab');
    expect(again.flow_id).not.toBe(started.flow_id);
  });

  it('a tab mounted hidden starts its first flow from the tab', async () => {
    await render({ active: false });
    expect(named('flow_started')).toHaveLength(0);
    await rerender({ active: true });
    expect(named('flow_started')[0].source).toBe('settings_tab');
  });

  it("takes the widget link's source from the address", async () => {
    window.history.replaceState(null, '', '/settings/library-assistant?source=personalization_toast#personalization');
    try {
      await render();
      expect(named('flow_started')[0].source).toBe('personalization_toast');
    } finally {
      window.history.replaceState(null, '', '/');
    }
  });

  it('ignores a source that is not one of the widget links', async () => {
    window.history.replaceState(null, '', '/settings/library-assistant?source=<script>');
    try {
      await render();
      expect(named('flow_started')[0].source).toBe('direct');
    } finally {
      window.history.replaceState(null, '', '/');
    }
  });

  it('ends as navigated when the page leaves Settings', async () => {
    await render();
    await act(async () => ReactDOM.unmountComponentAtNode(container));
    expect(named('flow_ended')[0].exit).toBe('navigated');
  });
});

describe('action_completed', () => {
  it('the switches, when the server answers', async () => {
    await render();
    await check(q('#laProfile'), false);
    await check(q('#laInstructions'), false);
    await flush();
    expect(actionsSent()).toEqual([
      { action: 'profile_disabled', status: 'success', error: undefined },
      { action: 'instructions_disabled', status: 'success', error: undefined },
    ]);
  });

  it('a switch the server refuses is a failure with a code', async () => {
    await render();
    global.fetch.mockImplementation(() => reply({ error: 'rate' }, 429));
    await check(q('#laProfile'), false);
    await flush();
    expect(actionsSent()).toEqual([{ action: 'profile_disabled', status: 'failure', error: 'rate_limited' }]);
  });

  it('the Library Assistant switch: success, and a failure with the HTTP status', async () => {
    await render();
    await check(q('#laAssistant'), false);
    const [, , done] = global.$.post.mock.calls[0];
    await act(async () => done({}));
    await check(q('#laAssistant'), true);
    await act(async () => global.$.post.mock.results[1].value.failFn({ status: 500 }));
    expect(actionsSent()).toEqual([
      { action: 'assistant_disabled', status: 'success', error: undefined },
      { action: 'assistant_enabled', status: 'failure', error: 'http_500' },
    ]);
  });

  it('Update profile: profile_updated, and a refused edit as failure: refused', async () => {
    await render();
    global.fetch.mockImplementation(() => reply({ ...state(), edit: { status: 'applied' } }));
    await type(q('#laEdit'), 'Shorter answers');
    await act(async () => Simulate.click(byText('button', 'Update profile')));
    await flush();
    global.fetch.mockImplementation(() => reply({ edit: { status: 'refused', reason: 'never sent' } }));
    await type(q('#laEdit'), 'Only Ramban');
    await act(async () => Simulate.click(byText('button', 'Update profile')));
    await flush();
    expect(actionsSent()).toEqual([
      { action: 'profile_updated', status: 'success', error: undefined },
      { action: 'profile_updated', status: 'failure', error: 'refused' },
    ]);
    expect(JSON.stringify(events)).not.toContain('never sent');
    expect(JSON.stringify(events)).not.toContain('Ramban');
  });

  it('Clear profile: clicks for the button and Cancel, then profile_cleared', async () => {
    await render();
    await act(async () => Simulate.click(byText('#profile button', 'Clear profile')));
    await act(async () => Simulate.click(byText('[role="alertdialog"] button', 'Cancel')));
    await act(async () => Simulate.click(byText('#profile button', 'Clear profile')));
    await act(async () => Simulate.click(byText('[role="alertdialog"] button', 'Clear profile')));
    await flush();
    expect(named('element_clicked').map((e) => e.element_value)).toEqual([
      'clear_profile',
      'cancel_clear_profile',
      'clear_profile',
    ]);
    expect(actionsSent()).toEqual([{ action: 'profile_cleared', status: 'success', error: undefined }]);
  });
});

describe('Instructions (sent only by Update or Clear)', () => {
  const withSaved = (text) =>
    global.fetch.mockImplementation(() => reply(state({ instructions: { text, enabled: true, updatedAt: null } })));

  it('Update: one instructions_saved, without the text', async () => {
    await render();
    await type(q('#laInstructionsText'), 'Short');
    await type(q('#laInstructionsText'), 'Short answers.');
    await flush();
    expect(actionsSent()).toEqual([]); // typing sends nothing
    await act(async () => Simulate.click(q('#laInstructionsUpdate')));
    await flush();
    expect(actionsSent()).toEqual([{ action: 'instructions_saved', status: 'success', error: undefined }]);
    expect(JSON.stringify(events)).not.toContain('Short');
  });

  it('Clear: instructions_cleared', async () => {
    withSaved('Old');
    await render();
    await act(async () => Simulate.click(q('#laInstructionsClear')));
    await act(async () => Simulate.click(q('[role="alertdialog"] .laButtonDanger')));
    await flush();
    expect(actionsSent()).toEqual([{ action: 'instructions_cleared', status: 'success', error: undefined }]);
  });

  it('a save the server rejects as too long: failure, instructions_too_long', async () => {
    await render();
    global.fetch.mockImplementation(() => reply({ error: 'too_long', max: 300 }, 400));
    await type(q('#laInstructionsText'), 'Short answers.');
    await act(async () => Simulate.click(q('#laInstructionsUpdate')));
    await flush();
    expect(actionsSent()).toEqual([
      { action: 'instructions_saved', status: 'failure', error: 'instructions_too_long' },
    ]);
  });

  it('Clear on a box the server already has empty sends nothing', async () => {
    await render();
    await type(q('#laInstructionsText'), 'x'.repeat(301));
    await act(async () => Simulate.click(q('#laInstructionsClear')));
    await flush();
    expect(actionsSent()).toEqual([]);
  });
});
