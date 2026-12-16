// Shared helpers for concept b1 ("The Living Glyph").
import Sefaria from '../../sefaria/sefaria';

export const isHebrewInterface = () => Sefaria.interfaceLang === 'hebrew';

// Interface string: English or Hebrew, by the site language.
export const L = (en, he) => (isHebrewInterface() ? he : en);

export const LAYOUTS = ['stacked', 'heRight', 'heLeft'];

// Names of the two halves of a text, for labels ("Hebrew and English, stacked").
export function textLanguageNames(data) {
  const family = (data && data.translationLang) || 'english';
  const translation = family.charAt(0).toUpperCase() + family.slice(1);
  return { source: 'Hebrew', translation };
}

// Which cells are filled for a reader/book `language` setting.
export const cellsFor = (language) => ({ en: language !== 'hebrew', he: language !== 'english' });

// Accessible description of a text tile, e.g. "Hebrew and English, side by side, Hebrew on the right".
export function describeText(language, layout, names = textLanguageNames()) {
  if (isHebrewInterface()) {
    if (language === 'hebrew') return 'מקור בלבד';
    if (language === 'english') return 'תרגום בלבד';
    if (layout === 'heRight') return 'מקור ותרגום, זה לצד זה, המקור מימין';
    if (layout === 'heLeft') return 'מקור ותרגום, זה לצד זה, המקור משמאל';
    return 'מקור ותרגום, זה מעל זה';
  }
  const { source, translation } = names;
  if (language === 'hebrew') return `${source} only`;
  if (language === 'english') return `${translation} only`;
  if (layout === 'heRight') return `${source} and ${translation}, side by side, ${source} on the right`;
  if (layout === 'heLeft') return `${source} and ${translation}, side by side, ${source} on the left`;
  return `${source} and ${translation}, stacked`;
}

// Short form for a summary line, e.g. "Hebrew with English".
export function summarizeText(language, names = textLanguageNames()) {
  if (isHebrewInterface()) {
    return language === 'hebrew' ? 'מקור בלבד' : language === 'english' ? 'תרגום בלבד' : 'מקור עם תרגום';
  }
  const { source, translation } = names;
  return language === 'hebrew'
    ? `${source} only`
    : language === 'english'
      ? `${translation} only`
      : `${source} with ${translation}`;
}

// The site path to return to after switching the site language.
export function interfaceHref(lang) {
  let next = '/';
  try {
    next = Sefaria.util.currentPath();
  } catch (e) {
    next = '/';
  }
  return `/interface/${lang}?next=${encodeURIComponent(next)}`;
}

// Plain text of a version's first segment (footnotes dropped), for 1:1 previews.
export function plainText(html) {
  let value = html;
  while (Array.isArray(value)) {
    value = value.find((v) => (Array.isArray(v) ? v.length : !!v)) || '';
  }
  if (!value) return '';
  if (typeof DOMParser === 'undefined') return String(value).replace(/<[^>]+>/g, ' ');
  const spaced = String(value).replace(/<br\s*\/?>/gi, ' ');
  const doc = new DOMParser().parseFromString(`<div>${spaced}</div>`, 'text/html');
  doc.querySelectorAll('sup, i.footnote, .footnote').forEach((n) => n.remove());
  return (doc.body.textContent || '').replace(/\s+/g, ' ').trim();
}

// Move focus within a radiogroup with the arrow keys, choosing as it goes (like native radios).
export function onRadioKeyDown(e, onPick) {
  const keys = isHebrewInterface()
    ? { next: ['ArrowDown', 'ArrowLeft'], prev: ['ArrowUp', 'ArrowRight'] }
    : { next: ['ArrowDown', 'ArrowRight'], prev: ['ArrowUp', 'ArrowLeft'] };
  const step = keys.next.includes(e.key) ? 1 : keys.prev.includes(e.key) ? -1 : 0;
  if (!step) return;
  e.preventDefault();
  e.stopPropagation();
  const radios = Array.from(e.currentTarget.closest('[role="radiogroup"]').querySelectorAll('[role="radio"]'));
  const i = radios.indexOf(e.currentTarget);
  const target = radios[(i + step + radios.length) % radios.length];
  target.focus();
  onPick(target.getAttribute('data-value'));
}
