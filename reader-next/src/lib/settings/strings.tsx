/**
 * The settings pages' words, by the site's Weblate keys ("developer.*", "assistant_settings.*", "account_settings.*"). strings.gen.json
 * is copied from the site's own files by scripts/gen-settings-strings.mjs, so a changed translation is one command away. Imported only by
 * the settings routes: it is too big for a page that does not show settings.
 *
 * @feature ACC-003 Account settings
 */
import { Fragment, type ReactNode } from "react";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import STRINGS from "./strings.gen.json";

export type StringKey = keyof typeof STRINGS;
/** A value for a `{name}` in a string: the same in both languages, or one for each. */
export type StringParam = string | number | { en: string; he: string };
export type StringParams = Record<string, StringParam>;

/** A string in both languages, its `{name}`s filled. */
export function bi(id: StringKey, params: StringParams = {}): { en: string; he: string } {
  const fill = (lang: "en" | "he") =>
    Object.entries(params).reduce((s, [name, v]) => s.split(`{${name}}`).join(String(typeof v === "object" ? v[lang] : v)), STRINGS[id][lang]);
  return { en: fill("en"), he: fill("he") };
}

/** `t("developer.common.cancel.button")` in the interface language: for attributes, and for text. */
export function useStrings(): (id: StringKey, params?: StringParams) => string {
  const lang = useInterfaceLang() === "hebrew" ? "he" : "en";
  return (id, params) => bi(id, params)[lang];
}

/** A string whose `{slots}` are links, bold words or names: the whole sentence stays one string, so each language keeps its own word order. */
export function SlotText({ id, slots }: { id: StringKey; slots: Record<string, ReactNode> }) {
  const parts = useStrings()(id).split(/\{(\w+)\}/);
  return <>{parts.map((part, i) => <Fragment key={i}>{i % 2 ? slots[part] : part}</Fragment>)}</>;
}
