/* Testing done using Jest */
// No React Testing Library in this repo — react-dom directly, same pattern as the
// other hook/component tests in this directory.
import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import GoogleOneTap from '../GoogleOneTap.jsx';
import {
  fireFlowStarted,
  fireMethodChosen,
  fireProcessStarted,
  fireProcessEnded,
  fireFlowEnded,
  AUTH_METHOD,
} from '../authAnalytics';
import { makeUuid } from '../utils';
import Sefaria from '../../sefaria/sefaria';

jest.mock('../authAnalytics', () => ({
  ...jest.requireActual('../authAnalytics'),
  fireFlowStarted: jest.fn(),
  fireMethodChosen: jest.fn(),
  fireProcessStarted: jest.fn(),
  fireProcessEnded: jest.fn(),
  fireFlowEnded: jest.fn(),
}));

jest.mock('../utils', () => ({
  ...jest.requireActual('../utils'),
  makeUuid: jest.fn(),
}));

let container = null;

function mount(props = { googleClientId: 'gid' }) {
  container = document.createElement('div');
  document.body.appendChild(container);
  act(() => {
    ReactDOM.render(React.createElement(GoogleOneTap, props), container);
  });
}

function unmount() {
  act(() => {
    ReactDOM.unmountComponentAtNode(container);
  });
  document.body.removeChild(container);
  container = null;
}

// Fires the 1200ms internal delay before GoogleOneTap.jsx calls initialize()/prompt() at all.
function flushInitialDelay() {
  act(() => {
    jest.advanceTimersByTime(1200);
  });
}

function getCredentialCallback() {
  return window.google.accounts.id.initialize.mock.calls[0][0].callback;
}

beforeEach(() => {
  jest.useFakeTimers();
  jest.clearAllMocks();
  sessionStorage.clear();
  let uuidCounter = 0;
  makeUuid.mockImplementation(() => `id-${++uuidCounter}`);
  window.google = { accounts: { id: { initialize: jest.fn(), prompt: jest.fn() } } };
});

afterEach(() => {
  if (container) unmount();
  delete global.fetch;
  jest.useRealTimers();
});

describe('handleCredential (fires on click — the credential callback — not on display)', () => {
  it('fires the flow_started/method_chosen/process_started burst synchronously, before the backend fetch resolves', () => {
    mount();
    flushInitialDelay();
    global.fetch = jest.fn(() => new Promise(() => {})); // never resolves within this test
    const credentialCallback = getCredentialCallback();

    act(() => {
      credentialCallback({ credential: 'tok' });
    });

    expect(fireFlowStarted).toHaveBeenCalledWith('id-1', 'one_tap_widget', 'one_tap_login');
    expect(fireMethodChosen).toHaveBeenCalledWith('id-1', 'id-2', AUTH_METHOD.GOOGLE_ONE_TAP);
    expect(fireProcessStarted).toHaveBeenCalledWith('id-1', 'id-2');
    expect(fireProcessEnded).not.toHaveBeenCalled();
  });

  it('posts to the Sefaria-owned Google callback endpoint with just {id_token}', () => {
    mount();
    flushInitialDelay();
    global.fetch = jest.fn(() => new Promise(() => {}));
    const credentialCallback = getCredentialCallback();

    act(() => {
      credentialCallback({ credential: 'tok' });
    });

    expect(global.fetch).toHaveBeenCalledWith(
      '/api/auth/google/callback',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ id_token: 'tok' }),
      })
    );
  });

  it('reports success and threads the backend-provided outcome once our backend confirms the token', async () => {
    mount();
    flushInitialDelay();
    global.fetch = jest.fn().mockResolvedValue({ ok: true, json: async () => ({ outcome: 'existing_user_login' }) });
    const credentialCallback = getCredentialCallback();

    await act(async () => {
      await credentialCallback({ credential: 'tok' });
    });

    expect(fireProcessEnded).toHaveBeenCalledWith('id-1', 'id-2', 'success', null, 'existing_user_login');
    expect(fireFlowEnded).toHaveBeenCalledWith('id-1', 'success', null, 'existing_user_login');
  });

  it('reports failure with the backend-provided error when the backend rejects the token', async () => {
    mount();
    flushInitialDelay();
    global.fetch = jest.fn().mockResolvedValue({ ok: false, json: async () => ({ error: 'invalid_token' }) });
    const credentialCallback = getCredentialCallback();

    await act(async () => {
      await credentialCallback({ credential: 'tok' });
    });

    expect(fireProcessEnded).toHaveBeenCalledWith('id-1', 'id-2', 'failure', 'invalid_token', null);
    expect(fireFlowEnded).toHaveBeenCalledWith('id-1', 'failure', 'invalid_token', null);
  });

  it('reports a network_error failure when the fetch itself rejects', async () => {
    mount();
    flushInitialDelay();
    global.fetch = jest.fn().mockRejectedValue(new Error('offline'));
    const credentialCallback = getCredentialCallback();

    await act(async () => {
      await credentialCallback({ credential: 'tok' });
    });

    expect(fireProcessEnded).toHaveBeenCalledWith('id-1', 'id-2', 'failure', 'network_error');
    expect(fireFlowEnded).toHaveBeenCalledWith('id-1', 'failure', 'network_error');
  });
});

describe('no engagement', () => {
  it('fires nothing at all if the credential callback is never invoked (dismissed, timed out, tapped outside, or never displayed)', () => {
    mount();
    flushInitialDelay();

    expect(fireFlowStarted).not.toHaveBeenCalled();
    expect(fireMethodChosen).not.toHaveBeenCalled();
    expect(fireProcessStarted).not.toHaveBeenCalled();
    expect(fireProcessEnded).not.toHaveBeenCalled();
    expect(fireFlowEnded).not.toHaveBeenCalled();
  });
});

describe('auth path guard', () => {
  afterEach(() => {
    window.history.pushState({}, '', '/');
  });

  it('never shows One Tap if already on an auth path at mount (no timer even scheduled)', () => {
    window.history.pushState({}, '', '/login');
    mount();
    flushInitialDelay();

    expect(window.google.accounts.id.initialize).not.toHaveBeenCalled();
    expect(window.google.accounts.id.prompt).not.toHaveBeenCalled();
  });

  it('does not show One Tap on top of AuthPage if the user client-side-navigates to /login during the initial delay', () => {
    // This is a SPA: navigating to /login re-renders AuthPage (own Google button) without
    // remounting GoogleOneTap, so the mount-time-only check above can't catch this — the
    // pending timer has to re-check the path itself before it fires.
    mount();
    act(() => {
      window.history.pushState({}, '', '/login');
    });
    flushInitialDelay();

    expect(window.google.accounts.id.initialize).not.toHaveBeenCalled();
    expect(window.google.accounts.id.prompt).not.toHaveBeenCalled();
  });

  it('still shows One Tap when navigation during the delay lands somewhere that is not an auth path', () => {
    mount();
    act(() => {
      window.history.pushState({}, '', '/texts/Genesis');
    });
    flushInitialDelay();

    expect(window.google.accounts.id.prompt).toHaveBeenCalled();
  });
});

describe('another Google sign-in button on the page', () => {
  afterEach(() => {
    document.querySelectorAll('.sefaria-provider-sdk-overlay').forEach((el) => el.remove());
  });

  it("does not show One Tap, which would take over that button's sign-in", () => {
    // Google's real button is placed over a .sefaria-provider-sdk-overlay (useSsoSignIn.jsx),
    // e.g. by the Library Assistant's sign-up options.
    const overlay = document.createElement('div');
    overlay.className = 'sefaria-provider-sdk-overlay';
    document.body.appendChild(overlay);
    mount();
    flushInitialDelay();

    expect(window.google.accounts.id.initialize).not.toHaveBeenCalled();
    expect(window.google.accounts.id.prompt).not.toHaveBeenCalled();
  });
});

describe('prompt() moment listener', () => {
  // Regression coverage for a live finding (2026-08-10): calling prompt() with no
  // argument at all silently drops the credential under FedCM -- no error, no call to
  // our own callback, no network request to our backend. A listener must be present,
  // even a no-op, for GIS to actually invoke the `callback` set in initialize().
  it('passes a listener function to prompt(), not no arguments', () => {
    mount();
    flushInitialDelay();

    expect(window.google.accounts.id.prompt).toHaveBeenCalledWith(expect.any(Function));
  });
});

describe('a reader the sign-in nudge is for (WasSignedInNudge)', () => {
  const expireCookie = () => {
    document.cookie = 'was_signed_in=; path=/; max-age=0';
  };
  beforeEach(() => {
    document.cookie = 'was_signed_in=1; path=/';
    Sefaria.show_was_signed_in_nudge = true;
    jest.spyOn(Sefaria, 'getBreakpoint').mockReturnValue(Sefaria.breakpoints.DESKTOP);
  });
  afterEach(() => {
    expireCookie();
    delete Sefaria.show_was_signed_in_nudge;
    localStorage.removeItem('was_signed_in_nudge_dismissed');
    Sefaria.getBreakpoint.mockRestore();
  });

  it('gets no One Tap', () => {
    mount();
    flushInitialDelay();
    expect(window.google.accounts.id.prompt).not.toHaveBeenCalled();
  });

  it.each([
    ['after "Not Now"', () => localStorage.setItem('was_signed_in_nudge_dismissed', '1')],
    ['on a phone', () => Sefaria.getBreakpoint.mockReturnValue(Sefaria.breakpoints.MOBILE)],
    ['with the nudge switched off', () => (Sefaria.show_was_signed_in_nudge = false)],
  ])('still gets One Tap %s', (_, arrange) => {
    arrange();
    mount();
    flushInitialDelay();
    expect(window.google.accounts.id.prompt).toHaveBeenCalled();
  });
});
