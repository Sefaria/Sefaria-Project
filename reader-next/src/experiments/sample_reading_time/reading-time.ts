/** Words per minute for an estimate: an unhurried adult reader (English), slower for vocalised Hebrew and Aramaic. */
export const WPM = { primary: 150, translation: 220 } as const;

/** The words in a segment's HTML (tags, entities and cantillation marks are not words). */
export function wordCount(html: string | undefined): number {
  if (!html) return 0;
  const text = html
    .replace(/<[^>]*>/g, " ")
    .replace(/&[a-z#0-9]+;/gi, " ")
    .replace(/[֑-ׇ]/g, "");
  return text.split(/[\s־—-]+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;
}

export interface Estimate {
  primaryWords: number;
  translationWords: number;
  /** Whole minutes, at least 1 when there is any text; null when that side has none. */
  primaryMinutes: number | null;
  translationMinutes: number | null;
}

export function estimate(segments: readonly { primary?: string; translation?: string }[]): Estimate {
  const primaryWords = segments.reduce((n, s) => n + wordCount(s.primary), 0);
  const translationWords = segments.reduce((n, s) => n + wordCount(s.translation), 0);
  const minutes = (words: number, wpm: number) => (words ? Math.max(1, Math.round(words / wpm)) : null);
  return { primaryWords, translationWords, primaryMinutes: minutes(primaryWords, WPM.primary), translationMinutes: minutes(translationWords, WPM.translation) };
}
