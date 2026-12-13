/**
 * Dictionary entries read from the text model's API (`GET /api/tm/words/<word>[?ref=<segment ref>]`;
 * docs/text-data-model/new-apis.md in the repository root, "Lexicon"), used instead of `/api/words/<word>` when
 * {@link textModelApi} is on.
 *
 * The answer lists the entries in the old endpoint's order, each with only the fields the reader reads, and names an entry's
 * dictionary by index into `lexicons` (what the old answer repeats in every entry as `parent_lexicon_details`).
 * {@link entriesFromTm} gives the reader's own type, `LexiconEntryData[]`, equal to what the old path gives for the fields read
 * (`tm-words.tm-live.test.ts` compares the two against a server).
 *
 * @feature CON-043 Lexicon lookup and filtering
 * @feature CON-044 Dictionary entry rendering
 */
import { tmGet } from "~/lib/api/tm";
import type { AltHeadword, LexiconEntryData } from "./lookup";

/** A dictionary of a `/api/tm/words` answer. */
export interface TmLexicon {
  name: string;
  toLanguage: string;
  /** The categories of text the dictionary applies to, each joined with ", " ("Tanakh, Torah"); empty = any text. */
  textCategories?: string[];
  /** The title of the dictionary as a book of the library, when it is one. */
  indexTitle?: string;
  source?: string;
  sourceUrl?: string;
  attribution?: string;
  attributionUrl?: string;
}

/** An entry of a `/api/tm/words` answer. */
export interface TmWordEntry {
  /** Index into the answer's `lexicons`. */
  lexicon: number;
  headword: string;
  /** The entry's body as the dictionary stores it (senses, definition, morphology ...): its keys are the dictionary's own. */
  content: LexiconEntryData["content"];
  altHeadwords?: (string | AltHeadword)[];
  languageCode?: string;
  languageReference?: string;
  notes?: string;
  derivatives?: string;
  // BDB
  peculiar?: boolean;
  allCited?: boolean;
  ordinal?: string | number;
  occurrence?: boolean;
  occurrences?: string;
  brackets?: "all" | "first_word";
  headwordSuffix?: string;
}

/** `GET /api/tm/words/<word>`. */
export interface TmWordsResponse {
  word: string;
  /** The segment the word was selected in, when one was given. */
  ref?: string;
  lexicons: TmLexicon[];
  entries: TmWordEntry[];
}

/** Drops the keys whose value is undefined, so the model has exactly the keys the old answer has. */
function defined<T extends object>(o: T): T {
  return Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined)) as T;
}

/** The reader's entries from a text model answer. */
export function entriesFromTm(answer: TmWordsResponse): LexiconEntryData[] {
  const details = answer.lexicons.map((x) =>
    defined({
      name: x.name,
      to_language: x.toLanguage,
      text_categories: x.textCategories,
      index_title: x.indexTitle,
      source: x.source,
      source_url: x.sourceUrl,
      attribution: x.attribution,
      attribution_url: x.attributionUrl,
    }),
  );
  return answer.entries.map((e) =>
    defined({
      headword: e.headword,
      parent_lexicon: answer.lexicons[e.lexicon]!.name,
      content: e.content,
      alt_headwords: e.altHeadwords,
      language_code: e.languageCode,
      language_reference: e.languageReference,
      notes: e.notes,
      derivatives: e.derivatives,
      peculiar: e.peculiar,
      all_cited: e.allCited,
      ordinal: e.ordinal,
      occurrence: e.occurrence,
      occurrences: e.occurrences,
      brackets: e.brackets,
      headword_suffix: e.headwordSuffix,
      parent_lexicon_details: details[e.lexicon]!,
    }),
  );
}

/** The entries of `word` (already NFC), narrowed to the forms attested at `ref` when the word was selected in a text: one request. */
export async function fetchTmWords(word: string, ref: string | undefined, signal?: AbortSignal): Promise<LexiconEntryData[]> {
  return entriesFromTm(await tmGet<TmWordsResponse>(`words/${encodeURIComponent(word)}`, { ref }, { signal }));
}
