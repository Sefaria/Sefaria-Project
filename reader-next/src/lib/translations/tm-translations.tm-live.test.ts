// @vitest-environment node
/**
 * Equivalence of the two paths against a live Django on the Postgres text model: for every language that has a translations page,
 * the page's model built from `/api/texts/translations/<lang>` equals the one built from `/api/tm/translations/<lang>`, with the
 * same catalog (docs/text-data-model/new-apis.md, rule 9). Skipped unless TM_LIVE names the server:
 *
 *   TM_LIVE=http://localhost:8000 PUBLIC_API_ORIGIN=http://localhost:8000 SEFARIA_API_ORIGIN=http://localhost:8000 \
 *     npx vitest run --project unit src/lib/translations/tm-translations.tm-live.test.ts
 *
 * Not compared (listed in new-apis.md, "Differences from the old answers"): `versionTitle` and `rtlLanguage` of a text and the
 * numbers of its `order` after the first, which only the old answer sends and the page never reads.
 */
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { http, passthrough } from "msw";
import { server } from "../../../test/msw/server";
import { setTextModelApiForTest } from "~/lib/api/tm";
import type { TocNode } from "~/lib/catalog/toc";
import { TRANSLATION_LANGUAGES, buildTranslationsPage, fetchTranslations, type RawTranslations } from "./translations-page";

const LIVE = process.env.TM_LIVE;

/** What the page reads of the old answer: a text's title, link and the first number of its order. */
const readPart = (raw: RawTranslations) =>
  Object.fromEntries(
    Object.entries(raw).map(([corpus, categories]) => [
      corpus,
      Object.fromEntries(Object.entries(categories).map(([category, texts]) => [category, texts.map((t) => ({ title: t.title, url: t.url, order: t.order?.[0] }))])),
    ]),
  );

describe.skipIf(!LIVE)("translations page: /api/tm/translations against /api/texts/translations", () => {
  let tree: TocNode[] = [];
  beforeEach(async () => {
    server.use(http.all(`${LIVE}/*`, () => passthrough()));
    if (!tree.length) tree = (await (await fetch(`${LIVE}/api/index`)).json()) as TocNode[];
  });
  afterEach(() => setTextModelApiForTest(undefined));

  let texts = 0;
  it.each(Object.keys(TRANSLATION_LANGUAGES))("%s", async (lang) => {
    setTextModelApiForTest(false);
    const old = await fetchTranslations(lang);
    setTextModelApiForTest(true);
    const now = await fetchTranslations(lang);
    // the same texts in the same groups and order, with the same links
    expect(readPart(now)).toEqual(readPart(old));
    // and the same page
    expect(buildTranslationsPage(tree, now, lang, null)).toEqual(buildTranslationsPage(tree, old, lang, null));
    texts += Object.values(now).flatMap((c) => Object.values(c).flat()).length;
  });

  it("the languages compared list texts", () => expect(texts).toBeGreaterThan(300));
});
