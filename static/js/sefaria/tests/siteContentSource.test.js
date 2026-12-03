import { getSiteContentSource, sidebarAdIconSrc } from '../siteContentSource';

afterEach(() => {
  delete global.SITE_CONTENT_SOURCE;
  delete global.STRAPI_INSTANCE;
});

describe('getSiteContentSource', () => {
  it.each([
    [undefined, 'strapi'],
    ['strapi', 'strapi'],
    ['sefaria', 'sefaria'],
    ['Sefaria', 'strapi'],
    ['', 'strapi'],
    [null, 'strapi'],
  ])('global %p reads as %p', (value, expected) => {
    if (value !== undefined) {
      global.SITE_CONTENT_SOURCE = value;
    }
    expect(getSiteContentSource()).toBe(expected);
  });
});

describe('sidebarAdIconSrc', () => {
  const ad = (url, debug = true) => ({ debug, buttonIcon: { url, alternativeText: '' } });

  it('resolves a debug ad’s relative URL against STRAPI_INSTANCE under the Strapi source', () => {
    global.STRAPI_INSTANCE = 'http://localhost:1337';
    expect(sidebarAdIconSrc(ad('/uploads/icon.png'))).toBe('http://localhost:1337/uploads/icon.png');
  });

  it('never produces "undefined/..." or "null/..." when STRAPI_INSTANCE is unset', () => {
    expect(sidebarAdIconSrc(ad('/uploads/icon.png'))).toBe('/uploads/icon.png');
    global.STRAPI_INSTANCE = null;
    expect(sidebarAdIconSrc(ad('/uploads/icon.png'))).toBe('/uploads/icon.png');
  });

  it('uses absolute URLs as given, debug or not', () => {
    global.STRAPI_INSTANCE = 'http://localhost:1337';
    const url = 'https://storage.googleapis.com/bucket/site-content/a.png';
    expect(sidebarAdIconSrc(ad(url))).toBe(url);
    expect(sidebarAdIconSrc(ad('//cdn.example/a.png'))).toBe('//cdn.example/a.png');
    expect(sidebarAdIconSrc(ad(url, false))).toBe(url);
  });

  it('does not prefix non-debug ads or anything under the Sefaria source', () => {
    global.STRAPI_INSTANCE = 'http://localhost:1337';
    expect(sidebarAdIconSrc(ad('/uploads/icon.png', false))).toBe('/uploads/icon.png');
    global.SITE_CONTENT_SOURCE = 'sefaria';
    expect(sidebarAdIconSrc(ad('/uploads/icon.png'))).toBe('/uploads/icon.png');
  });

  it('returns an empty string for an ad without an icon URL', () => {
    expect(sidebarAdIconSrc({ debug: true, buttonIcon: {} })).toBe('');
  });
});
