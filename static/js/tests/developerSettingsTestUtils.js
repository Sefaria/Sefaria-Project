/* global jest, require, global */
/**
 * Shared setup for the settings page tests (settingsPage, developerSettingsHome, developerSettingsRefusals):
 * jest.mock factories, fixtures, an in-memory developer API and Testing Library helpers.
 *
 * SettingsPage.jsx keeps some state at module level (how far setup got this visit, the settings a page restored by
 * Back reuses, and whether the address had ?share or ?continue when the script loaded). loadSettings() gives each
 * test a fresh copy of the page module, so one test's visit doesn't leak into the next.
 */
import { fireEvent, screen, within } from '@testing-library/dom';

/* ---- jest.mock factories (each test file calls jest.mock with these) ---- */

export const sefariaMock = () => {
  /* Strings uploaded to Weblate (Sefaria/Sefaria-Project#4251) that aren't in en.json until that PR merges. Used only
     while a key is missing, so this can go once master's locale files are pulled in. */
  const WEBLATE_PENDING = {
    'developer.change_site_dialog.header': 'Change the website?',
    'developer.change_site_dialog.consequence.body':
      'Changing the website will limit these keys to {new_host} instead.',
    'developer.change_site_dialog.confirm.button': 'Change the website',
    'developer.project_form.website.domain_only.hint': "We'll save just the domain: {host}.",
  };
  const sefaria = {
    interfaceLang: 'english',
    full_name: 'Tova Levi',
    _email: 'tova@example.org',
    profile_pic_url: '',
    _: (k) =>
      k.startsWith('developer.') ? sefaria._keyedString(k, sefaria.interfaceLang === 'hebrew' ? 'he' : 'en') : k,
    // Developer Settings strings are Weblate keys: resolve them from the real interface files.
    _keyedString: (id, lang) => {
      const maps = {
        en: require('../sefaria/i18n/interface/en.json'),
        he: require('../sefaria/i18n/interface/he.json'),
      };
      return (lang === 'he' && maps.he[id]) || maps.en[id] || WEBLATE_PENDING[id] || id;
    },
    track: { event: () => {}, setInterfaceLanguage: () => {} },
  };
  sefaria._v = (options) => options[sefaria.interfaceLang === 'hebrew' ? 'he' : 'en'];
  sefaria._bilingual = (id) => ({ en: sefaria._keyedString(id, 'en'), he: sefaria._keyedString(id, 'he') });
  return { __esModule: true, default: sefaria };
};

export const jqueryMock = () => {
  // a request returns an object like jQuery's, which keeps the callbacks given to .fail() (as the API keys branch)
  const request = () => {
    const xhr = { failHandlers: [], fail: (fn) => (xhr.failHandlers.push(fn), xhr) };
    return xhr;
  };
  return { __esModule: true, default: { cookie: jest.fn(), post: jest.fn(request), get: jest.fn(request) } };
};

export const miscMock = () => {
  const React = require('react');
  const Sefaria = require('../sefaria/sefaria').default;
  return {
    __esModule: true,
    InterfaceText: ({ text, children }) =>
      text ? text[Sefaria.interfaceLang === 'hebrew' ? 'he' : 'en'] : (children ?? null),
    DonateLink: ({ children, classes }) => React.createElement('a', { href: '/donate', className: classes }, children),
  };
};

/* ---- a fresh page module per test ---- */

let current = null;
const mounted = [];

/* search: the address's query when the script loads, e.g. '?share' or '?continue'. historyState: the history entry's
   state when it loads, as after a reload. */
export const loadSettings = ({ search = '', historyState = null } = {}) => {
  jest.resetModules();
  window.history.replaceState(historyState, '', '/settings/developer' + search);
  if (!document.querySelector('meta[name="csrf-token"]')) {
    const meta = document.createElement('meta');
    meta.name = 'csrf-token';
    meta.content = 'test-csrf-token';
    document.head.appendChild(meta);
  }
  const React = require('react');
  const ReactDOM = require('react-dom');
  const { act } = require('react-dom/test-utils');
  const page = require('../SettingsPage.jsx');
  current = {
    React,
    ReactDOM,
    act,
    SettingsPage: page.default,
    EmailConfirmedPage: page.EmailConfirmedPage,
    EmailLinkPage: page.EmailLinkPage,
    Sefaria: require('../sefaria/sefaria').default,
    $: require('../sefaria/sefariaJquery').default,
    api: require('../developerSettingsApi'),
  };
  return current;
};

export const ACCOUNT_SETTINGS = { socialProviders: [], email: 'tova@example.org', emailNotifications: 'daily' };

/* Renders an element into a fresh container; rerender(element) renders again into the same one. */
export const renderElement = (element) => {
  const { act, ReactDOM } = current;
  const container = document.createElement('div');
  document.body.appendChild(container);
  mounted.push({ container, ReactDOM });
  act(() => {
    ReactDOM.render(element, container);
  });
  return {
    container,
    rerender: (next) =>
      act(() => {
        ReactDOM.render(next, container);
      }),
  };
};

/* Like the server: a key is listed with its first 10 characters, and its value only comes from keys/<id>/value. */
export const listed = (st) =>
  st && st.projects
    ? {
        ...st,
        projects: st.projects.map((p) => ({
          ...p,
          keys: (p.keys || []).map(({ value, ...k }) => (value ? { ...k, prefix: value.slice(0, 10) } : k)),
        })),
      }
    : st;

/* The settings page on a tab, with the given developer state (null where developer settings are off). */
export const renderSettings = (tab, developer = {}, extra = {}) => {
  const { React, SettingsPage } = current;
  let props = {
    tab,
    projectId: null,
    accountSettings: ACCOUNT_SETTINGS,
    initialDeveloper: listed(developer),
    setTab: jest.fn(),
    setProjectId: jest.fn(),
    ...extra,
  };
  const view = renderElement(React.createElement(SettingsPage, props));
  return {
    ...view,
    props,
    update: (next) => {
      props = { ...props, ...next };
      view.rerender(React.createElement(SettingsPage, props));
    },
  };
};

export const cleanup = () => {
  while (mounted.length) {
    const { container, ReactDOM } = mounted.pop();
    current.act(() => {
      ReactDOM.unmountComponentAtNode(container);
    });
    container.remove();
  }
};

/* ---- fixtures ---- */

export const PROFILE = {
  developerName: 'Tova Levi',
  description: '',
  additionalEmail: '',
  termsAccepted: true,
  developerNews: false,
  technicalLevel: 'very',
};

/* An account signed in with Google or Apple, never set up. */
export const SSO_NEW = { developerEnabled: false, ssoConnected: true, emailVerified: true };
/* An email account whose address isn't confirmed yet. */
export const EMAIL_NEW = { developerEnabled: false, ssoConnected: false, emailVerified: false };
/* Set up, with a profile. */
export const READY = { developerEnabled: true, ssoConnected: true, emailVerified: true, profile: PROFILE };

export const key = (n, extra = {}) => ({
  id: 'k' + n,
  label: 'Key ' + n,
  value: 'sfr_' + n + '_secret_value_' + n + 'xyz9', // the fake server keeps it and sends only the prefix
  created: '2026-11-05T10:00:00Z',
  restrictToWebsite: false,
  ...extra,
});

export const project = (n, extra = {}) => ({
  id: 'p' + n,
  name: 'Project ' + n,
  purpose: 'personal',
  description: 'What project ' + n + ' does',
  organization: '',
  websiteUrl: '',
  visibility: 'private',
  aiAssisted: false,
  linkedListing: false,
  consentWithdrawnAt: null,
  poweredBy: {
    showName: false,
    currentRole: '',
    technicalLevel: null,
    categories: [],
    sourceCode: '',
    tools: [],
    otherTech: '',
    inspiration: '',
    monthlyUsers: '',
    anythingElse: '',
    addedLogo: false,
    addedDonateLink: false,
  },
  keys: [],
  ...extra,
});

/* ---- the developer API, in memory ---- */

const clone = (x) => JSON.parse(JSON.stringify(x));

/* Answers fetch like powered_by/developer_views.py: every call returns the whole developer state. server.fail()
   makes the next matching call (or every one, with times: Infinity) fail with the server's error message, or with
   an HTML page rather than JSON ({ html: true }), as Django answers a CSRF failure. */
export const fakeServer = (initial = {}) => {
  const state = clone({
    developerEnabled: false,
    ssoConnected: false,
    emailVerified: false,
    confirmationSentAt: null,
    profile: null,
    projects: [],
    yourListing: null,
    maxKeysPerProject: 5,
    maxProjects: 10,
    mock: null,
    ...initial,
  });
  const requests = [];
  const failures = [];
  let seq = 0;
  const projectById = (id) => state.projects.find((p) => p.id === id);
  const keyById = (id) => state.projects.flatMap((p) => p.keys).find((k) => k.id === id);
  const routes = [
    ['GET', /^state$/, () => null],
    [
      'POST',
      /^enable$/,
      () => {
        state.developerEnabled = true;
      },
    ],
    [
      'POST',
      /^profile$/,
      (body) => {
        state.profile = body.profile;
      },
    ],
    [
      'POST',
      /^confirmation$/,
      () => {
        state.confirmationSentAt = new Date().toISOString();
      },
    ],
    ['POST', /^confirmation\/new-link$/, () => null],
    [
      'POST',
      /^projects$/,
      (body) => {
        seq += 1;
        const created = { ...project(0), ...body.project, id: 'new' + seq, keys: [] };
        state.projects.unshift(created);
        return { projectId: created.id };
      },
    ],
    [
      'POST',
      /^projects\/([^/]+)$/,
      (body, id) => {
        const p = projectById(id);
        const { purpose, ...fields } = body.project;
        Object.assign(p, fields, purpose ? { purpose } : {}); // like the server: an empty purpose keeps the saved one
        if (!p.websiteUrl) {
          p.keys.forEach((k) => {
            k.restrictToWebsite = false;
          });
        }
      },
    ],
    [
      'DELETE',
      /^projects\/([^/]+)$/,
      (body, id) => {
        state.projects = state.projects.filter((p) => p.id !== id);
      },
    ],
    [
      'POST',
      /^projects\/([^/]+)\/keys$/,
      (body, id) => {
        seq += 1;
        const created = key(0, { id: 'newkey' + seq, label: body.label, value: 'sfr_new' + seq + '_value_abcd' });
        projectById(id).keys.push(created);
        return { keyId: created.id, keyValue: created.value };
      },
    ],
    [
      'POST',
      /^keys\/([^/]+)$/,
      (body, id) => {
        keyById(id).restrictToWebsite = body.restrictToWebsite;
      },
    ],
    [
      'DELETE',
      /^keys\/([^/]+)$/,
      (body, id) => {
        state.projects.forEach((p) => {
          p.keys = p.keys.filter((k) => k.id !== id);
        });
      },
    ],
    ['POST', /^mock$/, () => null],
  ];
  const answer = (status, body) =>
    Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(clone(body)) });
  global.fetch = jest.fn((url, options = {}) => {
    const method = options.method || 'GET';
    const path = url.replace('/api/developer/', '');
    const body = options.body ? JSON.parse(options.body) : null;
    requests.push({ method, path, body });
    const failure = failures.find((f) => f.method === method && f.path.test(path) && f.times > 0);
    if (failure) {
      failure.times -= 1;
      if (failure.html) {
        return Promise.resolve({
          ok: false,
          status: failure.status,
          json: () => Promise.reject(new SyntaxError('HTML')),
        });
      }
      return answer(failure.status, failure.error === undefined ? {} : { error: failure.error });
    }
    const reveal = method === 'POST' && path.match(/^keys\/([^/]+)\/value$/);
    if (reveal) {
      const k = keyById(reveal[1]);
      return k ? answer(200, { value: k.value }) : answer(404, { error: 'No such key.' });
    }
    for (const [m, pattern, handle] of routes) {
      const match = m === method && path.match(pattern);
      if (match) {
        const extra = handle(body, ...match.slice(1));
        return answer(200, { ...listed(state), ...(extra || {}) });
      }
    }
    return answer(404, { error: 'No such route.' });
  });
  return {
    state,
    requests,
    /* path: a string for the whole path, or a RegExp. */
    fail: (method, path, status, error, { times = 1, html = false } = {}) => {
      failures.push({
        method,
        path: path instanceof RegExp ? path : new RegExp('^' + path.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&') + '$'),
        status,
        error,
        times,
        html,
      });
    },
    /* The bodies sent to METHOD path, in order. */
    sent: (method, path) => requests.filter((r) => r.method === method && r.path === path).map((r) => r.body),
    count: (method, path) => requests.filter((r) => r.method === method && r.path === path).length,
    calls: () => requests.map((r) => r.method + ' ' + r.path),
  };
};

/* ---- interactions ---- */

export const flush = async () => {
  for (let i = 0; i < 30; i++) {
    await Promise.resolve();
  }
};

/* Lets pending promises (the fake API's answers) settle inside act. */
export const settle = async () => {
  await current.act(async () => {
    await flush();
  });
};

export const click = async (element) => {
  await current.act(async () => {
    fireEvent.click(element);
    await flush();
  });
};

export const type = (element, value) => {
  current.act(() => {
    fireEvent.change(element, { target: { value } });
  });
};

export const blur = (element) => {
  current.act(() => {
    fireEvent.blur(element);
  });
};

/* React builds onMouseEnter from mouseover, so that is the event to fire. */
export const hover = (element) => {
  current.act(() => {
    fireEvent.mouseOver(element);
  });
};

export const focus = (element) => {
  current.act(() => {
    element.focus();
  });
};

export const press = (target, keyName, init = {}) => {
  current.act(() => {
    fireEvent.keyDown(target, { key: keyName, ...init });
  });
};

/* Moves fake timers on, letting the promises they start settle. */
export const advance = async (ms) => {
  await current.act(async () => {
    jest.advanceTimersByTime(ms);
    await flush();
  });
};

/* Picks an option in one of the design system's Select fields, found by its label. */
export const choose = async (label, option) => {
  await click(screen.getByRole('button', { name: new RegExp('^' + label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')) }));
  await click(screen.getByRole('option', { name: option }));
};

export const button = (name, root) => (root ? within(root) : screen).getByRole('button', { name });
export const queryButton = (name, root) => (root ? within(root) : screen).queryByRole('button', { name });
export const heading = (name) => screen.getByRole('heading', { name });
export const field = (label) => screen.getByLabelText(label);

/* A project's section on the home page, found by its name. */
export const projectSection = (name) =>
  screen.getAllByRole('region').find((r) => {
    const title = r.getAttribute('aria-labelledby') && document.getElementById(r.getAttribute('aria-labelledby'));
    return title && title.classList.contains('devE-projName') && title.textContent.startsWith(name);
  });

export { screen, within, fireEvent };
