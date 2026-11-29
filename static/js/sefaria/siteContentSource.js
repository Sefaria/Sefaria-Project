// Where banners, modals, sidebar ads and the team/jobs/products pages get their content.
// templates/base.html sets the SITE_CONTENT_SOURCE global from the Django setting of the same name.
const SiteContentSource = Object.freeze({
  STRAPI: 'strapi',
  SEFARIA: 'sefaria',
});

// Anything other than "sefaria" (including an unset global, e.g. during server-side rendering) means Strapi.
function getSiteContentSource() {
  return typeof SITE_CONTENT_SOURCE !== 'undefined' && SITE_CONTENT_SOURCE === SiteContentSource.SEFARIA
    ? SiteContentSource.SEFARIA
    : SiteContentSource.STRAPI;
}

const isSefariaContentSource = () => getSiteContentSource() === SiteContentSource.SEFARIA;

const isStrapiConfigured = () => typeof STRAPI_INSTANCE !== 'undefined' && Boolean(STRAPI_INSTANCE);

// Same-origin read endpoints served by the site_content Django app.
const SITE_CONTENT_API = Object.freeze({
  promotions: '/api/site-content/promotions',
  team: '/api/site-content/team',
  jobs: '/api/site-content/jobs',
  products: '/api/site-content/products',
});

export { SiteContentSource, getSiteContentSource, isSefariaContentSource, isStrapiConfigured, SITE_CONTENT_API };
