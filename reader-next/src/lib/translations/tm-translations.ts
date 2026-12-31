/**
 * The translations page's list read from the text model's API (`GET /api/tm/translations/<lang>`;
 * docs/text-data-model/new-apis.md in the repository root, "Text"), used instead of `/api/texts/translations/<lang>` when
 * {@link textModelApi} is on.
 *
 * The answer is the old one's grouping (corpus → second category → texts, in the old order) with only what the page reads of a
 * text: its title, the URL it links to and the first number of its index's `order`. {@link translationsFromTm} gives the reader's
 * own type, `RawTranslations`, so `buildTranslationsPage` builds the same `TranslationsPageModel` (`tm-translations.tm-live.test.ts`
 * compares the two against a server).
 *
 * @feature LIB-020 Translations by language page
 * @feature LIB-021 Translations page backend and SEO
 */
import { tmGet } from "~/lib/api/tm";
import type { RawTranslations } from "./translations-page";

/** A text of a `/api/tm/translations/<lang>` answer. */
export interface TmTranslationItem {
  title: string;
  /** The reader at the text's first section in that translation, or a bundled commentator's category page (`/texts/...`). */
  url: string;
  /** The first number of the index's `order`, when it has one. */
  order?: number;
}

/** `GET /api/tm/translations/<lang>`. */
export interface TmTranslationsResponse {
  lang: string;
  /** corpus → second-level category ("Uncategorized" when the text has only one) → texts. */
  corpora: Record<string, Record<string, TmTranslationItem[]>>;
}

/** The old answer's shape from a text model answer (`order` back to a list: only its first number is read). */
export function translationsFromTm(answer: TmTranslationsResponse): RawTranslations {
  const out: RawTranslations = {};
  for (const [corpus, categories] of Object.entries(answer.corpora)) {
    out[corpus] = {};
    for (const [category, texts] of Object.entries(categories)) {
      out[corpus]![category] = texts.map((t) => (t.order === undefined ? { title: t.title, url: t.url } : { title: t.title, url: t.url, order: [t.order] }));
    }
  }
  return out;
}

/** The texts with a version in `lang` (one of the page's slugs): one request. */
export async function fetchTmTranslations(lang: string, signal?: AbortSignal): Promise<RawTranslations> {
  return translationsFromTm(await tmGet<TmTranslationsResponse>(`translations/${encodeURIComponent(lang)}`, {}, { signal }));
}
