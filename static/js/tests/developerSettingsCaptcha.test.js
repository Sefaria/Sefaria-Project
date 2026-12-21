/**
 * The publish form's reCAPTCHA (sc-49732): the auth flow's Captcha right above Submit, its error state, the token
 * sent with the submission, and the server's rejection.
 */
import {
  READY,
  button,
  cleanup,
  click,
  fakeServer,
  field,
  key,
  loadSettings,
  project,
  renderSettings,
  screen,
} from './developerSettingsTestUtils';

jest.mock('../sefaria/sefaria', () => require('./developerSettingsTestUtils').sefariaMock());
jest.mock('../sefaria/sefariaJquery', () => require('./developerSettingsTestUtils').jqueryMock());
jest.mock('../Misc', () => require('./developerSettingsTestUtils').miscMock());
jest.mock('../ProfilePic', () => ({ ProfilePic: () => null }));

const SITE = 'https://daftracker.org';
const CAPTCHA_FAILED = 'Complete the captcha to submit a project to Powered by.';
// The miscMock's InterfaceText shows the key the Captcha is given.
const CAPTCHA_ERROR = 'auth.verify_not_robot';

let server = null;
let widget = null;

/* A stand-in for Google's grecaptcha: tick() and expire() call the callbacks the page rendered the widget with. */
const fakeGrecaptcha = () => {
  widget = { slot: null, options: null };
  return {
    ready: (cb) => cb(),
    render: jest.fn((slot, options) => {
      widget.slot = slot;
      widget.options = options;
      return 7;
    }),
    reset: jest.fn(),
  };
};
const tick = (token = 'captcha-token') => {
  const { act } = require('react-dom/test-utils');
  act(() => widget.options.callback(token));
};
const expire = () => {
  const { act } = require('react-dom/test-utils');
  act(() => widget.options['expired-callback']());
};

const openPublish = async () => {
  const initial = { ...READY, projects: [project(1, { websiteUrl: SITE, keys: [key(1)] })] };
  server = fakeServer(initial);
  renderSettings('developer', initial);
  await click(button('Publish project'));
  await click(field('Learning & Study Tools'));
};

const captchaError = () => document.querySelector('.sefaria-captcha-error');

beforeEach(() => {
  const { Sefaria } = loadSettings();
  Sefaria.recaptchaSiteKey = 'site-key';
  window.grecaptcha = fakeGrecaptcha();
  window.scrollTo = jest.fn();
  Element.prototype.scrollIntoView = jest.fn();
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  delete window.grecaptcha;
  document.querySelectorAll('script[src^="https://www.google.com/recaptcha/api.js"]').forEach((s) => s.remove());
});

describe('the publish form captcha', () => {
  it('renders the reCAPTCHA right before the submit button', async () => {
    await openPublish();
    const slot = document.getElementById('devEShareCaptchaSlot');
    expect(slot).toBeTruthy();
    expect(window.grecaptcha.render).toHaveBeenCalledTimes(1);
    expect(widget.slot).toBe(slot);
    expect(widget.options.sitekey).toBe('site-key');
    const captchaBox = slot.closest('.devE-shareCaptcha');
    expect(captchaBox.nextElementSibling.classList.contains('devE-footer')).toBe(true);
    expect(captchaBox.nextElementSibling.contains(button('Submit for review'))).toBe(true);
  });

  it('shows the error state and sends nothing until the box is ticked', async () => {
    await openPublish();
    await click(button('Submit for review'));
    expect(server.requests).toEqual([]);
    expect(captchaError().textContent).toBe(CAPTCHA_ERROR);
    expect(captchaError().getAttribute('role')).toBe('alert');
    expect(document.querySelector('.sefaria-captcha--error')).toBeTruthy();
    expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
  });

  it('clears the error when the box is ticked, and sends the token with the submission', async () => {
    await openPublish();
    await click(button('Submit for review'));
    tick('token-1');
    expect(captchaError()).toBeNull();
    expect(document.querySelector('.sefaria-captcha--error')).toBeNull();
    await click(button('Submit for review'));
    expect(server.calls()).toEqual(['POST profile', 'POST projects/p1']);
    expect(server.sent('POST', 'projects/p1')[0].captcha).toBe('token-1');
    expect(screen.getByRole('heading', { name: 'Your project was submitted for review' })).toBeTruthy();
  });

  it('asks again once the ticked box expires', async () => {
    await openPublish();
    tick();
    expire();
    await click(button('Submit for review'));
    expect(server.requests).toEqual([]);
    expect(captchaError().textContent).toBe(CAPTCHA_ERROR);
  });

  it("shows the server's captcha rejection on the captcha and resets the widget", async () => {
    await openPublish();
    tick('used-token');
    server.fail('POST', 'projects/p1', 400, CAPTCHA_FAILED);
    await click(button('Submit for review'));
    expect(captchaError().textContent).toBe(CAPTCHA_ERROR);
    // On the captcha, not in the form's error banner.
    expect(screen.getAllByRole('alert')).toEqual([captchaError()]);
    expect(window.grecaptcha.reset).toHaveBeenCalledWith(7);
    // The reset widget has no token, so submitting again asks for the box first.
    await click(button('Submit for review'));
    expect(server.count('POST', 'projects/p1')).toBe(1);
  });

  it('resets the widget after any other failure, since the server may have used the token', async () => {
    await openPublish();
    tick();
    server.fail('POST', 'projects/p1', 500, '');
    await click(button('Submit for review'));
    expect(window.grecaptcha.reset).toHaveBeenCalledWith(7);
    expect(captchaError()).toBeNull();
  });

  it('loads the reCAPTCHA script for a signed-in visitor, whose page does not', async () => {
    delete window.grecaptcha;
    await openPublish();
    const scripts = document.querySelectorAll('script[src^="https://www.google.com/recaptcha/api.js"]');
    expect(scripts).toHaveLength(1);
    expect(scripts[0].src).toContain('render=explicit');
  });

  it('renders the widget as soon as a slow script loads, not only from the poll', async () => {
    const grecaptcha = window.grecaptcha;
    delete window.grecaptcha;
    await openPublish();
    // The load event renders at once, whether or not the 8-second poll is still waiting.
    const script = document.querySelector('script[src^="https://www.google.com/recaptcha/api.js"]');
    window.grecaptcha = grecaptcha;
    const { act } = require('react-dom/test-utils');
    act(() => {
      script.dispatchEvent(new Event('load'));
    });
    expect(grecaptcha.render).toHaveBeenCalledTimes(1);
    expect(widget.slot).toBe(document.getElementById('devEShareCaptchaSlot'));
  });

  it('shows no captcha and sends no token where no site key is set', async () => {
    require('../sefaria/sefaria').default.recaptchaSiteKey = null;
    await openPublish();
    expect(document.getElementById('devEShareCaptchaSlot')).toBeNull();
    await click(button('Submit for review'));
    expect(server.sent('POST', 'projects/p1')[0]).not.toHaveProperty('captcha');
  });
});
