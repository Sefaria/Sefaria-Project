/**
 * The newsletter sign-up page's words, by the site's Weblate keys ("newsletter_sign_up_page.*" and a few "common.*"). strings.gen.json is
 * copied from the site's own files by scripts/gen-newsletter-strings.mjs. Imported only by that page's chunk.
 *
 * @feature STA-012 Educators, Word-by-Word, newsletter and sponsorship pages
 */
import { Fragment, type ReactNode } from "react";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import STRINGS from "./strings.gen.json";

export type NewsletterStringKey = keyof typeof STRINGS;

/** A string in both languages. */
export const bi = (id: NewsletterStringKey): { en: string; he: string } => STRINGS[id];

/** `t("newsletter_sign_up_page.submit")` in the interface language: for attributes, and for text. */
export function useNewsletterStrings(): (id: NewsletterStringKey) => string {
  const lang = useInterfaceLang() === "hebrew" ? "he" : "en";
  return (id) => STRINGS[id][lang];
}

/** A string whose `{slots}` are bold words or buttons: the whole sentence stays one string, so each language keeps its own word order. */
export function SlotText({ id, slots }: { id: NewsletterStringKey; slots: Record<string, ReactNode> }) {
  const parts = useNewsletterStrings()(id).split(/\{(\w+)\}/);
  return <>{parts.map((part, i) => <Fragment key={i}>{i % 2 ? slots[part] : part}</Fragment>)}</>;
}
