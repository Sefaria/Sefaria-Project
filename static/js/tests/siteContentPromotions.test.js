/**
 * StrapiDataProvider's promotions fetch under both content sources: SITE_CONTENT_SOURCE "sefaria"
 * reads GET /api/site-content/promotions; anything else keeps the Strapi GraphQL proxy request.
 * Both feed the same parsing, selection and dismissal cleanup.
 */

jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: {
    interfaceLang: 'english',
    _uid: null,
    is_sustainer: false,
    donor_status: 'unknown',
    countryCode: 'us',
    isReturningVisitor: () => false,
    isNewVisitor: () => true,
  },
}));

import React, { useContext } from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import { StrapiDataProvider, StrapiDataContext } from '../context';

const DAY = 24 * 60 * 60 * 1000;
const iso = (offsetDays) => new Date(Date.now() + offsetDays * DAY).toISOString();

const bannerRow = (name, overrides = {}) => ({
  documentId: `doc-${name}`,
  locale: 'en',
  internalBannerName: name,
  bannerStartDate: iso(-1),
  bannerEndDate: iso(1),
  bannerText: 'Banner text',
  buttonText: 'Give',
  buttonURL: 'https://donate.sefaria.org',
  showDelay: 0,
  bannerBackgroundColor: null,
  showTo: 'both_logged_in_and_logged_out',
  showToNewVisitors: true,
  showToReturningVisitors: true,
  showToSustainers: true,
  showToNonSustainers: true,
  showToDonor: false,
  showToNonDonor: false,
  shouldDeployOnMobile: true,
  countriesToTarget: { countryMode: 'all', countries: [] },
  ...overrides,
});

const modalRow = (name, overrides = {}) => ({
  documentId: `doc-${name}`,
  locale: 'en',
  internalModalName: name,
  modalStartDate: iso(-1),
  modalEndDate: iso(1),
  modalHeader: 'Support Sefaria',
  modalText: 'Modal text',
  buttonText: 'Give',
  buttonURL: 'https://donate.sefaria.org',
  showDelay: 1,
  showTo: 'both_logged_in_and_logged_out',
  showToNewVisitors: true,
  showToReturningVisitors: true,
  showToSustainers: true,
  showToNonSustainers: true,
  showToDonor: false,
  showToNonDonor: false,
  shouldDeployOnMobile: true,
  countriesToTarget: { countryMode: 'all', countries: [] },
  ...overrides,
});

const payload = ({ banners = [], modals = [], sidebarAds = [] } = {}) => ({
  data: {
    en_banners: banners,
    he_banners: [],
    en_modals: modals,
    he_modals: [],
    en_sidebarAds: sidebarAds,
    he_sidebarAds: [],
  },
});

const jsonResponse = (body, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  statusText: String(status),
  json: () => Promise.resolve(body),
});

let container;
let seen;
const Probe = () => {
  seen = useContext(StrapiDataContext);
  return null;
};

const renderProvider = async () => {
  await act(async () => {
    ReactDOM.render(
      <StrapiDataProvider>
        <Probe />
      </StrapiDataProvider>,
      container
    );
  });
  // let the fetch promise chain settle
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
};

beforeEach(() => {
  container = document.createElement('div');
  seen = null;
  localStorage.clear();
  global.fetch = jest.fn();
  jest.spyOn(console, 'error').mockImplementation(() => {});
  jest.spyOn(console, 'warn').mockImplementation(() => {});
});

afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  delete global.SITE_CONTENT_SOURCE;
  delete global.STRAPI_INSTANCE;
  delete global.fetch;
  jest.restoreAllMocks();
});

describe('SITE_CONTENT_SOURCE = "sefaria"', () => {
  beforeEach(() => {
    global.SITE_CONTENT_SOURCE = 'sefaria';
    global.STRAPI_INSTANCE = null;
  });

  it('GETs /api/site-content/promotions without STRAPI_INSTANCE and selects content from it', async () => {
    fetch.mockResolvedValue(jsonResponse(payload({ banners: [bannerRow('b1')], modals: [modalRow('m1')] })));
    await renderProvider();

    expect(fetch).toHaveBeenCalledTimes(1);
    const [url, options] = fetch.mock.calls[0];
    expect(new URL(String(url)).pathname).toBe('/api/site-content/promotions');
    expect(new URL(String(url)).search).toBe('');
    expect(options).toBeUndefined(); // a plain GET: no method override, no body
    expect(seen.dataFromStrapiHasBeenReceived).toBe(true);
    expect(seen.banner.internalBannerName).toBe('b1');
    expect(seen.banner.bannerText).toEqual({ en: 'Banner text', he: null });
    expect(seen.modal.internalModalName).toBe('m1');
  });

  it('keeps dismissals of documents still in the payload and removes the rest', async () => {
    localStorage.setItem('banner_b1', 'true');
    localStorage.setItem('banner_gone', 'true');
    localStorage.setItem('modal_gone', 'true');
    fetch.mockResolvedValue(jsonResponse(payload({ banners: [bannerRow('b1'), bannerRow('b2')] })));
    await renderProvider();

    expect(localStorage.getItem('banner_b1')).toBe('true');
    expect(localStorage.getItem('banner_gone')).toBeNull();
    expect(localStorage.getItem('modal_gone')).toBeNull();
    // b1 is dismissed, so selection falls through to b2
    expect(seen.banner.internalBannerName).toBe('b2');
  });

  it.each([
    ['a 503', () => jsonResponse({ error: 'unavailable' }, 503)],
    ['a 500', () => jsonResponse({}, 500)],
    ['a 200 without data', () => jsonResponse({})],
    ['a 200 with data null', () => jsonResponse({ data: null })],
    ['a network failure', () => Promise.reject(new TypeError('Failed to fetch'))],
    ['an unparseable body', () => ({ ok: true, status: 200, json: () => Promise.reject(new SyntaxError('bad')) })],
  ])('%s renders nothing and keeps every dismissal', async (_label, respond) => {
    localStorage.setItem('banner_old', 'true');
    localStorage.setItem('modal_old', 'true');
    fetch.mockImplementation(() => Promise.resolve().then(respond));
    await renderProvider();

    expect(seen.dataFromStrapiHasBeenReceived).toBe(false);
    expect(seen.modal).toBeNull();
    expect(seen.banner).toBeNull();
    expect(seen.strapiData).toBeNull();
    expect(localStorage.getItem('banner_old')).toBe('true');
    expect(localStorage.getItem('modal_old')).toBe('true');
    expect(console.error).toHaveBeenCalledWith('Failed to get strapi data: ', expect.any(Error));
  });

  it('an empty but valid payload renders nothing (and, as with Strapi, clears stale dismissals)', async () => {
    localStorage.setItem('banner_old', 'true');
    fetch.mockResolvedValue(jsonResponse(payload()));
    await renderProvider();

    expect(seen.dataFromStrapiHasBeenReceived).toBe(true);
    expect(seen.modal).toBeNull();
    expect(seen.banner).toBeNull();
    expect(seen.strapiData).toEqual({ sidebarAds: [] });
    expect(localStorage.getItem('banner_old')).toBeNull();
  });

  it('a malformed row is dropped and the dismissals of that content type are kept', async () => {
    localStorage.setItem('banner_old', 'true');
    fetch.mockResolvedValue(jsonResponse(payload({ banners: [bannerRow('b1'), { locale: 'en' }] })));
    await renderProvider();

    expect(seen.banner.internalBannerName).toBe('b1');
    expect(localStorage.getItem('banner_old')).toBe('true');
  });
});

describe('meta.droppedRowCount from /api/site-content/promotions', () => {
  const withDropped = (body, droppedRowCount) => ({ ...body, meta: { droppedRowCount } });

  it('keeps the dismissals of a content type the server dropped rows from, and cleans the others', async () => {
    global.SITE_CONTENT_SOURCE = 'sefaria';
    global.STRAPI_INSTANCE = null;
    localStorage.setItem('banner_old', 'true');
    localStorage.setItem('modal_old', 'true');
    fetch.mockResolvedValue(
      jsonResponse(
        withDropped(payload({ banners: [bannerRow('b1')], modals: [modalRow('m1')] }), {
          banners: 1,
          modals: 0,
          sidebarAds: 0,
        })
      )
    );
    await renderProvider();

    expect(seen.banner.internalBannerName).toBe('b1');
    expect(localStorage.getItem('banner_old')).toBe('true');
    expect(localStorage.getItem('modal_old')).toBeNull();
  });

  it.each([[{ banners: 0, modals: 0, sidebarAds: 0 }], [undefined], [{ banners: 'junk' }]])(
    'with counts %p cleans stale dismissals as usual',
    async (counts) => {
      global.SITE_CONTENT_SOURCE = 'sefaria';
      localStorage.setItem('banner_old', 'true');
      fetch.mockResolvedValue(jsonResponse(withDropped(payload({ banners: [bannerRow('b1')] }), counts)));
      await renderProvider();

      expect(localStorage.getItem('banner_old')).toBeNull();
    }
  );

  it('is ignored under the Strapi source', async () => {
    global.STRAPI_INSTANCE = 'http://strapi.example:1337';
    localStorage.setItem('banner_old', 'true');
    fetch.mockResolvedValue(jsonResponse(withDropped(payload({ banners: [bannerRow('b1')] }), { banners: 3 })));
    await renderProvider();

    expect(localStorage.getItem('banner_old')).toBeNull();
  });
});

describe('SITE_CONTENT_SOURCE = "strapi" (default)', () => {
  it.each([['strapi'], [undefined], ['something-else']])(
    'with source %s posts the GraphQL query to the Strapi cache proxy',
    async (source) => {
      if (source !== undefined) {
        global.SITE_CONTENT_SOURCE = source;
      }
      global.STRAPI_INSTANCE = 'http://strapi.example:1337';
      fetch.mockResolvedValue(jsonResponse(payload({ banners: [bannerRow('b1')] })));
      await renderProvider();

      expect(fetch).toHaveBeenCalledTimes(1);
      const [url, options] = fetch.mock.calls[0];
      const parsed = new URL(String(url));
      expect(parsed.pathname).toBe('/api/strapi/graphql-cache');
      expect(parsed.searchParams.get('start_date')).toMatch(/^\d{4}-\d{2}-\d{2}$/);
      expect(parsed.searchParams.get('end_date')).toMatch(/^\d{4}-\d{2}-\d{2}$/);
      expect(options.method).toBe('POST');
      expect(options.body).toContain('en_banners: banners');
      expect(seen.banner.internalBannerName).toBe('b1');
    }
  );

  it('does nothing when STRAPI_INSTANCE is unset', async () => {
    global.SITE_CONTENT_SOURCE = 'strapi';
    global.STRAPI_INSTANCE = null;
    await renderProvider();

    expect(fetch).not.toHaveBeenCalled();
    expect(seen.dataFromStrapiHasBeenReceived).toBe(false);
  });

  it('keeps dismissals when GraphQL reports errors inside a 200', async () => {
    global.STRAPI_INSTANCE = 'http://strapi.example:1337';
    localStorage.setItem('modal_old', 'true');
    fetch.mockResolvedValue(jsonResponse({ data: null, errors: [{ message: 'boom' }] }));
    await renderProvider();

    expect(seen.dataFromStrapiHasBeenReceived).toBe(false);
    expect(localStorage.getItem('modal_old')).toBe('true');
  });
});
