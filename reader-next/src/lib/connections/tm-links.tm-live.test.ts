// @vitest-environment node
/**
 * Equivalence of the two ways the reader gets its connections, against a live server on the Postgres text model: the old path
 * (`/api/links/<section>`: every link, counted and filtered here) and the text model's (`/api/tm/links/...`, tm-links.ts). For a spread
 * of book types each reader value is built both ways and compared whole: the dots, the sidebar's summary, the list for a filter, the
 * text of the linked passages.
 *
 *   TM_LIVE=http://localhost:8000 PUBLIC_API_ORIGIN=http://localhost:8000 SEFARIA_API_ORIGIN=http://localhost:8000 \
 *     npx vitest run --project unit src/lib/connections/tm-links.tm-live.test.ts
 *
 * Runs in the node environment: there the API origin is read from the environment (config.ts), as on the server. Skipped without TM_LIVE. Differences that remain are listed in docs/text-data-model/new-apis.md; the one handled here is `turned`.
 */
import { beforeEach, describe, expect, it } from "vitest";
import { http, passthrough } from "msw";
import { server } from "../../../test/msw/server";
import { fetchPassage } from "~/lib/text/queries";
import { loadRefFor, segmentsInRef } from "~/lib/text/segments-in-ref";
import { filterLinks, linksForRefs, makeIndexLookup, sortLinks, withoutEssays, type RelatedLink } from "./links";
import { fetchSectionLinks, linkCountsBySegment } from "./queries";
import { essaysFor, linkSummary } from "./summary";
import { countsBySegment, fetchLinkCounts, fetchLinkList, fetchLinksIntoBook, filterParams, refOfSelection, representativeLinks, summaryForSelection, type LinkCounts } from "./tm-links";

const LIVE = process.env.TM_LIVE;

const SECTIONS: [ref: string, baseCategory: string][] = [
  ["Genesis 1", "Tanakh"],
  ["Psalms 23", "Tanakh"],
  ["Berakhot 2a", "Talmud"],
  ["Mishnah Berakhot 1", "Mishnah"],
  ["Rashi on Genesis 1:1", "Commentary"],
  ["Tosafot on Berakhot 2a:1", "Commentary"],
  ["Shulchan Arukh, Orach Chayim 1", "Halakhah"],
  ["Mishneh Torah, Foundations of the Torah 1", "Halakhah"],
  ["Pesach Haggadah, Kadesh", "Liturgy"],
  ["Zohar, Bereshit 1", "Kabbalah"],
  ["Bereshit Rabbah 1", "Midrash"],
  ["Jastrow, אַבָּא I", "Reference"],
  ["Steinsaltz on Berakhot 2a", "Commentary"],
  ["Sefer HaChinukh 1", "Halakhah"],
];

/** What the reader reads of a link (inventory 3.13; `sourceHasEn` only as the summary's per-book flag, compared there); `compDate`, `heTitle`, `inline_reference` and `ref` have no reader. */
const READ = ["_id", "index_title", "category", "type", "anchorRef", "anchorRefExpanded", "sourceRef", "sourceHeRef", "anchorVerse", "commentaryNum", "collectiveTitle", "displayedText", "anchorVersion"] as const;
const read = (l: RelatedLink) => Object.fromEntries(READ.filter((k) => l[k] !== undefined).map((k) => [k, l[k]]));

/**
 * The old rows of a section as they should have been. The old read decides which end of a link is the anchor by a string prefix
 * ("Genesis 1" is a prefix of "Genesis 12:3"), so a link stored from Genesis 12:3 to Genesis 1:5 comes anchored in chapter 12, where
 * the reader never shows it. The text model anchors it at the end that lies in the section. Such a row is replaced here by the new
 * read's row for the same link, after checking that it is the same link turned round.
 */
async function oldRows(section: string, counts: LinkCounts): Promise<{ rows: RelatedLink[]; turned: Set<string> }> {
  const inSection = new Set(counts.segments);
  const old = await fetchSectionLinks(section);
  const misplaced = old.filter((l) => !l.anchorRefExpanded.some((r) => inSection.has(r)));
  const turned = new Set<string>();
  if (!misplaced.length) return { rows: old, turned };
  const own = new Map((await fetchLinksIntoBook(section, counts.book)).map((l) => [l._id, l]));
  const rows = old.flatMap((l) => {
    if (l.anchorRefExpanded.some((r) => inSection.has(r))) return [l];
    const now = own.get(l._id);
    if (!now) return []; // a link that does not belong to this section at all
    expect([now.sourceRef, now.anchorRef]).toEqual([l.anchorRef, l.sourceRef]);
    turned.add(l._id);
    return [now];
  });
  return { rows, turned };
}

describe.skipIf(!LIVE)("connections: /api/tm/links against /api/links", () => {
  beforeEach(() => server.use(http.all(`${LIVE}/*`, () => passthrough())));

  it.each(SECTIONS)("%s: dots, summary and lists", async (section, baseCategory) => {
    const counts = await fetchLinkCounts(section);
    const { rows: old, turned } = await oldRows(section, counts);
    const inSection = new Set(counts.segments);

    // the dots, without a filter and under each kind of filter
    const names = [...new Set(old.map((l) => l.collectiveTitle.en))].slice(0, 6);
    const filters = [[], ["Commentary"], ["Quoting Commentary"], ["Talmud"], ["Midrash"], ...names.map((n) => [n]), ...names.slice(0, 2).map((n) => [`${n}|Quoting`]), ["Nothing|Essay"]];
    for (const filter of filters) {
      const was = Object.fromEntries(Object.entries(linkCountsBySegment(old, filter, makeIndexLookup(undefined, old))).filter(([ref]) => inSection.has(ref)));
      expect(countsBySegment(counts, filter), `dots of ${section} under ${JSON.stringify(filter)}`).toEqual(was);
    }

    // essays (the version on screen decides which show: every answer the old rows give for these three)
    for (const shown of [{}, { en: "ALL" }, { en: old.find((l) => l.anchorVersion)?.anchorVersion?.title }]) {
      expect(essaysFor(representativeLinks(counts), shown)).toEqual(essaysFor(old, shown));
    }

    // the summary of: the whole section, its first verse, a verse in the middle, a run of three verses
    const segs = counts.segments;
    const mid = segs[Math.floor(segs.length / 2)]!;
    const selections = [segs, [segs[0]!], [mid], segs.slice(0, 3)].filter((s) => s.length);
    for (const selected of selections) {
      const narrower = selected.length < segs.length;
      const ctx = { catalog: undefined, baseCategory, narrowerThanSection: narrower, hebrew: false };
      const was = linkSummary(linksForRefs(old, selected), { ...ctx, sectionLinks: old });
      const ref = refOfSelection(counts, selected, section);
      const range = selected.length > 1 && narrower ? await fetchLinkCounts(ref) : undefined;
      expect(summaryForSelection(counts, selected, ctx, range), `summary of ${ref}`).toEqual(was);
    }

    // the list of the first verse (and of the run of three) for its three largest books, a category, in both orders
    const lookup = makeIndexLookup(undefined, old);
    for (const selected of [[segs[0]!], segs.slice(0, 3)].filter((s) => s.length)) {
      const mine = linksForRefs(old, selected);
      const top = linkSummary(mine, { catalog: undefined, baseCategory }).flatMap((c) => c.books).sort((a, b) => b.count - a.count).slice(0, 3);
      const listFilters = [...top.map((b) => (b.category === "Quoting Commentary" ? `${b.book}|Quoting` : b.book)), "Commentary", "Tanakh"];
      for (const [i, filter] of listFilters.entries()) {
        const hebrew = i % 2 === 1;
        const was = sortLinks(filterLinks(withoutEssays(mine), [filter], lookup), hebrew);
        const ref = refOfSelection(counts, selected, section);
        const now = await fetchLinkList({ ref, ...filterParams(filter, makeIndexLookup(undefined, counts.books)), hebrew, limit: 1000 });
        expect(now.total, `list ${ref} ${filter}`).toBe(was.length);
        expect(now.links.map((l) => l._id), `order of ${ref} ${filter} (hebrew ${hebrew})`).toEqual(was.map((l) => l._id));
        // a turned row is the new read's own
        expect(now.links.filter((l) => !turned.has(l._id)).map(read)).toEqual(was.filter((l) => !turned.has(l._id)).map(read));
      }
    }
  });

  it.each([
    ["Genesis 1:1", "Rashi"],
    ["Genesis 1:1", "Talmud"],
    ["Genesis 1:1", "Midrash"],
    ["Genesis 1:1", "Halakhah"],
    ["Genesis 1:31", "Tanakh"],
    ["Berakhot 2a:1", "Commentary"],
    ["Berakhot 2a:1", "Tanakh"],
    ["Mishnah Berakhot 1:1", "Talmud"],
    ["Shulchan Arukh, Orach Chayim 1:1", "Commentary"],
    ["Pesach Haggadah, Kadesh 2", "Tanakh"],
  ])("%s, %s: the text of the linked passages", async (ref, name) => {
    const { links } = await fetchLinkList({ ref, name, limit: 12, text: true });
    expect(links.length).toBeGreaterThan(0);
    let compared = 0;
    for (const l of links) {
      if (l.text === null) continue; // the server does not serve this one (a dictionary entry): the reader asks the text API
      // what ConnectionsPane builds from the passage of the link's section
      const passage = await fetchPassage(loadRefFor(l.sourceRef), {});
      const segs = segmentsInRef(passage, l.sourceRef);
      const side = (which: "primary" | "translation") => {
        const parts = segs.map((s) => s[which]).filter((h): h is string => Boolean(h));
        const version = which === "primary" ? passage.primaryVersion : passage.translationVersion;
        return parts.length && version ? { parts, lang: version.actualLanguage, dir: version.direction, versionTitle: version.versionTitle } : undefined;
      };
      const was = { primary: side("primary"), translation: side("translation") };
      expect({ primary: l.text?.primary, translation: l.text?.translation }, `text of ${l.sourceRef}`).toEqual(was);
      compared++;
    }
    expect(compared).toBeGreaterThan(0);
  });

  it("linked panels: a section's links into one book are the old rows of that book", async () => {
    const counts = await fetchLinkCounts("Genesis 1");
    const { rows: old } = await oldRows("Genesis 1", counts);
    const now = await fetchLinksIntoBook("Genesis 1", "Rashi on Genesis");
    const was = old.filter((l) => l.index_title === "Rashi on Genesis" && l.type !== "essay");
    expect(now.map(read).sort((a, b) => String(a._id).localeCompare(String(b._id)))).toEqual(was.map(read).sort((a, b) => String(a._id).localeCompare(String(b._id))));
  });
});
