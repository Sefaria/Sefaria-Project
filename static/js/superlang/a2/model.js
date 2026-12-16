// Concept a2: what each chip shows and changes, for the reader and the book page.
// Pure functions of panel settings + version data; the chips render whatever this returns.
import Sefaria from '../../sefaria/sefaria';
import { layoutOptions, layoutLabels } from '../../constants';
import { isHe, t } from './ui';

export const TORAH_BOOKS = [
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
// eslint-disable-next-line no-misleading-character-class -- Hebrew points are matched on purpose
const VOWELS_RE = /[ְ-׃ׇ]/;
const CANTILLATION_RE = /[֑-֯]/;

export const shortTitle = (v) => {
  if (!v) {
    return '';
  }
  const en = v.shortVersionTitle || v.versionTitle || '';
  return isHe() ? v.shortVersionTitleInHebrew || v.versionTitleInHebrew || en : en;
};
// Language name in the interface language ("English" / "אנגלית").
export const langName = (code) => (code ? Sefaria.translateISOLanguageName(code) : '');
// Language name in that language ("Español").
export const nativeName = (code) => (code ? Sefaria.translateISOLanguageCode(code, true) : '');

export const showLabel = (language, short) =>
  language === 'hebrew'
    ? t('Source', 'מקור')
    : language === 'english'
      ? t('Translation', 'תרגום')
      : short
        ? t('Both', 'שניהם')
        : t('Source + Translation', 'מקור ותרגום');

const layoutKeyFor = (category) =>
  category === 'Tanakh' || category === 'Talmud' ? `layout${category}` : 'layoutDefault';

const sampleHas = (data, re, key) => {
  let sample = data?.[key];
  while (Array.isArray(sample)) {
    sample = sample[0];
  }
  return typeof sample === 'string' && re.test(sample);
};

/**
 * input: {
 *   surface: 'reader' | 'book', language, setLanguage, settings, setOption,
 *   versions: [version], srcTitle, trTitle (titles in use, if known),
 *   category, book, width, panelMode, data (reader text data), layout (reader's current layout)
 * }
 */
export function makeModel(input) {
  const { surface, language, setLanguage, settings = {}, setOption, versions = [], category, book, data } = input;
  const isBook = surface === 'book';
  const sources = versions.filter((v) => v.isSource);
  const translations = versions.filter((v) => !v.isSource);
  const srcV = sources.find((v) => v.versionTitle === input.srcTitle) || sources.find((v) => v.isPrimary) || sources[0];
  const trV = translations.find((v) => v.versionTitle === input.trTitle) || translations[0];
  const hasTranslation = translations.length > 0 || !!data?.text?.length;
  const srcCode = srcV?.actualLanguage || 'he';
  const trCode = trV?.actualLanguage || 'en';
  const showPrimary = language !== 'english';
  const showTranslation = language !== 'hebrew';

  // Layout: same option sets as today's LayoutButtons.
  const primaryDir = data?.primaryDirection || srcV?.direction || 'rtl';
  const translationDir = data?.translationDirection || trV?.direction || 'ltr';
  const layoutState =
    language !== 'bilingual'
      ? 'mono'
      : primaryDir !== translationDir || input.panelMode === 'Sheet'
        ? 'mixed'
        : primaryDir === 'rtl'
          ? 'bi-rtl'
          : 'bi-ltr';
  const layoutKey = language === 'bilingual' ? 'biLayout' : layoutKeyFor(category);
  const layoutValue = (!isBook && input.layout) || settings[layoutKey];
  const width = input.width || 1000;
  const layoutShown = isBook
    ? true
    : !((width <= 600 && language === 'bilingual') || (input.panelMode === 'Sheet' && language !== 'bilingual'));
  const bothLayoutText =
    settings.biLayout === 'stacked' || width <= 500
      ? t('one above the other', 'זה מעל זה')
      : t('side by side', 'זה לצד זה');

  // Vowels and cantillation: the reader looks at the text (as today's menu does); the book page guesses by corpus.
  const vowelsShown = isBook
    ? ['Tanakh', 'Mishnah', 'Liturgy'].includes(category)
    : (showPrimary && sampleHas(data, VOWELS_RE, 'he')) || (showTranslation && sampleHas(data, VOWELS_RE, 'text'));
  const cantillationShown = isBook
    ? category === 'Tanakh'
    : (showPrimary && sampleHas(data, CANTILLATION_RE, 'he')) ||
      (showTranslation && sampleHas(data, CANTILLATION_RE, 'text'));
  const vowels = settings.vowels || 'all';

  const versionLine = (code, v) => [langName(code), shortTitle(v)].filter(Boolean).join(' · ');
  const and = isHe() ? ' ו' : ' and ';

  return {
    surface,
    language,
    setLanguage,
    hasTranslation,
    srcV,
    trV,
    srcCode,
    trCode,
    translations,
    showOptions: [
      { value: 'hebrew', title: t('Source', 'מקור'), sub: versionLine(srcCode, srcV), aside: 'א', asideLang: 'he' },
      {
        value: 'english',
        title: t('Translation', 'תרגום'),
        sub: hasTranslation ? versionLine(trCode, trV) : t('No translation yet', 'אין עדיין תרגום'),
        aside: 'A',
        asideLang: 'en',
        disabled: !hasTranslation,
      },
      {
        value: 'bilingual',
        title: t('Source and translation', 'מקור ותרגום'),
        sub: hasTranslation ? `${langName(srcCode)}${and}${langName(trCode)}, ${bothLayoutText}` : '',
        aside: 'both',
        disabled: !hasTranslation,
      },
    ],
    layout: {
      shown: layoutShown && !!layoutOptions[layoutState],
      options: (layoutOptions[layoutState] || []).map((o) => ({ value: o, ariaLabel: Sefaria._(layoutLabels[o]) })),
      value: layoutValue,
      set: (v) => setOption(layoutKey, v),
    },
    size: {
      smaller: () => setOption('fontSize', 'smaller'),
      larger: () => setOption('fontSize', 'larger'),
    },
    vowels: {
      shown: vowelsShown,
      on: vowels !== 'none',
      toggle: () => setOption('vowels', vowels !== 'none' ? 'none' : 'partial'),
    },
    // Turning cantillation on also turns vowels on ('all' = both); off keeps vowels.
    cantillation: {
      shown: cantillationShown,
      on: vowels === 'all',
      toggle: () => setOption('vowels', vowels === 'all' ? 'partial' : 'all'),
    },
    aliyot: {
      shown: TORAH_BOOKS.includes(book) && input.panelMode !== 'Sheet',
      on: settings.aliyotTorah === 'aliyotOn',
      toggle: () => setOption('aliyotTorah', settings.aliyotTorah === 'aliyotOn' ? 'aliyotOff' : 'aliyotOn'),
    },
    punctuation: {
      shown: category === 'Talmud' && showPrimary,
      on: settings.punctuationTalmud !== 'punctuationOff',
      toggle: () =>
        setOption(
          'punctuationTalmud',
          settings.punctuationTalmud === 'punctuationOff' ? 'punctuationOn' : 'punctuationOff'
        ),
    },
  };
}
