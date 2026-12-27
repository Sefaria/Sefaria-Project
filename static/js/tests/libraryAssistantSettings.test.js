/* Testing done using Jest */
// The Library Assistant tab of Settings: the assistant's own on/off switch and the header's save status.
// No React testing library here: react-dom/test-utils only.
import React from 'react';
import ReactDOM from 'react-dom';
import { act, Simulate } from 'react-dom/test-utils';
import LibraryAssistantSettings from '../LibraryAssistantSettings';

// Keyed strings resolve from the real English file, as in an English interface.
jest.mock('../sefaria/sefaria', () => {
  const en = jest.requireActual('../sefaria/i18n/interface/en.json');
  return {
    __esModule: true,
    default: { interfaceLang: 'english', _: (k) => k, _keyedString: (id) => en[id], _v: (text) => text.en },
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

// A jQuery-like request: the component chains .fail on what $.ajax returns.
const jqXHR = () => {
  const req = { fail: jest.fn((fn) => ((req.failFn = fn), req)) };
  return req;
};

let container;
const mount = async (props = {}) => {
  container = document.createElement('div');
  document.body.appendChild(container);
  await act(async () => {
    ReactDOM.render(<LibraryAssistantSettings libraryAssistantEnabled={true} {...props} />, container);
  });
};
const unmount = () => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
};
const q = (sel) => container.querySelector(sel);
const check = (el, checked) =>
  act(async () => {
    Simulate.change(el, { target: { checked } });
  });
// The calls the component made: [options] of $.ajax, and the request each returned.
const ajaxCall = (i) => global.$.ajax.mock.calls[i][0];
const ajaxRequest = (i) => global.$.ajax.mock.results[i].value;
const succeed = (i, body = {}) => act(async () => ajaxCall(i).success(body));

beforeEach(() => {
  global.fetch = jest.fn();
  global.$ = { ajax: jest.fn(() => jqXHR()) };
});
afterEach(() => {
  if (container && container.isConnected) unmount();
});

describe('LibraryAssistantSettings', () => {
  it('shows the page title, the switch and nothing in the save status before a change', async () => {
    await mount();
    expect(q('h1').textContent).toBe('Library Assistant Settings');
    expect(q('#libraryAssistantSetting').textContent).toContain('Library Assistant');
    expect(q('#laAssistant').checked).toBe(true);
    expect(q('.laSaveStatus').textContent).toBe('');
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it('names the assistant switch by its visible label', async () => {
    await mount();
    const toggle = q('#laAssistant');
    expect(toggle.getAttribute('role')).toBe('switch');
    const labelledBy = toggle.getAttribute('aria-labelledby');
    expect(document.getElementById(labelledBy).textContent).toBe('Library Assistant');
  });

  it('clears the failure message once a save sent after it succeeds', async () => {
    await mount();
    await check(q('#laAssistant'), false);
    // Clicked back on and off while the first save runs: off is sent again once the first one fails.
    await check(q('#laAssistant'), true);
    await check(q('#laAssistant'), false);
    await act(async () => ajaxRequest(0).failFn());
    expect(q('#libraryAssistantSetting').textContent).toContain('Could not save the setting. Try again.');
    expect(global.$.ajax).toHaveBeenCalledTimes(2);
    await succeed(1);
    expect(q('#libraryAssistantSetting').textContent).not.toContain('Could not save the setting. Try again.');
    expect(q('.laSaveStatus').textContent).toBe('Changes saved');
    expect(q('#laAssistant').checked).toBe(false);
  });

  it('reports no failure when a save fails after the switch was clicked back to the saved value', async () => {
    await mount();
    await check(q('#laAssistant'), false);
    await check(q('#laAssistant'), true);
    await act(async () => ajaxRequest(0).failFn());
    expect(global.$.ajax).toHaveBeenCalledTimes(1);
    expect(q('#laAssistant').checked).toBe(true);
    expect(q('#libraryAssistantSetting').textContent).not.toContain('Could not save the setting. Try again.');
    expect(q('.laSaveStatus').textContent).not.toBe('Changes not saved');
  });

  it('shows the switch as off for a user who has the assistant off', async () => {
    await mount({ libraryAssistantEnabled: false });
    expect(q('#laAssistant').checked).toBe(false);
  });

  it('turning the assistant off posts the setting to the profile endpoint, then says it saved', async () => {
    await mount();
    await check(q('#laAssistant'), false);
    expect(global.$.ajax).toHaveBeenCalledTimes(1);
    expect(ajaxCall(0).url).toBe('/api/profile');
    expect(ajaxCall(0).type).toBe('POST');
    expect(JSON.parse(ajaxCall(0).data.json)).toEqual({ settings: { library_assistant: false } });
    expect(q('.laSaveStatus').textContent).toBe('Saving changes…');
    await succeed(0);
    expect(q('.laSaveStatus').textContent).toBe('Changes saved');
    expect(q('#laAssistant').checked).toBe(false);
  });

  it('gives the on/off request a timeout', async () => {
    await mount();
    await check(q('#laAssistant'), false);
    expect(ajaxCall(0).timeout).toBe(20000);
  });

  it('a failed save says so, puts the switch back and says Changes not saved', async () => {
    await mount();
    await check(q('#laAssistant'), false);
    await act(async () => ajaxRequest(0).failFn());
    expect(q('#libraryAssistantSetting').textContent).toContain('Could not save the setting. Try again.');
    expect(q('#laAssistant').checked).toBe(true);
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    expect(q('.laSaveStatus').className).toContain('laSaveStatusFail');
  });

  it.each([
    ['a login page handed back with status 200', '<html>Log in</html>'],
    ['a 200 body with an error field', { error: 'nope' }],
  ])('treats %s as a failed save', async (_name, body) => {
    const onAssistantChanged = jest.fn();
    await mount({ onAssistantChanged });
    await check(q('#laAssistant'), false);
    await succeed(0, body);
    expect(q('#libraryAssistantSetting').textContent).toContain('Could not save the setting. Try again.');
    expect(q('#laAssistant').checked).toBe(true);
    expect(q('.laSaveStatus').textContent).toBe('Changes not saved');
    expect(onAssistantChanged).not.toHaveBeenCalled();
  });

  it('tells the page the assistant was switched only once the server took it', async () => {
    const onAssistantChanged = jest.fn();
    await mount({ onAssistantChanged });
    await check(q('#laAssistant'), false);
    expect(onAssistantChanged).not.toHaveBeenCalled();
    await succeed(0);
    expect(onAssistantChanged).toHaveBeenCalledWith(false);
  });

  it('keeps the switch clickable while it saves, and sends a click made meanwhile afterwards', async () => {
    await mount();
    await check(q('#laAssistant'), false);
    expect(q('#laAssistant').disabled).toBe(false);
    await check(q('#laAssistant'), true);
    await check(q('#laAssistant'), false);
    expect(q('#laAssistant').checked).toBe(false);
    expect(global.$.ajax).toHaveBeenCalledTimes(1);
    await succeed(0);
    // The last choice (off) is what the server now has: nothing more to send.
    expect(global.$.ajax).toHaveBeenCalledTimes(1);
    // On, then off while on saves: the off is sent once on is answered.
    await check(q('#laAssistant'), true);
    await check(q('#laAssistant'), false);
    expect(global.$.ajax).toHaveBeenCalledTimes(2);
    await succeed(1);
    expect(global.$.ajax).toHaveBeenCalledTimes(3);
    expect(JSON.parse(ajaxCall(2).data.json)).toEqual({ settings: { library_assistant: false } });
    await succeed(2);
    expect(q('#laAssistant').checked).toBe(false);
  });

  describe('against the page setting', () => {
    const rerender = (over) =>
      act(
        async () =>
          void ReactDOM.render(<LibraryAssistantSettings libraryAssistantEnabled={true} {...over} />, container)
      );

    it('follows the page setting when a save finishes after the panel was remounted', async () => {
      await mount();
      await check(q('#laAssistant'), false);
      const finish = ajaxCall(0).success;
      unmount();
      await mount(); // pageshow: a new panel, the page's setting is still the old one
      expect(q('#laAssistant').checked).toBe(true);
      await act(async () => finish({}));
      await rerender({ libraryAssistantEnabled: false });
      expect(q('#laAssistant').checked).toBe(false);
    });

    it('keeps its own value while its save is in flight', async () => {
      await mount();
      await check(q('#laAssistant'), false);
      await rerender({ libraryAssistantEnabled: true });
      expect(q('#laAssistant').checked).toBe(false);
    });

    it('does not touch state when the save fails after unmount', async () => {
      const spy = jest.spyOn(console, 'error').mockImplementation(() => {});
      await mount();
      await check(q('#laAssistant'), false);
      const req = ajaxRequest(0);
      unmount();
      await act(async () => req.failFn());
      expect(spy).not.toHaveBeenCalled();
      spy.mockRestore();
    });
  });
});
