/* Testing done using Jest */
// The Library Assistant tab of Settings: Personalized answers (Profile, Instructions) read and written over HTTP
// with the user's token. Switches save on their own; Instructions save on Update or Clear.
// No React testing library here: react-dom/test-utils only.
import React from 'react';
import ReactDOM from 'react-dom';
import { act, Simulate } from 'react-dom/test-utils';
import Sefaria from '../sefaria/sefaria';
import LibraryAssistantSettings, {
  changedSectionIndex,
  LOAD_TIMEOUT_MS,
  MUTATION_TIMEOUT_MS,
  parseSections,
  PROFILE_HEIGHT_KEY,
} from '../LibraryAssistantSettings';

// Keyed strings resolve from the real English file, as in an English interface.
jest.mock('../sefaria/sefaria', () => {
  const en = jest.requireActual('../sefaria/i18n/interface/en.json');
  return {
    __esModule: true,
    // A key missing from en.json reads as its ID, as on the site; the button-name test catches one.
    default: {
      interfaceLang: 'english',
      _: (k) => k,
      _keyedString: (id) => en[id] ?? id,
      _v: (text) => text.en,
      _i18nInterfaceStrings: { en },
    },
  };
});
// The component imports the page's jQuery; tests hand it the `global.$` each test sets up.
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
  profile: { text: '', sections: [], enabled: true, updatedAt: null, updatedBy: null, revision: 0 },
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
// The Instructions card's buttons.
const update = () => act(async () => Simulate.click(q('#laInstructionsUpdate')));
const clear = () => act(async () => Simulate.click(q('#laInstructionsClear')));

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

const fs = require('fs');
const path = require('path');

describe('before the first read has answered', () => {
  let finish;
  const pendingRead = () => {
    global.fetch.mockImplementation(() => new Promise((resolve) => (finish = resolve)));
  };
  const answer = (body, status = 200) =>
    act(async () => {
      finish({ ok: status < 400, status, json: () => Promise.resolve(body) });
    });

  it('shows the Profile and Instructions cards at once, with their titles and a loading status', async () => {
    pendingRead();
    await render();
    expect(q('#profile').textContent).toContain('Profile');
    expect(q('#profile').textContent).toContain('This information is gathered by the assistant from your questions.');
    expect(q('#instructions').textContent).toContain('Your instructions');
    expect(q('#profile').getAttribute('aria-busy')).toBe('true');
    expect(q('#instructions').getAttribute('aria-busy')).toBe('true');
    const status = [...container.querySelectorAll('[role="status"]')].find((e) => e.textContent === 'Loading…');
    expect(status).toBeTruthy();
    // Placeholders stand where the data will be; no switch, field or button works yet.
    expect(container.querySelectorAll('.laSkeletonLine').length).toBeGreaterThan(0);
    expect(q('#laProfile')).toBeNull();
    expect(q('#laInstructionsText')).toBeNull();
    expect(q('#profile button')).toBeNull();
  });

  it('keeps the Profile card first, so #personalization lands on it', async () => {
    pendingRead();
    await render();
    const cards = [...container.querySelectorAll('section.laCard')].map((e) => e.id).filter(Boolean);
    expect(cards.indexOf('profile')).toBeLessThan(cards.indexOf('instructions'));
    expect(q('#personalization')).toBeTruthy();
  });

  it('scrolls to the Profile for #personalization before the data has arrived', async () => {
    const scrolled = [];
    Element.prototype.scrollIntoView = function () {
      scrolled.push(this.id);
    };
    window.location.hash = '#personalization';
    try {
      pendingRead();
      await render();
      expect(scrolled).toEqual(['profile']);
    } finally {
      delete Element.prototype.scrollIntoView;
      window.location.hash = '';
    }
  });

  it('replaces the placeholders with the cards when the data arrives, and the loading status goes', async () => {
    pendingRead();
    await render();
    await answer(state({ profile: { ...state().profile, text: '# A\nB' } }));
    expect(container.querySelector('.laSkeletonLine')).toBeNull();
    expect(q('#profile').getAttribute('aria-busy')).toBeNull();
    expect(q('#laProfile')).toBeTruthy();
    expect(q('.laProfileHeading').textContent).toBe('A');
    // The Profile is in English even in the Hebrew interface: each section takes its own direction.
    expect(q('.laProfileItem').getAttribute('dir')).toBe('auto');
    expect([...container.querySelectorAll('[role="status"]')].some((e) => e.textContent === 'Loading…')).toBe(false);
  });

  it('gives the placeholder the height the Profile card last had on this device', async () => {
    window.localStorage.removeItem(PROFILE_HEIGHT_KEY);
    const rect = jest.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({ height: 412.4 });
    try {
      pendingRead();
      await render();
      expect(q('#profile').style.minHeight).toBe(''); // nothing remembered, and a placeholder is never measured
      await answer(state({ profile: { ...state().profile, text: '# A\nB' } }));
      expect(window.localStorage.getItem(PROFILE_HEIGHT_KEY)).toBe('412');
      expect(q('#profile').style.minHeight).toBe('');
    } finally {
      rect.mockRestore();
    }
    ReactDOM.unmountComponentAtNode(container);
    pendingRead();
    await render();
    expect(q('#profile').style.minHeight).toBe('412px');
    window.localStorage.removeItem(PROFILE_HEIGHT_KEY);
  });

  it('stops the placeholder animation for people who ask for reduced motion', () => {
    const css = fs.readFileSync(
      path.join(path.dirname(require.resolve('../LibraryAssistantSettings')), '../css/s2.css'),
      'utf8'
    );
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{[^}]*\.laSkeletonLine[^}]*animation: none/);
  });
});

describe('a server without personalization', () => {
  const noEndpoint = () => global.fetch.mockImplementation(() => reply({ detail: 'Not Found' }, 404));

  it('shows only the assistant switch: no Personalized answers section, no error, no retry', async () => {
    noEndpoint();
    await render();
    expect(q('#libraryAssistantSetting')).toBeTruthy();
    expect(q('#laAssistant').checked).toBe(true);
    expect(q('#personalization')).toBeNull();
    expect(q('#profile')).toBeNull();
    expect(q('#instructions')).toBeNull();
    expect(container.textContent).not.toContain('Personalized Answers');
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(byText('button', 'Try again')).toBeUndefined();
    expect(q('.laSaveStatus').textContent).toBe('');
  });

  it('keeps the assistant switch working, and says nothing about personalized answers when it is off', async () => {
    noEndpoint();
    await render();
    await check(q('#laAssistant'), false);
    expect(global.$.post).toHaveBeenCalledTimes(1);
    await act(async () => global.$.post.mock.calls[0][2]({}));
    expect(q('.laSaveStatus').textContent).toBe('Changes saved');
    expect(q('#libraryAssistantSetting').textContent).not.toContain('personalized answers');
  });

  it('is not what a 500, a 401 or an unreachable server looks like: those keep the error and Try again', async () => {
    for (const status of [500, 401]) {
      global.fetch.mockImplementation(() => reply({}, status));
      await render();
      expect(q('#personalization')).toBeTruthy();
      expect(q('[role="alert"]')).toBeTruthy();
      expect(byText('button', 'Try again')).toBeTruthy();
      unmount();
    }
    global.fetch.mockImplementation(() => Promise.reject(new Error('offline')));
    await render();
    expect(q('[role="alert"]').textContent).toBe('Could not reach the Library Assistant. Try again.');
    expect(byText('button', 'Try again')).toBeTruthy();
  });
});

describe('what the tab shows without a token or an API base', () => {
  it('with the assistant just turned on (no token yet): says the settings come next time, and asks nothing', async () => {
    await render({ chatbot_user_token: undefined });
    expect(q('#personalization').textContent).toContain(
      'Your personalized answers settings will show here the next time you open this page.'
    );
    expect(q('#profile')).toBeNull();
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it('with the assistant off and no token: no section, and the note under the switch', async () => {
    await render({ chatbot_user_token: undefined, libraryAssistantEnabled: false });
    expect(q('#personalization')).toBeNull();
    expect(q('#libraryAssistantSetting .laHint').textContent).toBe(
      'Turn on the Library Assistant to activate personalized answers.'
    );
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it('with no API base: no section, no call, no note', async () => {
    await render({ chatbot_api_base_url: undefined });
    expect(q('#personalization')).toBeNull();
    expect(q('#libraryAssistantSetting .laHint')).toBeNull();
    expect(global.fetch).not.toHaveBeenCalled();
  });
});

describe('LibraryAssistantSettings', () => {
  it('shows the page title and nothing in the save status before a change', async () => {
    await render();
    expect(q('h1').textContent).toBe('Library Assistant Settings');
    expect(q('.laSaveStatus').textContent).toBe('');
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

  it.each([
    ['la', 'by the assistant'],
    ['you_la', 'by the assistant, at your request'],
    ['you', 'by you'],
  ])('says who last changed the Profile (%s)', async (updatedBy, words) => {
    global.fetch.mockImplementation(() =>
      reply(state({ profile: { ...state().profile, text: '# A\nB', updatedAt: '2026-01-01T10:00:00Z', updatedBy } }))
    );
    await render();
    const line = q('#profile .laMeta').textContent;
    expect(line.startsWith('Last updated ')).toBe(true);
    expect(line.endsWith(' ' + words)).toBe(true);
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

  it('saves Instructions on Update, and says so in the header', async () => {
    let finish;
    await render();
    global.fetch.mockImplementation(
      () => new Promise((resolve) => (finish = () => resolve({ ok: true, status: 200, json: () => state() })))
    );
    await type(q('#laInstructionsText'), 'Answer in English.');
    expect(global.fetch).toHaveBeenCalledTimes(1);
    await update();
    expect(sent(1)).toEqual({ userId: 'tok', action: 'set_instructions', text: 'Answer in English.' });
    expect(q('.laSaveStatus').textContent).toBe('Saving changes…');
    await act(async () => {
      finish();
    });
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes saved');
  });

  it('Clear sends empty Instructions and empties the field', async () => {
    global.fetch.mockImplementation(() =>
      reply(state({ instructions: { text: 'Short answers.', enabled: true, updatedAt: null } }))
    );
    await render();
    expect(q('#laInstructionsText').value).toBe('Short answers.');
    global.fetch.mockImplementation(() => reply(state()));
    await clear();
    await flush();
    expect(sent(1)).toEqual({ userId: 'tok', action: 'set_instructions', text: '' });
    expect(q('#laInstructionsText').value).toBe('');
    expect(q('.laSaveStatus').textContent).toBe('Changes saved');
    expect(q('#laInstructionsClear').disabled).toBe(true);
  });

  it('Clear only empties the field when the server holds no Instructions', async () => {
    await render();
    await type(q('#laInstructionsText'), 'never sent');
    await clear();
    await flush();
    expect(q('#laInstructionsText').value).toBe('');
    expect(actions()).not.toContain('set_instructions');
    expect(q('.laSaveStatus').textContent).toBe('');
  });

  it('names Update and Clear with the translated Save and Clear, in English and Hebrew', async () => {
    const he = jest.requireActual('../sefaria/i18n/interface/he.json');
    const en = jest.requireActual('../sefaria/i18n/interface/en.json');
    await render();
    expect(q('#laInstructionsUpdate').textContent).toBe('Save');
    expect(q('#laInstructionsClear').textContent).toBe('Clear');
    expect([en['common.save'], en['common.clear']]).toEqual(['Save', 'Clear']);
    expect([he['common.save'], he['common.clear']]).toEqual(['שמירה', 'נקה']);
  });

  it('names the buttons with the Instructions keys once Weblate delivers them', async () => {
    const strings = Sefaria._i18nInterfaceStrings.en;
    strings['assistant_settings.instructions.update.button'] = 'Update instructions';
    strings['assistant_settings.instructions.clear.button'] = 'Clear instructions';
    try {
      await render();
      expect(q('#laInstructionsUpdate').textContent).toBe('Update instructions');
      expect(q('#laInstructionsClear').textContent).toBe('Clear instructions');
    } finally {
      delete strings['assistant_settings.instructions.update.button'];
      delete strings['assistant_settings.instructions.clear.button'];
    }
  });

  it('asks before leaving the page while the Instructions hold text not sent, and not once Update sent it', async () => {
    await render();
    const leave = () => {
      const e = new Event('beforeunload', { cancelable: true });
      window.dispatchEvent(e);
      return e.defaultPrevented;
    };
    expect(leave()).toBe(false);
    await type(q('#laInstructionsText'), 'Short answers.');
    expect(leave()).toBe(true);
    await update();
    await flush();
    expect(leave()).toBe(false);
    await type(q('#laInstructionsText'), 'x'.repeat(301));
    expect(leave()).toBe(true);
    await type(q('#laInstructionsText'), 'Short answers.');
    expect(leave()).toBe(false);
  });

  it('asks again before leaving when the Update failed', async () => {
    await render();
    await type(q('#laInstructionsText'), 'Short answers.');
    global.fetch.mockImplementation(() => reply({}, 500));
    await update();
    await flush();
    const e = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(e);
    expect(e.defaultPrevented).toBe(true);
  });

  it('Update is off until the text differs from what was saved, Clear until there is text', async () => {
    global.fetch.mockImplementation(() =>
      reply(state({ instructions: { text: 'A', enabled: true, updatedAt: null } }))
    );
    await render();
    expect(q('#laInstructionsUpdate').disabled).toBe(true);
    expect(q('#laInstructionsClear').disabled).toBe(false);
    await type(q('#laInstructionsText'), 'AB');
    expect(q('#laInstructionsUpdate').disabled).toBe(false);
    await type(q('#laInstructionsText'), 'A');
    expect(q('#laInstructionsUpdate').disabled).toBe(true);
    await update();
    expect(actions()).not.toContain('set_instructions');
  });

  it('says Changes not saved when a save fails', async () => {
    await render();
    global.fetch.mockImplementation(() => reply({}, 500));
    await check(q('#laProfile'), false);
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    expect(q('.laSaveStatus').className).toContain('laSaveStatusFail');
  });

  it('does not save Instructions by itself, and sends one save on a double click of Update', async () => {
    await render();
    jest.useFakeTimers();
    await type(q('#laInstructionsText'), 'Short answers.');
    await act(async () => Simulate.blur(q('#laInstructionsText')));
    await act(async () => {
      jest.advanceTimersByTime(60000);
    });
    jest.useRealTimers();
    expect(actions()).not.toContain('set_instructions');
    await update();
    await update();
    await flush();
    expect(actions().filter((a) => a === 'set_instructions')).toHaveLength(1);
  });

  it('counts characters and does not save over 300', async () => {
    await render();
    await type(q('#laInstructionsText'), 'x'.repeat(301));
    expect(q('#instructions .laCount [aria-hidden="true"]').textContent).toBe('301 / 300');
    expect(q('#instructions .laCount .sr-only').textContent).toBe('301 of 300 characters');
    expect(q('#instructions').textContent).toContain('Keep it to 300 characters.');
    expect(q('#laInstructionsUpdate').disabled).toBe(true);
    await update();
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
    const weblate = jest.requireActual('../sefaria/i18n/interface/en.json')[
      'assistant_settings.personalized.learn_more.url'
    ];
    expect(weblate.startsWith('https://help.sefaria.org/')).toBe(true);
    expect(link.getAttribute('href')).toBe(weblate);
    expect(link.getAttribute('target')).toBe('_blank');
    expect(link.getAttribute('rel')).toContain('noopener');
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

  it('does not say Changes saved for a refused edit', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
    await render();
    global.fetch.mockImplementation(() =>
      reply({
        ...state({ profile: { ...state().profile, text: '# A\nB' } }),
        edit: { status: 'refused', reason: 'no' },
      })
    );
    await type(q('#laEdit'), 'Only Ramban');
    await act(async () => Simulate.click(byText('button', 'Update profile')));
    await flush();
    expect(q('#profile').textContent).toContain('The assistant couldn’t make that change.');
    expect(q('.laSaveStatus').textContent).toBe('');
  });

  it('says what a too-long reply means even when the server leaves out the limit', async () => {
    await render();
    global.fetch.mockImplementation(() => reply({ error: 'too_long' }, 400));
    await check(q('#laProfile'), false);
    await flush();
    expect(q('[role="alert"]').textContent).not.toContain('undefined');
    expect(q('[role="alert"]').textContent).toContain('300');
  });

  it('reads the character count with its field instead of announcing every keystroke', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
    await render();
    expect(container.querySelector('.laCount[aria-live]')).toBeNull();
    for (const id of ['laInstructionsText', 'laEdit']) {
      const described = q('#' + id)
        .getAttribute('aria-describedby')
        .split(' ');
      const count = described.map((d) => document.getElementById(d)).find((e) => e && e.closest('.laCount'));
      expect(count.textContent).toMatch(/0.*300/);
    }
  });

  it('measures the Profile card when its content changes, not on every keystroke', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
    const rect = jest.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({ height: 300 });
    try {
      await render();
      const before = rect.mock.calls.length;
      await type(q('#laEdit'), 'a');
      await type(q('#laEdit'), 'ab');
      await type(q('#laInstructionsText'), 'x');
      expect(rect.mock.calls.length).toBe(before);
    } finally {
      rect.mockRestore();
    }
  });

  it('sends an edit once on a double click', async () => {
    global.fetch.mockImplementation(() => reply(state({ profile: { ...state().profile, text: '# A\nB' } })));
    await render();
    global.fetch.mockImplementation(() => new Promise(() => {}));
    await type(q('#laEdit'), 'Add C');
    await act(async () => {
      Simulate.click(byText('button', 'Update profile'));
      Simulate.click(byText('button', 'Update profile'));
    });
    expect(actions().filter((a) => a === 'edit_profile')).toHaveLength(1);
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

  it('with the assistant off: the note under its switch, the area grayed and inert, its switches off', async () => {
    await render();
    await check(q('#laAssistant'), false);
    expect(q('#libraryAssistantSetting .laHint').textContent).toBe(
      'Turn on the Library Assistant to activate personalized answers.'
    );
    expect(q('#personalization').className).toContain('laGroupOff');
    expect(q('#personalization').getAttribute('inert')).toBe('true');
    expect(q('#laProfile').checked).toBe(false);
    expect(q('#laProfile').disabled).toBe(true);
    expect(q('#laInstructionsText').disabled).toBe(true);
  });

  it('turning Instructions off locks the field, and turning it on opens it again', async () => {
    await render();
    expect(q('#laInstructionsText').disabled).toBe(false);
    // The server answers a toggle with the new State.
    global.fetch.mockImplementation(() => reply(state({ instructions: { ...state().instructions, enabled: false } })));
    await check(q('#laInstructions'), false);
    await flush();
    expect(q('#laInstructionsText').disabled).toBe(true);
    expect(q('#laInstructionsUpdate').disabled).toBe(true);
    expect(q('#laInstructionsClear').disabled).toBe(true);
    global.fetch.mockImplementation(() => reply(state()));
    await check(q('#laInstructions'), true);
    await flush();
    expect(q('#laInstructionsText').disabled).toBe(false);
  });

  it('retries an Instructions save that failed on the next Update', async () => {
    await render();
    await type(q('#laInstructionsText'), 'Short answers.');
    global.fetch.mockImplementation(() => reply({}, 500));
    await update();
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    global.fetch.mockImplementation(() => reply(state()));
    await update();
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
      await update();
      await settle();
      expect(calls.map((c) => c.body.text)).toEqual(['A']);
      await type(field, '');
      await update();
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
      await update();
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
      await update();
      await settle();
    };

    it('an Update queued behind a running write still goes after unmount, with keepalive', async () => {
      await render();
      const calls = deferred();
      const field = q('#laInstructionsText');
      await startWrite(field, 'A');
      await type(field, 'AB');
      await update();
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

    it('text typed after the last Update is not sent on unmount or pagehide', async () => {
      await render();
      const calls = deferred();
      const field = q('#laInstructionsText');
      await startWrite(field, 'A');
      await type(field, 'AB');
      pagehide();
      unmount();
      await act(async () => calls[0].answer(text('A')));
      await settle();
      expect(calls.map((c) => c.body.text)).toEqual(['A']);
    });

    it('a write that fails after unmount does not throw, and nothing is resent', async () => {
      await render();
      const calls = deferred();
      const field = q('#laInstructionsText');
      await startWrite(field, 'A');
      unmount();
      await act(async () => calls[0].answer({ not: 'a state' }));
      await settle();
      expect(calls).toHaveLength(1);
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
    await update();
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    global.fetch.mockImplementation(() => reply(state()));
    await check(q('#laProfile'), false);
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    await update();
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes saved');
  });

  it('drops Changes not saved once the Instructions are back to the saved text', async () => {
    await render();
    global.fetch.mockImplementation(() => reply({}, 500));
    await type(q('#laInstructionsText'), 'Short answers.');
    await update();
    await flush();
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    await type(q('#laInstructionsText'), '');
    expect(q('.laSaveStatus').textContent).toBe('');
    expect(actions().filter((a) => a === 'set_instructions')).toHaveLength(1);
  });

  it('does not claim Changes saved when Update is clicked with nothing changed', async () => {
    await render();
    await update();
    await flush();
    expect(actions()).not.toContain('set_instructions');
    expect(q('.laSaveStatus').textContent).toBe('');
  });

  it('sends every Instructions write with keepalive, so one running at unload is not cancelled', async () => {
    await render();
    const before = global.fetch.mock.calls.length;
    await type(q('#laInstructionsText'), 'Short answers.');
    await update();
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

  it('does not send Instructions that were typed without Update on pagehide or unmount', async () => {
    await render();
    await type(q('#laInstructionsText'), 'Short answers.');
    const before = global.fetch.mock.calls.length;
    pagehide();
    unmount();
    expect(global.fetch.mock.calls.length).toBe(before);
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
    await type(q('#laInstructionsText'), 'Short answers.');
    await check(q('#laProfile'), false);
    await update();
    // Saves run one at a time: the second is sent only once the first has been answered. The switch stays
    // clickable and shows the reader's choice meanwhile.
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

  describe('timeouts and tab switches', () => {
    const props = (over = {}) => ({
      chatbot_user_token: 'tok',
      chatbot_api_base_url: BASE,
      libraryAssistantEnabled: true,
      ...over,
    });
    const rerender = (over) =>
      act(async () => void ReactDOM.render(<LibraryAssistantSettings {...props(over)} />, container));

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
      await update();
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
    it('is empty from the first keystroke until Update, then saves', async () => {
      let finish;
      await render();
      global.fetch.mockImplementation(
        () => new Promise((resolve) => (finish = () => resolve({ ok: true, status: 200, json: () => state() })))
      );
      await type(q('#laInstructionsText'), 'A');
      expect(q('.laSaveStatus').textContent).toBe('');
      await type(q('#laInstructionsText'), 'Answer in English.');
      expect(q('.laSaveStatus').textContent).toBe('');
      await update();
      expect(q('.laSaveStatus').textContent).toBe('Saving changes…');
      await act(async () => {
        finish();
      });
      await flush();
      expect(q('.laSaveStatus').textContent).toBe('Changes saved');
    });

    it('keeps saying Saving changes… while typing during another save', async () => {
      let finish;
      await render();
      global.fetch.mockImplementation(
        () => new Promise((resolve) => (finish = () => resolve({ ok: true, status: 200, json: () => state() })))
      );
      await check(q('#laProfile'), false);
      expect(q('.laSaveStatus').textContent).toBe('Saving changes…');
      await type(q('#laInstructionsText'), 'Answer in English.');
      expect(q('.laSaveStatus').textContent).toBe('Saving changes…');
      await act(async () => finish());
      await flush();
      // Typed and not yet saved: "Changes saved" is held back.
      expect(q('.laSaveStatus').textContent).toBe('');
    });

    it('says Changes not saved for a failed save even while typing, with the matching style', async () => {
      await render();
      global.fetch.mockImplementation(() => reply({}, 500));
      await check(q('#laProfile'), false);
      await flush();
      await type(q('#laInstructionsText'), 'Answer in English.');
      expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
      expect(q('.laSaveStatus').className).toContain('laSaveStatusFail');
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

    // Instructions are sent only by Update: typed text not sent is kept; once the field is back to the saved text
    // (here '') nothing is pending, so a refresh brings the text changed elsewhere.
    it('keeps text typed but not sent by Update, and takes the server text once the field is back to the saved text', async () => {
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

    it('does not apply a refresh that a write started and finished under', async () => {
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
      const toggleCall = calls.find((c) => c.body.action === 'toggle');
      // The write is answered first (nothing is outstanding any more), then the older read arrives.
      await act(async () =>
        toggleCall.answer(withProfile('# Old\nOld text', '2026-01-01T00:00:00Z', { enabled: false }))
      );
      await advance(0);
      await act(async () => refreshCall.answer(OLD));
      await advance(0);
      expect(q('#laProfile').checked).toBe(false);
    });

    it('applies only the newer of two overlapping refreshes', async () => {
      await open();
      const calls = [];
      global.fetch.mockImplementation(
        () => new Promise((resolve) => calls.push((st) => resolve({ ok: true, status: 200, json: () => st })))
      );
      await act(async () => void document.dispatchEvent(new Event('visibilitychange')));
      await rerender({ active: false });
      await rerender({ active: true });
      expect(calls).toHaveLength(2);
      await act(async () => calls[1](NEW));
      await advance(0);
      await act(async () => calls[0](OLD));
      await advance(0);
      expect(q('#profile').textContent).toContain('New text');
    });

    it('takes Instructions changed elsewhere once an Update has been answered', async () => {
      await open();
      await type(q('#laInstructionsText'), 'typed');
      await update();
      await advance(0);
      expect(sent(global.fetch.mock.calls.length - 1)).toMatchObject({ action: 'set_instructions', text: 'typed' });
      global.fetch.mockImplementation(() =>
        reply(state({ instructions: { text: 'from elsewhere', enabled: true, updatedAt: null }, profile: NEW.profile }))
      );
      await messageSent();
      await advance(5000);
      expect(q('#laInstructionsText').value).toBe('from elsewhere');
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
