/**
 * Serve a synthetic Strapi payload to the page under test.
 *
 * The ONLY Strapi routing in use since 2026-08-31. Its former counterpart,
 * `strapi-har-fixture.js` (HAR record/replay), is RETIRED — kept only as documentation of how the
 * frozen recordings were made. routeWithStrapiPayload fulfils from a payload built in code and
 * matches the URL glob ALONE, so it survives changes to the GraphQL query and needs no Strapi
 * setup, at the cost of being a shape we assert rather than observe.
 *
 * That cost is contained three ways: the factory's FIELD_DEFAULTS is updated together with the
 * GraphQL query (assertKnownFields throws on undeclared fields), the page-type spec asserts the
 * client's REAL query names its fields from the intercepted POST body, and
 * `strapi-payload-contract.spec.js` pins the builders to the factory's own declaration.
 *
 * Only the promotions endpoint (PROMOTIONS_URL_PATTERN) is intercepted; the page HTML and every
 * other Sefaria API still come from the local/CI Django server, which must be running. Under
 * SITE_CONTENT_SOURCE "strapi", `STRAPI_INSTANCE` must also be configured server-side (any value)
 * or `templates/base.html` never emits the fetch — see expectStrapiServed, which turns that
 * misconfiguration into an explicit failure instead of a silent one.
 */

/**
 * Every promotion (banners, modals, sidebar ads) arrives through one endpoint per content source:
 * the Strapi GraphQL proxy (`POST /api/strapi/graphql-cache`, SITE_CONTENT_SOURCE "strapi") or
 * Sefaria's read API (`GET /api/site-content/promotions`, SITE_CONTENT_SOURCE "sefaria"). Both
 * answer with the same body, so every spec runs against whichever source the server is set to.
 */
export const PROMOTIONS_URL_PATTERN = /\/api\/(?:strapi\/|site-content\/promotions(?:[?#]|$))/;

/** Whether a request or response URL is the promotions endpoint of either content source. */
export const isPromotionsUrl = (url) => PROMOTIONS_URL_PATTERN.test(String(url));

/**
 * Fulfil every Strapi request with `payload`.
 *
 * @param context  BrowserContext — registered on the context, not the page, so the payload keeps
 *                 being served across reloads and navigations within a test.
 * @param payload  the response body, normally from `strapiPayload(...)`. Ignored when `rawBody` is
 *                 given.
 * @param options.status       HTTP status to return; use 500 to exercise the error path.
 * @param options.rawBody      exact body string, bypassing JSON.stringify — for responses Strapi
 *                             would never send, such as a body that is not valid JSON.
 * @param options.contentType  response content type.
 *
 * Returns a handle for `expectStrapiServed`.
 */
export async function routeWithStrapiPayload(context, payload, options = {}) {
  const { status = 200, rawBody, contentType = 'application/json' } = options;

  const served = [];
  const queries = [];
  const requests = [];

  await context.route(PROMOTIONS_URL_PATTERN, async (route) => {
    served.push(route.request().url());
    requests.push({ url: route.request().url(), method: route.request().method() });
    // The POST body is the client's real GraphQL query. The route deliberately does NOT match on
    // it (URL-glob immunity is what freed the suite from recording invalidation), which means no
    // test fails just because the query changed — including a change that DROPS a field the
    // payload still fakes. Recording the body lets a spec assert on the query directly and close
    // that hole; see "the client's real query asks Strapi for..." in the page-type spec. Under the
    // Sefaria source the request is a bodiless GET and this records ''.
    queries.push(route.request().postData() || '');
    await route.fulfill({
      status,
      contentType,
      body: rawBody !== undefined ? rawBody : JSON.stringify(payload),
    });
  });

  return { served, queries, requests, synthetic: true };
}

/**
 * Fail if the page never requested Strapi at all.
 *
 * The mirror image of the HAR suite's stale-fixture guard, catching the opposite failure. There the
 * risk is a request that misses the recording; here the payload always matches, so the danger is
 * that no request happens — `STRAPI_INSTANCE` unset server-side, an init script suppressing the
 * fetch (see e2e-tests/CLAUDE.md §3 on installOverlaySuppression), or a navigation that never
 * completed. Every one of those makes an absence assertion pass while testing nothing, and this
 * suite leans heavily on absence assertions.
 *
 * Call from test.afterEach.
 */
export function expectStrapiServed(handle) {
  if (handle?.served?.length) return;

  throw new Error(
    `The page never requested /api/strapi/** or /api/site-content/promotions, so no synthetic ` +
      `payload was delivered and any ` +
      `"not visible" assertion in this test passed without testing anything.\n\n` +
      `Usual causes:\n` +
      `  * SITE_CONTENT_SOURCE is "strapi" and STRAPI_LOCATION / STRAPI_PORT are unset in ` +
      `sefaria/local_settings.py, so templates/base.html renders STRAPI_INSTANCE = null and ` +
      `StrapiDataProvider never fetches (SITE_CONTENT_SOURCE = "sefaria" needs no Strapi);\n` +
      `  * the test used goToPageWithLang / goToPageWithUser, whose installOverlaySuppression() ` +
      `short-circuits this endpoint — synthetic Strapi specs must navigate with a bare page.goto ` +
      `(see e2e-tests/CLAUDE.md rule 22);\n` +
      `  * the navigation never happened or the page errored before React mounted.`,
  );
}
