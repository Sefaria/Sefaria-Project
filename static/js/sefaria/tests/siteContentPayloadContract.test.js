/* Testing done using Jest */
// The fixture is a real /api/site-content/promotions body, written by
// site_content/tests/contract_test.py. These tests run it through the same steps context.js and
// Promotions.jsx use, so a change to the endpoint's shape that the browser can't read fails here.
import payload from './fixtures/siteContentPromotions.json';
import {
  LOCALIZED_FIELDS,
  mapLocales,
  groupByDocumentIdWithDiagnostics,
  buildInterfaceTextDoc,
} from '../strapiLocalization';
import { ContentType, selectContent } from '../strapiSelection';
import { buildInAppAdsFromSidebarAds } from '../sidebarAds';

const viewer = (overrides = {}) => ({
  now: new Date('2026-09-15T16:00:00.000Z'),
  locale: 'en',
  countryCandidates: new Set(['us']),
  isLoggedIn: false,
  isSustainer: false,
  isConfirmedDonor: false,
  isReturningVisitor: false,
  isNewVisitor: true,
  hasDismissed: () => false,
  ...overrides,
});

const grouped = (contentType) =>
  groupByDocumentIdWithDiagnostics(
    mapLocales((locale) => payload.data[`${locale}_${contentType}`] || []),
    LOCALIZED_FIELDS[contentType === 'sidebarAds' ? 'sidebarAd' : contentType.slice(0, -1)]
  );

const docs = (contentType, localizedFields) =>
  grouped(contentType).documents.map((doc) => buildInterfaceTextDoc(doc, localizedFields));

describe('site_content promotions payload through the browser pipeline', () => {
  it('carries every per-locale key and no unusable rows', () => {
    expect(Object.keys(payload.data)).toEqual([
      'en_banners',
      'he_banners',
      'en_modals',
      'he_modals',
      'en_sidebarAds',
      'he_sidebarAds',
    ]);
    ['banners', 'modals', 'sidebarAds'].forEach((contentType) => {
      expect(grouped(contentType).discardedRowCount).toBe(0);
    });
    expect(payload.meta).toEqual({ droppedRowCount: { banners: 0, modals: 0, sidebarAds: 0 } });
  });

  it('joins banner locales by documentId and selects for an anonymous English viewer', () => {
    const banners = docs('banners', LOCALIZED_FIELDS.banner);
    expect(banners.map((doc) => doc.documentId)).toEqual(['contract-banner-2', 'contract-banner-1']);
    const bilingual = banners.find((doc) => doc.documentId === 'contract-banner-1');
    expect(bilingual.locales).toEqual(['en', 'he']);
    expect(bilingual.buttonURL).toEqual({ en: 'https://example.org/give', he: 'https://example.org/he-give' });
    const chosen = selectContent(banners, viewer(), ContentType.BANNER);
    expect(chosen.internalBannerName).toBe('contract-banner-bilingual');
  });

  it('applies audience and per-locale country targeting', () => {
    const banners = docs('banners', LOCALIZED_FIELDS.banner);
    expect(selectContent(banners, viewer({ isLoggedIn: true }), ContentType.BANNER).internalBannerName).toBe(
      'contract-banner-logged-in'
    );
    expect(
      selectContent(banners, viewer({ locale: 'he', countryCandidates: new Set(['il']) }), ContentType.BANNER)
    ).toBe(null);
    expect(
      selectContent(banners, viewer({ locale: 'he', countryCandidates: new Set(['gb']) }), ContentType.BANNER)
        .internalBannerName
    ).toBe('contract-banner-bilingual');
  });

  it('selects the modal and keeps a header that exists only in Hebrew', () => {
    const modals = docs('modals', LOCALIZED_FIELDS.modal);
    const chosen = selectContent(modals, viewer(), ContentType.MODAL);
    expect(chosen.internalModalName).toBe('contract-modal');
    expect(chosen.modalHeader).toEqual({ en: null, he: 'כותרת' });
    expect(chosen.showDelay).toBe(3);
  });

  it('respects a dismissal keyed by the internal name', () => {
    const modals = docs('modals', LOCALIZED_FIELDS.modal);
    const dismissed = viewer({ hasDismissed: (key) => key === 'modal_contract-modal' });
    expect(selectContent(modals, dismissed, ContentType.MODAL)).toBe(null);
  });

  it('fans the sidebar ad out to one in-app ad per locale', () => {
    const ads = buildInAppAdsFromSidebarAds(grouped('sidebarAds').documents);
    expect(ads.map((ad) => ad.trigger.interfaceLang)).toEqual(['english', 'hebrew']);
    const [english, hebrew] = ads;
    expect(english).toMatchObject({
      campaignId: 'contract-ad',
      title: 'Learn',
      buttonLocation: 'below',
      backgroundColor: '#004E5F',
      isNewsletterSubscriptionInputForm: true,
      newsletterMailingLists: ['Weekly', 'Academic'],
      debug: false,
    });
    expect(english.buttonIcon.url).toMatch(/^https:\/\//);
    expect(english.trigger).toMatchObject({
      showTo: 'all',
      pageType: 'book_toc',
      keywordTargets: ['genesis'],
      excludeKeywordTargets: ['talmud'],
    });
    expect(Number.isFinite(english.trigger.startTimeDate)).toBe(true);
    expect(Number.isFinite(english.trigger.endTimeDate)).toBe(true);
    expect(hebrew.title).toBe('ללמוד');
  });
});
