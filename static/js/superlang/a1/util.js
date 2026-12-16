// Small helpers for concept a1 (no window/document at module level: the server bundle imports this).
import Sefaria from '../../sefaria/sefaria';

export const heUI = () => Sefaria.interfaceLang === 'hebrew';

// Interface string in the site language. The POC keeps its copy here instead of the shared string files.
export const t = (en, he) => (heUI() ? he : en);

// The language codes on a Show control, as ReaderPanel.setOption('language', …) takes them.
export const SHOW_OPTIONS = () => [
  { value: 'hebrew', label: t('Source', 'מקור') },
  { value: 'english', label: t('Translation', 'תרגום') },
  { value: 'bilingual', label: t('Both', 'מקור ותרגום') },
];

const stripHtml = (s) =>
  s
    .replace(/<i class="footnote">[\s\S]*?<\/i>/g, '')
    .replace(/<sup[^>]*>[\s\S]*?<\/sup>/g, '')
    .replace(/<[^>]+>/g, '')
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/\s+/g, ' ')
    .trim();

// First non-empty segment of a version's text, as plain text, for a one-line preview.
export const previewText = (text) => {
  if (typeof text === 'string') {
    return stripHtml(text);
  }
  if (Array.isArray(text)) {
    for (const part of text) {
      const s = previewText(part);
      if (s) {
        return s;
      }
    }
  }
  return '';
};

export const versionName = (v) =>
  heUI()
    ? v.shortVersionTitleInHebrew || v.versionTitleInHebrew || v.shortVersionTitle || v.versionTitle
    : v.shortVersionTitle || v.versionTitle;

// A language by its own name, then by the site language's name for it.
export const nativeLangName = (code) => Sefaria.ISOMap?.[code]?.nativeName || code;
export const uiLangName = (code) => Sefaria.translateISOLanguageName(code);

export const isRtlLang = (code) => ['he', 'yi', 'ar', 'fa', 'jrb'].includes(code);

// Versions sorted the way the reader picks a default: highest priority first.
export const byPriority = (a, b) => (b.priority || 0) - (a.priority || 0);

export const BOOKS_WITH_ALIYOT = [
  'Genesis',
  'Exodus',
  'Leviticus',
  'Numbers',
  'Deuteronomy',
  'Onkelos Genesis',
  'Onkelos Exodus',
  'Onkelos Leviticus',
  'Onkelos Numbers',
  'Onkelos Deuteronomy',
];

// Does the first segment of the shown text carry this kind of mark (vowels, cantillation)?
export const sampleHas = (data, key, re) => {
  let sample = data?.[key];
  while (Array.isArray(sample)) {
    sample = sample[0];
  }
  return typeof sample === 'string' && re.test(sample);
};

// Sefaria.setVersionPreference also saves to the profile, which answers 403 for a logged-out reader;
// then keep the preference for this visit only.
export const setTranslationPreferenceFor = (ref, versionTitle) => {
  if (Sefaria._uid) {
    Sefaria.setVersionPreference(ref, versionTitle, 'en');
    return;
  }
  const corpus = Sefaria.index(Sefaria.parseRef(ref).index)?.corpus;
  if (corpus) {
    Sefaria.versionPreferences = Sefaria.versionPreferences.update(corpus, versionTitle, 'en');
  }
};
