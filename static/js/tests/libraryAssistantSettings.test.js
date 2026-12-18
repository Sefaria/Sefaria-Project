/* Testing done using Jest */
// The Library Assistant tab of Settings: its own on/off, and Personalized answers (Profile, Instructions,
// testing tools) read and written over HTTP with the user's token. Every change saves on its own.
// No React testing library here: react-dom/test-utils only.
import React from 'react';
import ReactDOM from 'react-dom';
import { act, Simulate } from 'react-dom/test-utils';
import Sefaria from '../sefaria/sefaria';
import LibraryAssistantSettings, {
  changedSectionIndex,
  describeRun,
  INSTRUCTIONS_SAVE_MS,
  isPreviewBase,
  LOAD_TIMEOUT_MS,
  MUTATION_TIMEOUT_MS,
  parseSections,
  shouldMock,
} from '../LibraryAssistantSettings';

// Keyed strings resolve from the real English file, as in an English interface.
jest.mock('../sefaria/sefaria', () => {
  const en = jest.requireActual('../sefaria/i18n/interface/en.json');
  return {
    __esModule: true,
    default: { interfaceLang: 'english', _: (k) => k, _keyedString: (id) => en[id], _v: (text) => text.en },
  };
});
jest.mock('../Misc', () => ({
  __esModule: true,
  InterfaceText: ({ text, children }) => (text ? text.en : (children ?? null)),
}));

const BASE = 'https://la.example/api';
const state = (over = {}) => ({
  instructions: { text: '', enabled: true, updatedAt: null },
  profile: { text: '', sections: [], enabled: true, updatedAt: null, updatedBy: null, revision: 0 },
  labEnabled: false,
  testing: { showPlainResponse: false, updateEveryMessage: false },
  ...over,
});
const reply = (body, status = 200) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });

// A jQuery-like request: the component chains .fail on what $.post returns.
const jqXHR = () => {
  const req = { fail: jest.fn((fn) => ((req.failFn = fn), req)) };
  return req;
};

let container;
const flush = () => act(() => new Promise((r) => setTimeout(r, 0)));
const mount = async (props = {}) => {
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
};
const render = async (props) => {
  await mount(props);
  await flush();
};
const pagehide = () => act(() => void window.dispatchEvent(new Event('pagehide')));
const unmount = () => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
};
const q = (sel) => container.querySelector(sel);
const byText = (sel, text) => [...container.querySelectorAll(sel)].find((e) => e.textContent.includes(text));
const sent = (i) => JSON.parse(global.fetch.mock.calls[i][1].body);
const actions = () => global.fetch.mock.calls.map((c) => JSON.parse(c[1].body).action);
const type = (el, value) =>
  act(async () => {
    Simulate.change(el, { target: { value } });
  });
const check = (el, checked) =>
  act(async () => {
    Simulate.change(el, { target: { checked } });
  });

beforeEach(() => {
  global.fetch = jest.fn(() => reply(state()));
  // The component calls $.ajax({url, data, success, timeout}); tests drive it through the post mock.
  global.$ = { post: jest.fn(() => jqXHR()) };
  global.$.ajax = jest.fn((opts) => global.$.post(opts.url, opts.data, opts.success));
});
afterEach(() => {
  jest.useRealTimers();
  if (container && container.isConnected) unmount();
});

describe('helpers', () => {
  it('describes a run in plain words, then the codes', () => {
    expect(describeRun({ status: 'no_change', reason: 'no_new_prompts' })).toBe(
      'No change to the Profile. No new questions since the last update. Instructions never change the Profile. (no_change: no_new_prompts)'
    );
    expect(describeRun({ status: 'odd' })).toBe('odd');
  });

  it('knows a preview deployment by its host', () => {
    expect(isPreviewBase('https://9298.ai-server.coolifydev.sefaria.org/api')).toBe(true);
    expect(isPreviewBase('https://chat.sefaria.org/api')).toBe(false);
    expect(isPreviewBase('not a url')).toBe(false);
  });

  it('mocks only on this machine, a cauldron or a preview host: denied for every other host', () => {
    for (const host of [
      'www.sefaria.org',
      'www.sefaria.org.',
      'sefaria.org.',
      'www.sefaria.org.il.',
      'a.sefaria.org.il',
      'example.com',
      'evil-localhost.com',
      'localhost.evil.com',
      'cauldron.sefaria.org.evil.com',
      'xcauldron.sefaria.org',
      'chat.sefaria.org',
    ]) {
      expect(shouldMock(host, '?la_mock=1')).toBe(false);
    }
    for (const host of ['localhost', 'localhost.', '127.0.0.1', '[::1]', '::1', 'cauldron-x.cauldron.sefaria.org']) {
      expect(shouldMock(host, '?la_mock=1')).toBe(true);
    }
    expect(shouldMock('cauldron-x.cauldron.sefaria.org.', '?la_mock=1')).toBe(true);
    expect(shouldMock('9298.ai-server.coolifydev.sefaria.org', '?la_mock=1')).toBe(true);
    expect(shouldMock('localhost', '')).toBe(false);
  });

  it('parses Profile headings and paragraphs', () => {
    expect(parseSections('# How you learn\nShort answers.\n\n# Studying\nGenesis')).toEqual([
      { heading: 'How you learn', body: 'Short answers.' },
      { heading: 'Studying', body: 'Genesis' },
    ]);
  });
});

const MAX_TEXT = 300;

describe('parseSections line breaks', () => {
  it('keeps line breaks and blank-line paragraph breaks inside a section', () => {
    expect(parseSections('# A\nOne\nTwo\n\n\n\nThree\n- x\n- y\n# B\nFour')).toEqual([
      { heading: 'A', body: 'One\nTwo\n\nThree\n- x\n- y' },
      { heading: 'B', body: 'Four' },
    ]);
  });
});

describe('changedSectionIndex', () => {
  it('finds a new section, and nothing when nothing changed', () => {
    expect(changedSectionIndex('# A\nOne', '# A\nOne\n# B\nTwo')).toBe(1);
    expect(changedSectionIndex('# A\nOne', '# A\nOne')).toBeNull();
  });
  it('finds an edit to the untitled first section', () => {
    expect(changedSectionIndex('Intro\n# A\nOne', 'Intro, edited\n# A\nOne')).toBe(0);
  });
  it('tells repeated headings apart', () => {
    expect(changedSectionIndex('# A\nx\n# A\ny', '# A\nx\n# A\nz')).toBe(1);
  });
});

describe('LibraryAssistantSettings', () => {
  it('shows the page title and nothing in the save status before a change', async () => {
    await render();
    expect(q('h1').textContent).toBe('Library Assistant Settings');
    expect(q('.laSaveStatus').textContent).toBe('');
  });

  it('with no token or no API base explains it and makes no call', async () => {
    await render({ chatbot_user_token: null });
    expect(q('#personalization').textContent).toContain(
      'Your personalized answers settings will show here the next time you open this page.'
    );
    unmount();
    await render({ chatbot_api_base_url: null });
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it('fetches get once with the token in the body, no custom header', async () => {
    await render();
    expect(global.fetch).toHaveBeenCalledTimes(1);
    expect(global.fetch.mock.calls[0][0]).toBe(`${BASE}/v2/personalization/settings`);
    expect(sent(0)).toEqual({ userId: 'tok', action: 'get' });
    expect(global.fetch.mock.calls[0][1].headers).toEqual({ 'Content-Type': 'application/json' });
  });

  it('prefers the preview deployment when chatbot_version is set', async () => {
    await render({ chatbot_version: 9298 });
    expect(global.fetch.mock.calls[0][0]).toBe(
      'https://9298.ai-server.coolifydev.sefaria.org/api/v2/personalization/settings'
    );
  });

  it('shows the empty Profile text and "Never updated" for Instructions', async () => {
    await render();
    expect(q('#profile').textContent).toContain(
      'As you use the Library Assistant, it will start to remember things about you and record them here.'
    );
    expect(q('#instructions').textContent).toContain('Never updated');
  });

  it('renders the Profile as text, never as HTML', async () => {
    global.fetch.mockImplementation(() =>
      reply(state({ profile: { ...state().profile, text: '# How you learn\n<b>Short</b> answers.' } }))
    );
    await render();
    expect(q('.laProfileHeading').textContent).toBe('How you learn');
    expect(q('.laProfileBody').textContent).toBe('<b>Short</b> answers.');
    expect(q('.laProfileBody b')).toBeNull();
  });

  it('puts the Profile card before the Instructions card', async () => {
    await render();
    const cards = [...container.querySelectorAll('section.laCard')].map((s) => s.id).filter(Boolean);
    expect(cards.indexOf('profile')).toBeLessThan(cards.indexOf('instructions'));
  });

  it('saves Instructions on its own once typing stops, and says so in the header', async () => {
    let finish;
    await render();
    global.fetch.mockImplementation(
      () => new Promise((resolve) => (finish = () => resolve({ ok: true, status: 200, json: () => state() })))
    );
    jest.useFakeTimers();
    await type(q('#laInstructionsText'), 'Answer in English.');
    expect(global.fetch).toHaveBeenCalledTimes(1);
    await act(async () => {
      jest.advanceTimersByTime(INSTRUCTIONS_SAVE_MS);
    });
    expect(sent(1)).toEqual({ userId: 'tok', action: 'set_instructions', text: 'Answer in English.' });
    expect(q('.laSaveStatus').textContent).toBe('Saving changes…');
    jest.useRealTimers();
    await act(async () => {
      finish();
    });
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes saved');
  });

  it('says Changes not saved when a save fails', async () => {
    await render();
    global.fetch.mockImplementation(() => reply({}, 500));
    await check(q('#laProfile'), false);
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    expect(q('.laSaveStatus').className).toContain('laSaveStatusFail');
  });

  it('saves Instructions on leaving the field, and not twice', async () => {
    await render();
    await type(q('#laInstructionsText'), 'Short answers.');
    await act(async () => Simulate.blur(q('#laInstructionsText')));
    await act(() => new Promise((r) => setTimeout(r, INSTRUCTIONS_SAVE_MS + 50)));
    await flush();
    expect(actions().filter((a) => a === 'set_instructions')).toHaveLength(1);
  });

  it('counts characters and does not save over 300', async () => {
    await render();
    await type(q('#laInstructionsText'), 'x'.repeat(301));
    expect(q('#instructions .laCount [aria-hidden="true"]').textContent).toBe('301 / 300');
    expect(q('#instructions .laCount .sr-only').textContent).toBe('301 of 300 characters');
    expect(q('#instructions').textContent).toContain('Keep it to 300 characters.');
    await act(async () => Simulate.blur(q('#laInstructionsText')));
    await flush();
    expect(actions()).not.toContain('set_instructions');
  });

  it('keeps each switch failure apart: a failed Profile toggle is not cleared by an Instructions toggle', async () => {
    await render();
    global.fetch.mockImplementation(() => reply({}, 500));
    await check(q('#laProfile'), false);
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    global.fetch.mockImplementation(() => reply(state()));
    await check(q('#laInstructions'), false);
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
  });

  it('keeps the two testing switches apart the same way', async () => {
    global.fetch.mockImplementation(() => reply(state({ labEnabled: true })));
    await render();
    global.fetch.mockImplementation(() => reply({}, 500));
    await check(q('#laEvery'), true);
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    global.fetch.mockImplementation(() => reply(state({ labEnabled: true })));
    await check(q('#laPlain'), true);
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
  });

  it('a job trigger is not a save: it leaves the header alone, even on a 429', async () => {
    global.fetch.mockImplementation(() => reply(state({ labEnabled: true })));
    await render();
    global.fetch.mockImplementation(() => reply({}, 429));
    await act(async () => Simulate.click(byText('button', 'Run now')));
    await flush();
    expect(q('.laRunResult').textContent).toBe('Hourly limit reached. Try again later.');
    expect(q('.laSaveStatus').textContent).toBe('');
  });

  it('first render ignores ?la_mock=1 (it matches the server), and the mock turns on after mount', async () => {
    window.history.pushState({}, '', '/?la_mock=1');
    try {
      // A fresh copy of the module (and of React with it) reads ?la_mock=1 when it loads.
      let Mocked, R, RDOM, RServer, act2;
      jest.resetModules();
      {
        Mocked = require('../LibraryAssistantSettings').default;
        R = require('react');
        RDOM = require('react-dom');
        RServer = require('react-dom/server');
        act2 = require('react-dom/test-utils').act;
      }
      container = document.createElement('div');
      document.body.appendChild(container);
      const html = RServer.renderToString(R.createElement(Mocked, { libraryAssistantEnabled: true }));
      expect(html).toContain('will show here the next time you open this page');
      await act2(async () => {
        RDOM.render(R.createElement(Mocked, { libraryAssistantEnabled: true }), container);
      });
      await flush();
      expect(container.textContent).not.toContain('will show here the next time you open this page');
      RDOM.unmountComponentAtNode(container);
      container.remove();
    } finally {
      window.history.pushState({}, '', '/');
    }
  });

  it('switches call toggle with the right target', async () => {
    await render();
    await check(q('#laProfile'), false);
    await flush();
    await check(q('#laInstructions'), false);
    await flush();
    expect(sent(1)).toMatchObject({ action: 'toggle', target: 'profile', enabled: false });
    expect(sent(2)).toMatchObject({ action: 'toggle', target: 'instructions', enabled: false });
  });

  it('grays what is under a switch that is off', async () => {
    global.fetch.mockImplementation(() =>
      reply(state({ instructions: { text: '', enabled: false, updatedAt: null } }))
    );
    await render();
    expect(q('#instructions .laBody').className).toContain('laBodyOff');
    expect(q('#profile .laBody').className).not.toContain('laBodyOff');
  });

  it('Clear profile needs the confirm', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
    await render();
    await act(async () => Simulate.click(byText('#profile button', 'Clear profile')));
    expect(actions()).not.toContain('clear_profile');
    expect(q('[role="alertdialog"]').textContent).toContain('Clear your profile?');
    await act(async () => Simulate.click(byText('[role="alertdialog"] button', 'Cancel')));
    expect(q('[role="alertdialog"]')).toBeNull();
    await act(async () => Simulate.click(byText('#profile button', 'Clear profile')));
    await act(async () => Simulate.click(byText('[role="alertdialog"] button', 'Clear profile')));
    await flush();
    expect(actions()).toContain('clear_profile');
  });

  it('Learn more opens the Help Center address from Weblate in a new tab', async () => {
    global.fetch.mockImplementation(() => reply(state()));
    await render();
    const link = byText('#about-personalization a', 'Learn more');
    expect(link.getAttribute('href')).toBe('https://help.sefaria.org/hc/en-us');
    expect(link.getAttribute('target')).toBe('_blank');
  });

  it('Learn more falls back to the Help Center when the translated address is not on it', async () => {
    const original = Sefaria._keyedString;
    Sefaria._keyedString = (id) =>
      id === 'assistant_settings.personalized.learn_more.url' ? 'javascript:alert(1)' : original(id);
    try {
      global.fetch.mockImplementation(() => reply(state()));
      await render();
      expect(byText('#about-personalization a', 'Learn more').getAttribute('href')).toBe(
        'https://help.sefaria.org/hc/en-us'
      );
    } finally {
      Sefaria._keyedString = original;
    }
  });

  it('shows the fixed refusal message, not the model reason, when an edit is refused', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
    await render();
    global.fetch.mockImplementation(() =>
      reply({ edit: { status: 'refused', reason: 'That belongs in your instructions.' } })
    );
    await type(q('#laEdit'), 'Only Ramban');
    await act(async () => Simulate.click(byText('button', 'Update profile')));
    await flush();
    expect(q('#profile').textContent).toContain(
      'The assistant couldn’t make that change. Try describing one specific thing to add, remove or change.'
    );
    expect(q('#profile').textContent).not.toContain('That belongs in your instructions.');
  });

  it('marks the part an edit changed as Just updated', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nOne' } })));
    await render();
    global.fetch.mockImplementation(() =>
      reply({ ...state({ profile: { ...state().profile, text: '# A\nOne\n# B\nTwo' } }), edit: { status: 'applied' } })
    );
    await type(q('#laEdit'), 'Add B');
    await act(async () => Simulate.click(byText('button', 'Update profile')));
    await flush();
    const items = [...container.querySelectorAll('.laProfileItem')];
    expect(items[1].textContent).toContain('Just updated');
    expect(items[0].textContent).not.toContain('Just updated');
    expect(q('#laEdit').value).toBe('');
  });

  it('locks the edit field while the Profile is off', async () => {
    global.fetch.mockImplementation(() =>
      reply(state({ profile: { ...state().profile, text: '# A\nB', enabled: false } }))
    );
    await render();
    expect(q('#laEdit').disabled).toBe(true);
    expect(byText('button', 'Update profile').getAttribute('aria-disabled')).toBe('true');
  });

  it('shows the 300-character limit on the edit request', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
    await render();
    await type(q('#laEdit'), 'Shorter answers');
    expect(q('#profile .laCount [aria-hidden="true"]').textContent).toBe('15 / 300');
    expect(q('#profile .laCount .sr-only').textContent).toBe('15 of 300 characters');
    expect(q('#laEdit').getAttribute('maxlength')).toBe('300');
  });

  it('an empty Profile shows only its empty text: no edit field, last updated or Clear profile', async () => {
    await render();
    expect(q('#profile').textContent).toContain('As you use the Library Assistant');
    expect(q('#laEdit')).toBeNull();
    expect(q('#profile .laMeta')).toBeNull();
    expect(q('#profile .laButtonDangerSecondary')).toBeNull();
  });

  it('lets the text direction follow what is typed, for Hebrew', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
    await render();
    expect(q('#laEdit').getAttribute('dir')).toBe('auto');
    expect(q('#laInstructionsText').getAttribute('dir')).toBe('auto');
  });

  it('hides the testing tools unless labEnabled', async () => {
    await render();
    expect(q('#testing-tools')).toBeNull();
    unmount();
    global.fetch.mockImplementation(() => reply(state({ labEnabled: true })));
    await render();
    expect(q('#testing-tools')).not.toBeNull();
  });

  it('gives every testing tool its helper line', async () => {
    global.fetch.mockImplementation(() => reply(state({ labEnabled: true })));
    await render();
    for (const id of ['laRunNow', 'laEvery', 'laPlain', 'laHealth']) {
      expect(q(`#${id}-hint`)).not.toBeNull();
    }
  });

  it('shows a Run now result in plain words, and the hourly limit on a 429', async () => {
    global.fetch.mockImplementation((url, init) => {
      const { action } = JSON.parse(init.body);
      return reply(
        action === 'run_now'
          ? { ...state({ labEnabled: true }), run: { status: 'no_change', reason: 'nothing_to_write' } }
          : state({ labEnabled: true })
      );
    });
    await render();
    await act(async () => Simulate.click(byText('button', 'Run now')));
    await flush();
    expect(q('.laRunResult').textContent).toBe(
      'No change to the Profile. Nothing new to add. (no_change: nothing_to_write)'
    );
    global.fetch.mockImplementation(() => reply({}, 429));
    await act(async () => Simulate.click(byText('button', 'Run now')));
    await flush();
    expect(q('.laRunResult').textContent).toBe('Hourly limit reached. Try again later.');
  });

  it('Run now asks for the one run kind the server accepts, and there is no Dream now', async () => {
    global.fetch.mockImplementation(() => reply(state({ labEnabled: true })));
    await render();
    expect(q('#laDreamNow-hint')).toBeNull();
    expect(q('#testing-tools').textContent).not.toContain('Dream now');
    await act(async () => Simulate.click(byText('button', 'Run now')));
    await flush();
    const sent = global.fetch.mock.calls.map(([, init]) => JSON.parse(init.body)).filter((b) => b.action === 'run_now');
    expect(sent).toHaveLength(1);
    expect(sent[0].kind).toBe('session');
  });

  it('explains a 404 on a page with no preview server, and keeps it short with one', async () => {
    global.fetch.mockImplementation(() => reply({}, 404));
    await render();
    expect(q('#personalization').textContent).toContain('Open the test link you were sent');
    unmount();
    await render({ chatbot_version: 9298 });
    expect(q('#personalization').textContent).toContain('Personalization is not available here.');
    expect(q('#personalization').textContent).not.toContain('Open the test link you were sent');
  });

  it('a first read that never answers ends in the error with Try again', async () => {
    jest.useFakeTimers();
    global.fetch.mockImplementation(
      (url, init) =>
        new Promise((resolve, reject) => init.signal.addEventListener('abort', () => reject(new Error('aborted'))))
    );
    await mount();
    expect(q('#personalization').textContent).toContain('Loading…');
    await act(async () => {
      jest.advanceTimersByTime(LOAD_TIMEOUT_MS);
    });
    jest.useRealTimers();
    await flush();
    expect(q('#personalization').textContent).toContain('Could not reach the Library Assistant. Try again.');
    global.fetch.mockImplementation(() => reply(state()));
    await act(async () => Simulate.click(byText('button', 'Try again')));
    await flush();
  });

  it('turning the assistant off posts the setting, with no reload', async () => {
    await render();
    await check(q('#laAssistant'), false);
    expect(global.$.post).toHaveBeenCalledTimes(1);
    const [url, data] = global.$.post.mock.calls[0];
    expect(url).toBe('/api/profile');
    expect(JSON.parse(data.json)).toEqual({ settings: { library_assistant: false } });
    expect(q('.laSaveStatus').textContent).toBe('Saving changes…');
    const [, , done] = global.$.post.mock.calls[0];
    await act(async () => done({}));
    expect(q('.laSaveStatus').textContent).toBe('Changes saved');
    expect(q('#laAssistant').checked).toBe(false);
  });

  it('a failed assistant save says so and puts the switch back', async () => {
    await render();
    await check(q('#laAssistant'), false);
    await act(async () => global.$.post.mock.results[0].value.failFn());
    expect(q('#libraryAssistantSetting').textContent).toContain('Could not save the setting. Try again.');
    expect(q('#laAssistant').checked).toBe(true);
  });

  it('with the assistant off: the note under its switch, the area grayed and inert, its switches off', async () => {
    await render({ libraryAssistantEnabled: false });
    expect(q('#libraryAssistantSetting .laHint').textContent).toBe(
      'Turn on the Library Assistant to activate personalized answers.'
    );
    expect(q('.laOffNote')).toBeNull();
    expect(q('#personalization').className).toContain('laGroupOff');
    expect(q('#personalization').getAttribute('inert')).toBe('true');
    expect(q('#laProfile').checked).toBe(false);
    expect(q('#laProfile').disabled).toBe(true);
  });

  it('retries an Instructions save that failed when the same text is left again', async () => {
    await render();
    await type(q('#laInstructionsText'), 'Short answers.');
    global.fetch.mockImplementation(() => reply({}, 500));
    await act(async () => Simulate.blur(q('#laInstructionsText')));
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    global.fetch.mockImplementation(() => reply(state()));
    await act(async () => Simulate.blur(q('#laInstructionsText')));
    await flush();
    expect(actions().filter((a) => a === 'set_instructions')).toHaveLength(2);
    expect(q('.laSaveStatus').textContent).toBe('Changes saved');
  });

  describe('serialized saves', () => {
    // Each fetch waits until the test answers it, in any order.
    const deferred = () => {
      const calls = [];
      global.fetch.mockImplementation((url, init) => {
        const body = JSON.parse(init.body);
        return new Promise((resolve) =>
          calls.push({ body, init, answer: (st) => resolve({ ok: true, status: 200, json: () => st }) })
        );
      });
      return calls;
    };
    const settle = async () => {
      await flush();
      await flush();
    };

    it('reverting to the saved text while a save runs ends with the server holding the field', async () => {
      await render();
      const calls = deferred();
      const field = q('#laInstructionsText');
      await type(field, 'A');
      await act(async () => Simulate.blur(field));
      await settle();
      expect(calls.map((c) => c.body.text)).toEqual(['A']);
      await type(field, '');
      await act(async () => Simulate.blur(field));
      await settle();
      expect(calls).toHaveLength(1); // not sent while A is still running
      await act(async () => calls[0].answer(state({ instructions: { text: 'A', enabled: true, updatedAt: null } })));
      await settle();
      expect(calls.map((c) => c.body.text)).toEqual(['A', '']);
      await act(async () => calls[1].answer(state()));
      await settle();
      expect(calls).toHaveLength(2);
      expect(field.value).toBe('');
      expect(q('.laSaveStatus').textContent).toBe('Changes saved');
    });

    it('does not send a toggle ahead of an earlier save, so the older State cannot land last', async () => {
      await render();
      const calls = deferred();
      const field = q('#laInstructionsText');
      await type(field, 'A');
      await act(async () => Simulate.blur(field));
      await settle();
      await check(q('#laProfile'), false);
      await settle();
      expect(calls.map((c) => c.body.action)).toEqual(['set_instructions']);
      await act(async () => calls[0].answer(state()));
      await settle();
      expect(calls.map((c) => c.body.action)).toEqual(['set_instructions', 'toggle']);
      const off = state({ profile: { ...state().profile, enabled: false } });
      await act(async () => calls[1].answer(off));
      await settle();
      expect(q('#laProfile').checked).toBe(false);
    });

    const text = (t) => state({ instructions: { text: t, enabled: true, updatedAt: null } });
    const startWrite = async (field, value) => {
      await type(field, value);
      await act(async () => Simulate.blur(field));
      await settle();
    };

    it('unmount while a write is out: the flush is queued behind it, and goes when the write is answered', async () => {
      await render();
      const calls = deferred();
      const field = q('#laInstructionsText');
      await startWrite(field, 'A');
      await type(field, 'AB');
      unmount();
      expect(calls.map((c) => c.body.text)).toEqual(['A']);
      await act(async () => calls[0].answer(text('A')));
      await settle();
      expect(calls.map((c) => c.body.text)).toEqual(['A', 'AB']);
      expect(calls[1].init.keepalive).toBe(true);
      await act(async () => calls[1].answer(text('AB')));
      await settle();
      expect(calls).toHaveLength(2);
    });

    it('unmount after the write was answered: the flush is sent at once', async () => {
      await render();
      const calls = deferred();
      const field = q('#laInstructionsText');
      await startWrite(field, 'A');
      await type(field, 'AB');
      await act(async () => calls[0].answer(text('A')));
      await settle();
      unmount();
      expect(calls.map((c) => c.body.text)).toEqual(['A', 'AB']);
    });

    it('unmount with the field reverted to the acknowledged text while a write is out: the revert is queued', async () => {
      await render();
      const calls = deferred();
      const field = q('#laInstructionsText');
      await startWrite(field, 'A');
      await type(field, '');
      unmount();
      expect(calls).toHaveLength(1);
      await act(async () => calls[0].answer(text('A')));
      await settle();
      expect(calls.map((c) => c.body.text)).toEqual(['A', '']);
    });

    it('pagehide while a write is out: queued with keepalive behind it, never sent twice', async () => {
      await render();
      const calls = deferred();
      const field = q('#laInstructionsText');
      await startWrite(field, 'A');
      await type(field, 'AB');
      pagehide();
      pagehide();
      unmount();
      expect(calls).toHaveLength(1);
      await act(async () => calls[0].answer(text('A')));
      await settle();
      expect(calls.map((c) => c.body.text)).toEqual(['A', 'AB']);
      expect(calls[1].init.keepalive).toBe(true);
      await act(async () => calls[1].answer(text('AB')));
      await settle();
      expect(calls).toHaveLength(2);
    });

    it('pagehide after the write was answered: sent directly with keepalive', async () => {
      await render();
      const calls = deferred();
      const field = q('#laInstructionsText');
      await startWrite(field, 'A');
      await type(field, 'AB');
      await act(async () => calls[0].answer(text('A')));
      await settle();
      pagehide();
      expect(calls.map((c) => c.body.text)).toEqual(['A', 'AB']);
      expect(calls[1].init.keepalive).toBe(true);
    });

    it('a write that fails after unmount does not throw, and a later pagehide does not resend the failed text', async () => {
      await render();
      const calls = deferred();
      const field = q('#laInstructionsText');
      await startWrite(field, 'A');
      unmount();
      await act(async () => calls[0].answer({ not: 'a state' }));
      await settle();
      expect(calls).toHaveLength(1);
    });

    it('a best-effort flush that gets no usable reply does not count the text as saved', async () => {
      await render();
      global.fetch.mockImplementation(() => reply({}, 500));
      await type(q('#laInstructionsText'), 'Short answers.');
      pagehide();
      await settle();
      global.fetch.mockImplementation(() => reply(state()));
      await act(async () => Simulate.blur(q('#laInstructionsText')));
      await settle();
      expect(actions().filter((a) => a === 'set_instructions')).toHaveLength(2);
    });
  });

  it('keeps what was typed into the edit field while an edit ran', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
    await render();
    await type(q('#laEdit'), 'make it shorter');
    let finish;
    global.fetch.mockImplementation(
      () =>
        new Promise((resolve) => {
          finish = () =>
            resolve({ ok: true, status: 200, json: () => state({ profile: { ...state().profile, text: '# A\nC' } }) });
        })
    );
    await act(async () => Simulate.keyDown(q('#laEdit'), { key: 'Enter' }));
    await type(q('#laEdit'), 'make it shorter, and warmer');
    await act(async () => finish());
    await flush();
    expect(q('#laEdit').value).toBe('make it shorter, and warmer');
  });

  it('gives the assistant on/off request a timeout', async () => {
    await render({ libraryAssistantEnabled: true });
    await check(q('#laAssistant'), false);
    expect(global.$.ajax).toHaveBeenCalledWith(expect.objectContaining({ url: '/api/profile', timeout: 20000 }));
  });

  it('does not send the edit on the Enter that confirms an IME composition', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
    await render();
    await type(q('#laEdit'), 'קצר יותר');
    await act(async () => Simulate.keyDown(q('#laEdit'), { key: 'Enter', keyCode: 229 }));
    await act(async () => Simulate.keyDown(q('#laEdit'), { key: 'Enter', nativeEvent: { isComposing: true } }));
    await flush();
    expect(actions()).not.toContain('edit_profile');
    await act(async () => Simulate.keyDown(q('#laEdit'), { key: 'Enter' }));
    await flush();
    expect(actions()).toContain('edit_profile');
  });

  it('keeps Changes not saved while Instructions are unsaved, even after another save succeeds', async () => {
    await render();
    await type(q('#laInstructionsText'), 'Short answers.');
    global.fetch.mockImplementation(() => reply({}, 500));
    await act(async () => Simulate.blur(q('#laInstructionsText')));
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    global.fetch.mockImplementation(() => reply(state()));
    await check(q('#laProfile'), false);
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    await act(async () => Simulate.blur(q('#laInstructionsText')));
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes saved');
  });

  it('sends every Instructions write with keepalive, so one running at unload is not cancelled', async () => {
    await render();
    const before = global.fetch.mock.calls.length;
    await type(q('#laInstructionsText'), 'Short answers.');
    await act(async () => Simulate.blur(q('#laInstructionsText')));
    await flush();
    expect(global.fetch.mock.calls[before][1].keepalive).toBe(true);
  });

  it('clears the edit field after an edit when it still holds what was sent', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
    await render();
    await type(q('#laEdit'), 'make it shorter');
    await act(async () => Simulate.keyDown(q('#laEdit'), { key: 'Enter' }));
    await flush();
    expect(actions()).toContain('edit_profile');
    expect(q('#laEdit').value).toBe('');
  });

  it('closes the Clear profile dialog on Escape even inside a wrapper that stops Escape from bubbling', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
    const wrapper = document.createElement('div');
    document.body.appendChild(wrapper);
    // What SettingsPage's wrapper does.
    ReactDOM.render(
      <div
        onKeyDown={(e) => {
          if (e.key === 'Escape') e.stopPropagation();
        }}
      >
        <LibraryAssistantSettings chatbot_user_token="tok" chatbot_api_base_url={BASE} libraryAssistantEnabled={true} />
      </div>,
      wrapper
    );
    await flush();
    container = wrapper;
    await act(async () => Simulate.click(byText('#profile button', 'Clear profile')));
    const cancel = byText('[role="alertdialog"] button', 'Cancel');
    expect(cancel).toBeTruthy();
    cancel.focus();
    await act(async () => {
      cancel.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    });
    expect(q('[role="alertdialog"]')).toBeNull();
    expect(actions()).not.toContain('clear_profile');
  });

  it('sends Instructions still waiting to save when the tab unmounts, as a normal write', async () => {
    await render();
    await type(q('#laInstructionsText'), 'Short answers.');
    const before = global.fetch.mock.calls.length;
    unmount();
    expect(global.fetch.mock.calls.length).toBe(before + 1);
    expect(sent(before)).toEqual({ userId: 'tok', action: 'set_instructions', text: 'Short answers.' });
    expect(global.fetch.mock.calls[before][1].keepalive).toBe(true);
  });

  it('sends Instructions still waiting to save on pagehide, once, with keepalive', async () => {
    await render();
    await type(q('#laInstructionsText'), 'Short answers.');
    const before = global.fetch.mock.calls.length;
    pagehide();
    pagehide();
    expect(actions().slice(before)).toEqual(['set_instructions']);
    expect(global.fetch.mock.calls[before][1].keepalive).toBe(true);
    unmount();
    expect(actions().slice(before)).toEqual(['set_instructions']);
  });

  it('sends nothing on unmount when the Instructions are already saved', async () => {
    await render();
    const before = global.fetch.mock.calls.length;
    unmount();
    expect(global.fetch.mock.calls.length).toBe(before);
  });

  it('stays busy until every running action has finished', async () => {
    await render();
    const finishers = [];
    global.fetch.mockImplementation(
      () => new Promise((resolve) => finishers.push(() => resolve({ ok: true, status: 200, json: () => state() })))
    );
    jest.useFakeTimers();
    await type(q('#laInstructionsText'), 'Short answers.');
    await check(q('#laProfile'), false);
    await act(async () => {
      jest.advanceTimersByTime(INSTRUCTIONS_SAVE_MS);
    });
    jest.useRealTimers();
    // Saves run one at a time: the second is sent only once the first has been answered. The switch stays
    // clickable and shows the reader's choice meanwhile (Penina, 2026-11-25).
    expect(finishers).toHaveLength(1);
    expect(q('#laProfile').disabled).toBe(false);
    expect(q('#laProfile').checked).toBe(false);
    expect(q('.laSaveStatus').textContent).toBe('Saving changes…');
    await act(async () => finishers[0]());
    await flush();
    expect(finishers).toHaveLength(2);
    expect(q('.laSaveStatus').textContent).toBe('Saving changes…');
    await act(async () => finishers[1]());
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes saved');
  });

  it('shows a switch flipped during a save as chosen, and the server value if its own save fails', async () => {
    await render();
    let finish;
    global.fetch.mockImplementation(() => new Promise((resolve) => (finish = resolve)));
    await check(q('#laProfile'), false);
    expect(q('#laProfile').checked).toBe(false);
    await act(async () => finish({ ok: false, status: 500, json: () => Promise.resolve({}) }));
    await flush();
    expect(q('#laProfile').checked).toBe(true);
  });

  it('keeps the assistant switch clickable while it saves, and sends a click made meanwhile afterwards', async () => {
    await render({ libraryAssistantEnabled: true });
    await check(q('#laAssistant'), false);
    expect(q('#laAssistant').disabled).toBe(false);
    await check(q('#laAssistant'), true);
    await check(q('#laAssistant'), false);
    expect(q('#laAssistant').checked).toBe(false);
    expect(global.$.post).toHaveBeenCalledTimes(1);
    await act(async () => global.$.post.mock.calls[0][2]({}));
    // The last choice (off) is what the server now has: nothing more to send.
    expect(global.$.post).toHaveBeenCalledTimes(1);
    // On is sent at once; off then on again while it saves: the last choice equals what is being saved.
    await check(q('#laAssistant'), true);
    await check(q('#laAssistant'), false);
    await check(q('#laAssistant'), true);
    expect(global.$.post).toHaveBeenCalledTimes(2);
    await act(async () => global.$.post.mock.calls[1][2]({}));
    expect(global.$.post).toHaveBeenCalledTimes(2);
    // Off chosen while on saves is sent once on is answered.
    await check(q('#laAssistant'), false);
    await check(q('#laAssistant'), true);
    await check(q('#laAssistant'), false);
    expect(global.$.post).toHaveBeenCalledTimes(3);
    await act(async () => global.$.post.mock.calls[2][2]({}));
    expect(global.$.post).toHaveBeenCalledTimes(3);
    expect(q('#laAssistant').checked).toBe(false);
  });

  it('tells the page the assistant was switched, once the server took it', async () => {
    const onAssistantChanged = jest.fn();
    await render({ onAssistantChanged });
    await check(q('#laAssistant'), false);
    expect(onAssistantChanged).not.toHaveBeenCalled();
    await act(async () => global.$.post.mock.calls[0][2]({}));
    expect(onAssistantChanged).toHaveBeenCalledWith(false);
  });

  it.each([
    ['a login page handed back with status 200', '<html>Log in</html>'],
    ['a 200 body with an error field', { error: 'nope' }],
  ])('treats %s as a failed assistant save', async (_name, body) => {
    const onAssistantChanged = jest.fn();
    await render({ onAssistantChanged });
    await check(q('#laAssistant'), false);
    await act(async () => global.$.post.mock.calls[0][2](body));
    expect(q('#libraryAssistantSetting').textContent).toContain('Could not save the setting. Try again.');
    expect(q('#laAssistant').checked).toBe(true);
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    expect(onAssistantChanged).not.toHaveBeenCalled();
  });

  describe('arriving with a hash', () => {
    let scrolled;
    beforeEach(() => {
      scrolled = [];
      Element.prototype.scrollIntoView = function () {
        scrolled.push(this.id);
      };
    });
    afterEach(() => {
      delete Element.prototype.scrollIntoView;
      window.location.hash = '';
    });

    it('scrolls to the Profile for #personalization set after the script loaded', async () => {
      window.location.hash = '#personalization';
      await render();
      expect(scrolled).toEqual(['profile']);
    });

    it('scrolls to the explanation for #about-personalization, and nowhere with no hash', async () => {
      window.location.hash = '#about-personalization';
      await render();
      expect(scrolled).toEqual(['about-personalization']);
      unmount();
      scrolled.length = 0;
      window.location.hash = '';
      await render();
      expect(scrolled).toEqual([]);
    });
  });

  describe('round 4 fixes', () => {
    const props = (over = {}) => ({
      chatbot_user_token: 'tok',
      chatbot_api_base_url: BASE,
      libraryAssistantEnabled: true,
      ...over,
    });
    const rerender = (over) =>
      act(async () => void ReactDOM.render(<LibraryAssistantSettings {...props(over)} />, container));

    it('follows the page setting when an assistant save finishes after the panel was remounted', async () => {
      await render();
      await check(q('#laAssistant'), false);
      const finish = global.$.post.mock.calls[0][2];
      unmount();
      await render(); // pageshow: a new panel, the page's setting is still the old one
      expect(q('#laAssistant').checked).toBe(true);
      await act(async () => finish({}));
      await rerender({ libraryAssistantEnabled: false });
      expect(q('#laAssistant').checked).toBe(false);
    });

    it('keeps its own optimistic value while its save is in flight', async () => {
      await render();
      await check(q('#laAssistant'), false);
      await rerender({ libraryAssistantEnabled: true });
      expect(q('#laAssistant').checked).toBe(false);
    });

    it('does not touch state when the assistant save fails after unmount', async () => {
      const spy = jest.spyOn(console, 'error').mockImplementation(() => {});
      const onAssistantChanged = jest.fn();
      await render({ onAssistantChanged });
      await check(q('#laAssistant'), false);
      const req = global.$.post.mock.results[0].value;
      unmount();
      await act(async () => req.failFn());
      expect(spy).not.toHaveBeenCalled();
      spy.mockRestore();
    });

    it('fails a write that gets no answer within the timeout, and the queue moves on', async () => {
      const calls = [];
      global.fetch.mockImplementation((url, init) => {
        const body = JSON.parse(init.body);
        if (body.action === 'get') return reply(state());
        return new Promise((resolve, reject) => {
          calls.push(body);
          init.signal.addEventListener('abort', () => reject(new Error('aborted')));
        });
      });
      await render();
      jest.useFakeTimers();
      await type(q('#laInstructionsText'), 'A');
      await act(async () => Simulate.blur(q('#laInstructionsText')));
      await check(q('#laProfile'), false);
      expect(calls).toHaveLength(1);
      await act(async () => {
        jest.advanceTimersByTime(MUTATION_TIMEOUT_MS);
      });
      await act(async () => {
        await Promise.resolve();
      });
      // the next queued write was sent once the first failed
      expect(calls).toHaveLength(2);
      expect(calls[1].action).not.toBe('set_instructions');
      await act(async () => {
        jest.advanceTimersByTime(MUTATION_TIMEOUT_MS);
      });
      await act(async () => {
        await Promise.resolve();
      });
      expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    });

    describe('hash and tab activation', () => {
      let scrolled;
      beforeEach(() => {
        scrolled = [];
        Element.prototype.scrollIntoView = function () {
          scrolled.push(this.id);
        };
      });
      afterEach(() => {
        delete Element.prototype.scrollIntoView;
        window.location.hash = '';
      });

      it('scrolls when the tab becomes active, not when it mounts hidden', async () => {
        await render({ active: false });
        window.location.hash = '#personalization';
        await rerender({ active: false });
        expect(scrolled).toEqual([]);
        await rerender({ active: true });
        expect(scrolled).toEqual(['profile']);
        await rerender({ active: true });
        expect(scrolled).toEqual(['profile']);
      });

      it('processes the hash again on a later activation', async () => {
        await render({ active: true });
        window.location.hash = '#about-personalization';
        await rerender({ active: false });
        await rerender({ active: true });
        expect(scrolled).toEqual(['about-personalization']);
      });
    });

    it('closes the Clear profile dialog when the tab becomes inactive', async () => {
      global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
      await render({ active: true });
      await act(async () => Simulate.click(byText('#profile button', 'Clear profile')));
      expect(q('[role="alertdialog"]')).not.toBeNull();
      await rerender({ active: false });
      expect(q('[role="alertdialog"]')).toBeNull();
    });
  });

  it('marks an edit to the untitled first section as Just updated', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: 'Intro\n# A\nOne' } })));
    await render();
    global.fetch.mockImplementation(() =>
      reply({
        ...state({ profile: { ...state().profile, text: 'Intro, edited\n# A\nOne' } }),
        edit: { status: 'applied' },
      })
    );
    await type(q('#laEdit'), 'Change intro');
    await act(async () => Simulate.click(byText('button', 'Update profile')));
    await flush();
    const items = [...container.querySelectorAll('.laProfileItem')];
    expect(items[0].textContent).toContain('Just updated');
    expect(items[1].textContent).not.toContain('Just updated');
  });

  it('renders a section as one <p> per paragraph, keeping single line breaks, as text', async () => {
    global.fetch.mockImplementation(() =>
      reply(state({ profile: { ...state().profile, text: '# A\nOne\nTwo <b>x</b>\n\nThree\n# B\nFour' } }))
    );
    await render();
    const items = [...container.querySelectorAll('.laProfileItem')];
    const paras = [...items[0].querySelectorAll('p.laProfileBody')];
    expect(paras.map((p) => p.textContent)).toEqual(['One\nTwo <b>x</b>', 'Three']);
    expect(items[0].querySelector('b')).toBeNull();
    expect(items[1].querySelectorAll('p.laProfileBody')).toHaveLength(1);
  });

  it('marks a section Just updated when only its line breaks or paragraphs change', async () => {
    global.fetch.mockImplementation(() =>
      reply(state({ profile: { ...state().profile, text: '# A\nOne\nTwo\n# B\nx' } }))
    );
    await render();
    global.fetch.mockImplementation(() =>
      reply({
        ...state({ profile: { ...state().profile, text: '# A\nOne\n\nTwo\n# B\nx' } }),
        edit: { status: 'applied' },
      })
    );
    await type(q('#laEdit'), 'Split it');
    await act(async () => Simulate.click(byText('button', 'Update profile')));
    await flush();
    const items = [...container.querySelectorAll('.laProfileItem')];
    expect(items[0].textContent).toContain('Just updated');
    expect(items[0].querySelectorAll('p.laProfileBody')).toHaveLength(2);
    expect(items[1].textContent).not.toContain('Just updated');
  });

  describe('header while typing Instructions', () => {
    it('is empty from the first keystroke until the save starts, then saves', async () => {
      let finish;
      await render();
      global.fetch.mockImplementation(
        () => new Promise((resolve) => (finish = () => resolve({ ok: true, status: 200, json: () => state() })))
      );
      jest.useFakeTimers();
      await type(q('#laInstructionsText'), 'A');
      expect(q('.laSaveStatus').textContent).toBe('');
      await type(q('#laInstructionsText'), 'Answer in English.');
      expect(q('.laSaveStatus').textContent).toBe('');
      await act(async () => {
        jest.advanceTimersByTime(INSTRUCTIONS_SAVE_MS);
      });
      expect(q('.laSaveStatus').textContent).toBe('Saving changes…');
      jest.useRealTimers();
      await act(async () => {
        finish();
      });
      await flush();
      expect(q('.laSaveStatus').textContent).toBe('Changes saved');
    });

    it('says Changes not saved only while the text is over the limit, then nothing again', async () => {
      await render();
      await type(q('#laInstructionsText'), 'x'.repeat(MAX_TEXT + 1));
      expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
      expect(q('.laSaveStatus').className).toContain('laSaveStatusFail');
      await type(q('#laInstructionsText'), 'x'.repeat(MAX_TEXT));
      expect(q('.laSaveStatus').textContent).toBe('');
      expect(q('.laSaveStatus').className).not.toContain('laSaveStatusFail');
    });
  });

  describe('Profile refresh', () => {
    const props = (over = {}) => ({
      chatbot_user_token: 'tok',
      chatbot_api_base_url: BASE,
      libraryAssistantEnabled: true,
      ...over,
    });
    const rerender = (over) =>
      act(async () => void ReactDOM.render(<LibraryAssistantSettings {...props(over)} />, container));
    const withProfile = (text, updatedAt, over = {}) =>
      state({ profile: { ...state().profile, text, updatedAt, ...over } });
    const OLD = withProfile('# Old\nOld text', '2026-01-01T00:00:00Z');
    const NEW = withProfile('# New\nNew text', '2026-01-01T00:01:00Z');
    const messageSent = () => act(async () => void document.dispatchEvent(new CustomEvent('chatbot:message_sent')));
    const advance = (ms) =>
      act(async () => {
        jest.advanceTimersByTime(ms);
        for (let i = 0; i < 5; i++) await Promise.resolve();
      });
    const gets = () => actions().filter((a) => a === 'get').length;
    // Mounted on real timers; fake timers start after the first load.
    const open = async (first = OLD, over = {}) => {
      global.fetch.mockImplementation(() => reply(first));
      await render(over);
      jest.useFakeTimers();
    };

    it('waits 5s after a reply, fetches, shows the new Profile, then stops', async () => {
      await open();
      global.fetch.mockImplementation(() => reply(NEW));
      await messageSent();
      await advance(4999);
      expect(gets()).toBe(1);
      await advance(1);
      expect(gets()).toBe(2);
      expect(q('#profile').textContent).toContain('New text');
      await advance(60000);
      expect(gets()).toBe(2);
    });

    it('checks at 5, 15, 30 and 60s when the Profile never changes, then stops', async () => {
      await open();
      await messageSent();
      await advance(60000);
      expect(gets()).toBe(5);
      await advance(120000);
      expect(gets()).toBe(5);
    });

    it('keeps a pending typed edit, and takes the server text when nothing is pending', async () => {
      const newer = state({
        instructions: { text: 'server text', enabled: true, updatedAt: null },
        profile: NEW.profile,
      });
      await open();
      global.fetch.mockImplementation(() => reply(newer));
      await type(q('#laInstructionsText'), 'typing');
      await messageSent();
      await advance(5000);
      expect(q('#laInstructionsText').value).toBe('typing');
      expect(q('#profile').textContent).toContain('New text');
      await type(q('#laInstructionsText'), '');
      await advance(INSTRUCTIONS_SAVE_MS);
      await messageSent();
      await advance(5000);
      expect(q('#laInstructionsText').value).toBe('server text');
    });

    it('does not apply a refresh that comes back while a write is out', async () => {
      await open();
      const calls = [];
      global.fetch.mockImplementation((url, init) => {
        const body = JSON.parse(init.body);
        return new Promise((resolve) =>
          calls.push({ body, answer: (st) => resolve({ ok: true, status: 200, json: () => st }) })
        );
      });
      await messageSent();
      await advance(5000);
      const refreshCall = calls.find((c) => c.body.action === 'get');
      await check(q('#laProfile'), false);
      await advance(0);
      await act(async () => refreshCall.answer(NEW));
      expect(q('#profile').textContent).not.toContain('New text');
    });

    it('sends nothing after unmount and logs no warning', async () => {
      const spy = jest.spyOn(console, 'error').mockImplementation(() => {});
      await open();
      await messageSent();
      unmount();
      await advance(120000);
      expect(gets()).toBe(1);
      expect(spy).not.toHaveBeenCalled();
      spy.mockRestore();
    });

    it('does nothing when the tab is inactive or the Profile is off, and refreshes once on activation', async () => {
      await open(OLD, { active: false });
      await messageSent();
      await advance(120000);
      expect(gets()).toBe(1);
      await rerender({ active: true });
      expect(gets()).toBe(2);
      await rerender({ active: true });
      expect(gets()).toBe(2);
      unmount();
      jest.useRealTimers();
      global.fetch.mockClear();
      await open(withProfile('', null, { enabled: false }));
      await messageSent();
      await advance(120000);
      expect(gets()).toBe(1);
    });

    it('shows no error and keeps buttons enabled when a refresh fails', async () => {
      global.fetch.mockImplementation(() => reply(OLD));
      await render();
      const buttons = () => [...container.querySelectorAll('button')].map((b) => b.disabled);
      const before = buttons();
      jest.useFakeTimers();
      global.fetch.mockImplementation(() => Promise.reject(new Error('offline')));
      await messageSent();
      await advance(5000);
      expect(gets()).toBe(2);
      expect(q('[role="alert"]')).toBeNull();
      expect(buttons()).toEqual(before);
    });
  });

  it('does not update state after unmount', async () => {
    let finish;
    global.fetch.mockImplementation(() => new Promise((resolve) => (finish = resolve)));
    const spy = jest.spyOn(console, 'error').mockImplementation(() => {});
    await mount();
    unmount();
    await act(async () => finish({ ok: true, status: 200, json: () => state() }));
    expect(spy).not.toHaveBeenCalled();
    spy.mockRestore();
  });
});
