// @vitest-environment node
/**
 * Equivalence of the two paths against a live Django on the Postgres text model: for a spread of words and of places they are
 * selected in, the reader's entries built from `/api/words` equal those built from `/api/tm/words`
 * (docs/text-data-model/new-apis.md, rule 9). Skipped unless TM_LIVE names the server:
 *
 *   TM_LIVE=http://localhost:8000 PUBLIC_API_ORIGIN=http://localhost:8000 SEFARIA_API_ORIGIN=http://localhost:8000 \
 *     npx vitest run --project unit src/lib/lexicon/tm-words.tm-live.test.ts
 *
 * What is not compared, and why (listed in new-apis.md, "Differences from the old answers"): the fields of a stored entry and of
 * its lexicon that the reader does not read (`refs`, `quotes`, `prev_hw`, `next_hw`, `strong_number`, `language`,
 * `version_title` ...), which only the old answer sends. Everything `LexiconEntry` renders is compared, as is which entries
 * apply to a text's categories.
 */
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { http, passthrough } from "msw";
import { server } from "../../../test/msw/server";
import { setTextModelApiForTest } from "~/lib/api/tm";
import { makeQueryClient } from "~/lib/cache/query-client";
import { entriesForCategories, lexiconQueryOptions, type LexiconEntryData } from "./lookup";

const LIVE = process.env.TM_LIVE;

/** [word, the segment it is selected in (none = typed into the dictionary box), the categories of that text]. */
const CASES: [string, string | undefined, string[] | undefined][] = [
  ["בְּרֵאשִׁ֖ית", "Genesis 1:1", ["Tanakh", "Torah"]],
  ["בָּרָ֣א אֱלֹהִ֑ים", "Genesis 1:1", ["Tanakh", "Torah"]],
  ["אֱלֹהִ֑ים", "Genesis 1:1", ["Tanakh", "Torah"]],
  ["הָאָֽרֶץ", "Genesis 1:1", ["Tanakh", "Torah"]],
  ["יְהֹוָ֥ה", "Psalms 23:1", ["Tanakh", "Writings"]],
  ["רֹ֝עִ֗י", "Psalms 23:1", ["Tanakh", "Writings"]],
  ["שָׁלוֹם", "Proverbs 3:17", ["Tanakh", "Writings"]],
  ["חֲזוֹן֙", "Isaiah 1:1", ["Tanakh", "Prophets"]],
  ["שִׁ֥יר הַשִּׁירִ֖ים", "Song of Songs 1:1", ["Tanakh", "Writings"]],
  ["מֵאֵימָתַי", "Mishnah Berakhot 1:1", ["Mishnah", "Seder Zeraim"]],
  ["קוֹרִין", "Mishnah Berakhot 1:1", ["Mishnah", "Seder Zeraim"]],
  ["עם הארץ", "Mishnah Demai 2:2", ["Mishnah", "Seder Zeraim"]],
  ["מֵאֵימָתַי", "Berakhot 2a:1", ["Talmud", "Bavli", "Seder Zeraim"]],
  ["תַּנָּא", "Berakhot 2a:5", ["Talmud", "Bavli", "Seder Zeraim"]],
  ["אמר", "Berakhot 2a:1", ["Talmud", "Bavli", "Seder Zeraim"]],
  ["לא", "Berakhot 2a:1", ["Talmud", "Bavli", "Seder Zeraim"]],
  ["אבא", "Berakhot 2a:1", ["Talmud", "Bavli", "Seder Zeraim"]],
  ["בראשית", "Rashi on Genesis 1:1:1", ["Tanakh", "Rishonim on Tanakh", "Rashi", "Torah"]],
  ["אמר רבי יצחק", "Rashi on Genesis 1:1:1", ["Tanakh", "Rishonim on Tanakh", "Rashi", "Torah"]],
  ["יסוד", "Mishneh Torah, Foundations of the Torah 1:1", ["Halakhah", "Mishneh Torah", "Sefer Madda"]],
  ["ברוך", "Siddur Ashkenaz, Weekday, Shacharit, Preparatory Prayers, Modeh Ani 1", ["Liturgy", "Siddur"]],
  ["רבי", "Zohar, Bereshit 1:1", ["Kabbalah", "Zohar"]],
  ["הא לחמא", "Pesach Haggadah, Magid, Ha Lachma Anya 1", ["Liturgy", "Haggadah"]],
  // spellings that reach a form whose lookup is marked primary (its entries first), selected in the Talmud
  ["הא", "Berakhot 2a:1", ["Talmud", "Bavli", "Seder Zeraim"]],
  ["מאי", "Berakhot 2a:1", ["Talmud", "Bavli", "Seder Zeraim"]],
  ["שנאמר", "Berakhot 2a:1", ["Talmud", "Bavli", "Seder Zeraim"]],
  ["שור", "Bava Kamma 2a:1", ["Talmud", "Bavli", "Seder Nezikin"]], // no form of it attested there: every form
  ["חייב", "Bava Kamma 2a:1", ["Talmud", "Bavli", "Seder Nezikin"]],
  // typed into the dictionary box: no ref, no filter by categories
  ["אבא", undefined, undefined],
  ["אב", undefined, undefined],
  ["אָב", undefined, undefined],
  ["אור", undefined, undefined],
  ["שלום", undefined, undefined],
  ["רב", undefined, undefined],
  ["תורה", undefined, undefined],
  ["Am Ha'aretz", undefined, undefined],
  // typed spellings that reach a primary form
  ["היום", undefined, undefined],
  ["שור", undefined, undefined],
  ["הבית", undefined, undefined],
  ["טמא", undefined, undefined],
  ["ישראל", undefined, undefined],
  // forms of the Ben Yehuda dictionary (generated_by ben_yehuda_import)
  ["גולה", undefined, undefined],
  ["מְרִיקָה", undefined, undefined],
  ["הַשָּׂגָה", undefined, undefined],
  ["קקקקקק", undefined, undefined],
  ["hello", undefined, undefined],
];

const ENTRY = ["headword", "parent_lexicon", "content", "alt_headwords", "language_code", "language_reference", "notes", "derivatives", "peculiar", "all_cited", "ordinal", "occurrence", "occurrences", "brackets", "headword_suffix"] as const;
const DETAILS = ["name", "to_language", "text_categories", "index_title", "source", "source_url", "attribution", "attribution_url"] as const;
const pick = (o: object, keys: readonly string[]) => Object.fromEntries(keys.filter((k) => k in o).map((k) => [k, (o as Record<string, unknown>)[k]]));
/** What the reader reads of an entry (`LexiconEntryData`; src/ui/LexiconEntry). */
const readPart = (e: LexiconEntryData) => ({ ...pick(e, ENTRY), parent_lexicon_details: pick(e.parent_lexicon_details, DETAILS) });

async function bothWays(word: string, ref: string | undefined): Promise<{ old: LexiconEntryData[]; now: LexiconEntryData[] }> {
  setTextModelApiForTest(false);
  const old = await makeQueryClient().fetchQuery(lexiconQueryOptions(word, ref));
  setTextModelApiForTest(true);
  const now = await makeQueryClient().fetchQuery(lexiconQueryOptions(word, ref));
  return { old, now };
}

describe.skipIf(!LIVE)("dictionary entries: /api/tm/words against /api/words", () => {
  beforeEach(() => server.use(http.all(`${LIVE}/*`, () => passthrough())));
  afterEach(() => setTextModelApiForTest(undefined));

  let found = 0;
  const dictionaries = new Set<string>();

  it.each(CASES)("%s in %s", async (word, ref, categories) => {
    const { old, now } = await bothWays(word, ref);
    // the same entries in the same order, equal in every field read
    expect(now.map(readPart)).toEqual(old.map(readPart));
    // the new model holds nothing but those fields
    for (const e of now) expect(Object.keys(e).filter((k) => k !== "parent_lexicon_details" && !(ENTRY as readonly string[]).includes(k))).toEqual([]);
    // the entries shown for this text
    expect(entriesForCategories(now, categories).map(readPart)).toEqual(entriesForCategories(old, categories).map(readPart));
    found += now.length;
    for (const e of now) dictionaries.add(e.parent_lexicon);
  });

  it("the words compared found entries of every dictionary that has word forms", () => {
    expect(found).toBeGreaterThan(60);
    for (const name of ["BDB Augmented Strong", "BDB Dictionary", "Jastrow Dictionary", "Klein Dictionary", "Halachic Terminology", "Ben Yehuda Dictionary"]) expect(dictionaries, name).toContain(name);
  });
});
