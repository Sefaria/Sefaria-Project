import type { VersionMeta } from "~/lib/text/model";

export interface ChangeTranslationInput {
  categories?: readonly string[];
  availableVersions?: readonly Pick<VersionMeta, "versionTitle" | "isSource">[];
  translationVersion?: Pick<VersionMeta, "versionTitle">;
}

/**
 * Whether the header offers "Change translation" beside the translation's name (master's ReaderPanel.getTranslation, #4279): the
 * translation on screen is one of the text's own and there is another to change to. Never in the Siddurim (Liturgy > Siddur), whose
 * other "translations" are not alternatives; the name still shows there. Hebrew-only text shows no name, so no link either (the caller).
 *
 * @feature TXD-064 Change translation link
 */
export function canChangeTranslation({ categories, availableVersions = [], translationVersion }: ChangeTranslationInput): boolean {
  if (!translationVersion || categories?.at(-1) === "Siddur") return false;
  const translations = availableVersions.filter((v) => !v.isSource);
  return translations.length > 1 && translations.some((v) => v.versionTitle === translationVersion.versionTitle);
}
