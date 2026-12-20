// Interface text for feature specs. A spec writes interface text as its Weblate key
// ("area.element.role"); a step looks the key up in the interface language, so a wording
// change in Weblate does not break the story. A quoted string that is not a key stays text.
import { LANGUAGES } from '../globals';

const keyedEn: Record<string, string> = require('../../static/js/sefaria/i18n/interface/en.json');
const keyedHe: Record<string, string> = require('../../static/js/sefaria/i18n/interface/he.json');

export type Params = Record<string, string | number>;

/** True when `text` is a key of the interface string files (not merely shaped like one). */
export function isInterfaceKey(text: string): boolean {
  return Object.prototype.hasOwnProperty.call(keyedEn, text);
}

/** The text of a key in the interface language, with {placeholders} filled from `params`.
 *  Text that is not a key is returned as it is. Hebrew falls back to English like the site does. */
export function interfaceText(text: string, language: string, params: Params = {}): string {
  if (!isInterfaceKey(text)) return text;
  const map = language === LANGUAGES.HE ? keyedHe : keyedEn;
  const value = map[text] ?? keyedEn[text];
  return Object.entries(params).reduce((s, [name, v]) => s.split(`{${name}}`).join(String(v)), value);
}

export const escapeRegExp = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

const PLACEHOLDER = /^\{[a-z_]+\}$/;
/** An unfilled placeholder: any text on the same line. */
const OPEN = '[^\\n]+';

/** The regex source of a key's text, an unfilled {placeholder} standing for any text on the line. */
function sourceOf(filled: string): { source: string; open: boolean } {
  const parts = filled.split(/(\{[a-z_]+\})/);
  return {
    source: parts.map((part) => (PLACEHOLDER.test(part) ? OPEN : escapeRegExp(part))).join(''),
    open: parts.some((part) => PLACEHOLDER.test(part)),
  };
}

/** A pattern for a key's text on the page. A {placeholder} left unfilled (a time, say) matches
 *  any text, and then the pattern must match the whole line, and must not match a line that is
 *  a sibling key's text: "Last updated {time}" does not match "Last updated {time} by you",
 *  which an open {time} alone would. Without one it finds the text inside a line. */
export function interfacePattern(key: string, language: string, params: Params = {}): RegExp {
  const filled = interfaceText(key, language, params);
  const { source, open } = sourceOf(filled);
  if (!open) return new RegExp(source);
  // A sibling key (same family, "a.b.*") whose text this pattern would also take is ruled out,
  // unless the sibling's pattern also takes this key's text (then the sibling is the looser one).
  const family = key.slice(0, key.lastIndexOf('.') + 1);
  const sampleOf = (text: string) => text.replace(/\{[a-z_]+\}/g, 'x');
  const own = new RegExp(`^${source}$`);
  const ownSample = sampleOf(filled);
  const excluded = Object.keys(keyedEn)
    .filter((k) => k !== key && k.startsWith(family) && !k.slice(family.length).includes('.'))
    .map((k) => interfaceText(k, language))
    .filter((text) => own.test(sampleOf(text)) && !new RegExp(`^${sourceOf(text).source}$`).test(ownSample))
    .map((text) => sourceOf(text).source);
  return new RegExp(`^${excluded.map((sibling) => `(?!${sibling}$)`).join('')}${source}$`);
}

/** The patterns for every key that starts with `prefix.` (a family of keys, such as the
 *  last-updated sentences). */
export function interfacePatternsUnder(prefix: string, language: string): RegExp[] {
  const keys = Object.keys(keyedEn).filter((k) => k.startsWith(prefix + '.') && !k.endsWith('.url'));
  if (!keys.length) throw new Error(`No interface strings start with "${prefix}."`);
  return keys.map((k) => interfacePattern(k, language));
}

/** The text that stands where `{name}` is in a key's text, taken from a line as shown on the page
 *  (null when the line is not that key's text). */
export function placeholderValue(key: string, language: string, name: string, line: string): string | null {
  const template = interfaceText(key, language);
  const source = template
    .split(/(\{[a-z_]+\})/)
    .map((part) => (part === `{${name}}` ? `(${OPEN})` : PLACEHOLDER.test(part) ? OPEN : escapeRegExp(part)))
    .join('');
  const match = new RegExp(`^${source}$`).exec(line.trim());
  return match ? match[1] : null;
}
