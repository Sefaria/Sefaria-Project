/**
 * @jest-environment node
 */
/* global jest, require */
/**
 * The page is rendered on the Node server first (USE_NODE), where there is no window, document, sessionStorage or
 * performance. The analytics modules are imported there, so importing them and rendering the developer tab must not
 * throw, and nothing may be sent from the server.
 */
jest.mock('../sefaria/sefaria', () => {
  const sefaria = {
    interfaceLang: 'english',
    _: (k) => k,
    _v: (options) => options.en,
    _bilingual: (id) => ({ en: id, he: id }),
    _keyedString: (id) => id,
    track: { event: () => {}, setInterfaceLanguage: () => {} },
  };
  return { __esModule: true, default: sefaria };
});
jest.mock('../sefaria/sefariaJquery', () => ({
  __esModule: true,
  default: { cookie: () => {}, post: () => {}, get: () => {} },
}));
jest.mock('../Misc', () => {
  const React = require('react');
  return {
    __esModule: true,
    InterfaceText: ({ text, children }) => (text ? text.en : (children ?? null)),
    DonateLink: ({ children }) => React.createElement('a', null, children),
  };
});
jest.mock('../ProfilePic', () => ({ ProfilePic: () => null }));

describe('on the Node server', () => {
  it('has no browser globals in this environment', () => {
    expect(typeof window).toBe('undefined');
  });

  it('imports the analytics modules and renders the developer tab without sending anything', () => {
    global.gtag = jest.fn();
    const React = require('react');
    const ReactDOMServer = require('react-dom/server');
    const SettingsPage = require('../SettingsPage.jsx').default;
    const html = ReactDOMServer.renderToString(
      React.createElement(SettingsPage, {
        tab: 'developer',
        projectId: null,
        accountSettings: { socialProviders: [], email: 'tova@example.org', emailNotifications: 'daily' },
        initialDeveloper: { developerEnabled: false, ssoConnected: true, emailVerified: true },
        setTab: () => {},
        setProjectId: () => {},
      })
    );
    expect(html.length).toBeGreaterThan(0);
    expect(global.gtag).not.toHaveBeenCalled();
    delete global.gtag;
  });

  it('sends nothing and throws nothing when called directly', () => {
    const DeveloperAnalytics = require('../developerSettingsAnalytics').default;
    expect(() => {
      DeveloperAnalytics.startFlow();
      DeveloperAnalytics.stepStarted('welcome');
      DeveloperAnalytics.clicked('get_started');
    }).not.toThrow();
  });
});
