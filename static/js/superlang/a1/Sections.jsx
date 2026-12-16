// The white top section of the panel, one per scope: All texts, This book, This text.
import React from 'react';
import PropTypes from 'prop-types';
import Sefaria from '../../sefaria/sefaria';
import $ from '../../sefaria/sefariaJquery';
import { layoutOptions, layoutLabels } from '../../constants';
import { app } from '../app';
import { pendingStart, refresh } from './store';
import { DownIcon, ForwardIcon, LayoutIcon, Segmented, SwitchRow } from './controls';
import { BOOKS_WITH_ALIYOT, SHOW_OPTIONS, byPriority, heUI, sampleHas, t, uiLangName, versionName } from './util';

const LIST_MENUS = ['navigation', 'saved', 'history', 'notes'];
// eslint-disable-next-line no-misleading-character-class -- explicit Unicode ranges for Hebrew points are intentional
const VOWELS_RE = /[ְ-׃ׇ]/;
const CANTILLATION_RE = /[֑-֯]/;

const ScopeTitle = ({ eyebrow, title, lang }) => (
  <div className="sl-a1-scope">
    <div className="sl-a1-eyebrow">{eyebrow}</div>
    <div className="sl-a1-scopeTitle" lang={lang}>
      {title}
    </div>
  </div>
);
ScopeTitle.propTypes = { eyebrow: PropTypes.string, title: PropTypes.node, lang: PropTypes.string };

const Field = ({ id, label, children, note }) => (
  <div className="sl-a1-field">
    <div id={id} className="sl-a1-label">
      {label}
    </div>
    {children}
    {note ? <p className="sl-a1-note">{note}</p> : null}
  </div>
);
Field.propTypes = { id: PropTypes.string, label: PropTypes.node, children: PropTypes.node, note: PropTypes.node };

const TITLE_OPTIONS = [
  { value: 'en', label: 'English', lang: 'en' },
  { value: 'he', label: 'עברית', lang: 'he' },
];

// The current translation as a row that opens the list one level down.
export const TranslationRow = ({ version, lang, count, onOpen }) => {
  const name = version ? versionName(version) : t('Default translation', 'תרגום ברירת מחדל');
  const langName = lang ? uiLangName(lang) : '';
  const sub = lang
    ? count > 1
      ? t(`${langName} · one of ${count} ${langName} translations`, `${langName} · אחד מ־${count} תרגומים ב${langName}`)
      : langName
    : t('Loading…', 'טוען…');
  return (
    <button
      type="button"
      className="sl-a1-transRow"
      onClick={onOpen}
      aria-label={t(
        `Translation: ${name}, ${langName}. Change translation`,
        `תרגום: ${name}, ${langName}. החלפת תרגום`
      )}
    >
      {lang ? (
        <span className="sl-a1-badge" aria-hidden="true">
          {lang.toUpperCase()}
        </span>
      ) : null}
      <span className="sl-a1-transText" aria-hidden="true">
        <span className="sl-a1-transName" lang={heUI() ? undefined : 'en'}>
          {name}
        </span>
        <span className="sl-a1-transSub">{sub}</span>
      </span>
      <ForwardIcon />
    </button>
  );
};
TranslationRow.propTypes = {
  version: PropTypes.object,
  lang: PropTypes.string,
  count: PropTypes.number,
  onOpen: PropTypes.func.isRequired,
};

const setDefaultShow = (value) => {
  app.setDefaultOption('language', value);
  $.cookie('contentLang', value, { path: '/' }); // what the server reads for the next page load
};

/* ---------- All texts: reading defaults (header on any page that isn't a book or a text) ---------- */

export const AllTextsSection = ({ header }) => {
  const defaults = header?.defaultPanelSettings || app.getDefaultPanelSettings() || {};
  const pref = header ? header.translationLanguagePreference : app.getTranslationLanguagePreference();
  const setPref = header?.setTranslationLanguagePreference || app.setTranslationLanguagePreference;
  const fp = header?.firstPanel;
  const listTitles = !heUI() && fp && LIST_MENUS.includes(fp.menuOpen) && header.toggleLanguage;
  const codes = Object.keys(Sefaria.ISOMap || {})
    .filter((c) => c !== 'he')
    .sort((a, b) => (a === 'en' ? -1 : b === 'en' ? 1 : uiLangName(a).localeCompare(uiLangName(b))));
  return (
    <>
      <ScopeTitle eyebrow={t('All texts', 'כל הטקסטים')} title={t('Reading defaults', 'ברירות מחדל לקריאה')} />
      {listTitles ? (
        <Field id="sl-a1-list-label" label={t('Titles in these lists', 'כותרות ברשימות אלה')}>
          <Segmented
            labelId="sl-a1-list-label"
            options={TITLE_OPTIONS}
            value={fp.settings?.language === 'hebrew' ? 'he' : 'en'}
            onChange={() => header.toggleLanguage()}
          />
        </Field>
      ) : null}
      <Field id="sl-a1-show-label" label={t('Show', 'הצגה')}>
        <Segmented
          labelId="sl-a1-show-label"
          options={SHOW_OPTIONS()}
          value={defaults.language}
          onChange={(v) => {
            setDefaultShow(v);
            refresh();
          }}
        />
      </Field>
      <Field
        id="sl-a1-pref-label"
        label={t('Preferred translation language', 'שפת התרגום המועדפת')}
        note={t(
          'When you show a translation, it will be in this language. On any text you can pick a different translation.',
          'כשתבחרו להציג תרגום, הוא יוצג בשפה זו. בכל טקסט אפשר לבחור תרגום אחר.'
        )}
      >
        <div className="sl-a1-select">
          {pref ? (
            <span className="sl-a1-badge" aria-hidden="true">
              {pref.toUpperCase()}
            </span>
          ) : null}
          <select
            aria-labelledby="sl-a1-pref-label"
            value={pref || ''}
            onChange={(e) => setPref(e.target.value || null)}
          >
            <option value="">{t('No preference', 'ללא העדפה')}</option>
            {codes.map((c) => (
              <option key={c} value={c}>
                {uiLangName(c)}
                {Sefaria.ISOMap[c].nativeName !== uiLangName(c) ? ` · ${Sefaria.ISOMap[c].nativeName}` : ''}
              </option>
            ))}
          </select>
          <DownIcon />
        </div>
      </Field>
    </>
  );
};
AllTextsSection.propTypes = { header: PropTypes.object };

/* ---------- This book: its page's language, and what reading it starts with ---------- */

// The translation the reader will open this book in: the corpus preference, else the preferred language's best.
export const bookTranslation = (title, byLang, pref) => {
  if (!byLang) {
    return null;
  }
  const all = Object.values(byLang).flat();
  const chosen = Sefaria.versionPreferences?.getVersionPref(title)?.en;
  const v =
    (chosen && all.find((x) => x.versionTitle === chosen)) ||
    [...(byLang[pref || 'en'] || byLang.en || all)].sort(byPriority)[0];
  return v ? { version: v, lang: v.actualLanguage, count: (byLang[v.actualLanguage] || []).length } : null;
};

export const BookSection = ({ book, loaded, openTranslations }) => {
  const title = book.title;
  const lang = book.settings?.language || book.language || 'bilingual';
  // Book pages show bilingual as English; a Show choice that disagrees with the titles waits in pendingStart.
  const startShow = pendingStart[title] || lang;
  const titles = lang === 'hebrew' ? 'he' : 'en';
  const setTitles = (l) => {
    const target = l === 'he' ? 'hebrew' : startShow === 'hebrew' ? 'english' : startShow;
    if (target !== startShow) {
      pendingStart[title] = startShow;
    } else {
      delete pendingStart[title];
    }
    book.setOption('language', target);
    refresh();
  };
  const setShow = (v) => {
    setDefaultShow(v);
    const fits = heUI() || (titles === 'he' ? v === 'hebrew' : v !== 'hebrew');
    if (fits) {
      delete pendingStart[title];
      book.setOption('language', v);
    } else {
      pendingStart[title] = v;
    }
    refresh();
  };
  const pref = app.getTranslationLanguagePreference();
  const current = bookTranslation(title, loaded?.byLang, pref);
  return (
    <>
      <ScopeTitle
        eyebrow={t('This book', 'ספר זה')}
        title={heUI() ? book.heTitle : title}
        lang={heUI() ? 'he' : 'en'}
      />
      {heUI() ? null : (
        <Field
          id="sl-a1-titles-label"
          label={t('Titles, chapters and About this text', 'כותרות, פרקים ואודות הטקסט')}
          note={t(
            'Changes the words of this book page only. Menus and buttons follow the site language below.',
            'משנה רק את מילות דף הספר. תפריטים וכפתורים עוקבים אחרי שפת האתר.'
          )}
        >
          <Segmented labelId="sl-a1-titles-label" options={TITLE_OPTIONS} value={titles} onChange={setTitles} />
        </Field>
      )}
      <div className="sl-a1-subsection">
        <div className="sl-a1-eyebrow sl-a1-eyebrowSmall">{t('When you start reading', 'כשמתחילים לקרוא')}</div>
        <Field id="sl-a1-show-label" label={t('Show', 'הצגה')}>
          <Segmented labelId="sl-a1-show-label" options={SHOW_OPTIONS()} value={startShow} onChange={setShow} />
        </Field>
        <Field label={t('Translation', 'תרגום')}>
          <TranslationRow
            version={current?.version}
            lang={current?.lang}
            count={current?.count}
            onOpen={openTranslations}
          />
        </Field>
      </div>
    </>
  );
};
BookSection.propTypes = {
  book: PropTypes.object.isRequired,
  loaded: PropTypes.object,
  openTranslations: PropTypes.func,
};

/* ---------- This text: everything the reader's "A" menu did, plus the translation ---------- */

// The translation on screen: { version, lang, count } from the reader's own data, no extra request.
export const textTranslation = (data) => {
  if (!data || data.sources) {
    return null;
  }
  const versions = Object.values(data.available_versions || {});
  const v = versions.find((x) => !x.isSource && x.versionTitle === data.versionTitle);
  if (!v) {
    return null;
  }
  const lang = v.actualLanguage || v.language;
  return { version: v, lang, count: versions.filter((x) => !x.isSource && x.actualLanguage === lang).length };
};

export const textTitle = (text) => {
  if (text.sheetID) {
    return Sefaria.sheets?.loadSheetByID(text.sheetID)?.title?.stripHtml?.() || t('Sheet', 'דף מקורות');
  }
  const ref = text.currentRef || text.data?.ref || '';
  return heUI() ? Sefaria.ref(ref)?.heRef || (text.data?.ref === ref ? text.data.heRef : ref) : ref;
};

export const TextSection = ({ text, openTranslations }) => {
  const { settings = {}, setOption, data, sheetID } = text;
  const language = settings.language;
  const showPrimary = language !== 'english';
  const showTranslation = language !== 'hebrew';
  const hasHe = !!data?.he?.length;
  const hasEn = !!data?.text?.length;
  const showLanguage = Sefaria._siteSettings?.TORAH_SPECIFIC || !(hasHe && hasEn);

  const layoutState =
    language !== 'bilingual'
      ? 'mono'
      : data?.primaryDirection !== data?.translationDirection || text.mode === 'Sheet'
        ? 'mixed'
        : data?.primaryDirection === 'rtl'
          ? 'bi-rtl'
          : 'bi-ltr';
  const showLayout = !(text.width <= 600 && language === 'bilingual');
  const layoutOpts = (layoutOptions[layoutState] || []).map((o) => ({
    value: o,
    icon: <LayoutIcon option={o} />,
    ariaLabel: Sefaria._(layoutLabels[o]),
  }));

  const vowels = settings.vowels;
  const vowelsOn = vowels !== 'none';
  const hasMark = (re) =>
    (showPrimary && sampleHas(data, 'he', re)) || (showTranslation && sampleHas(data, 'text', re));
  const showVowels = hasMark(VOWELS_RE);
  const showCantillation = hasMark(CANTILLATION_RE);
  const showAliyot = BOOKS_WITH_ALIYOT.includes(data?.book) && text.mode !== 'Sheet';
  const showPunctuation = data?.primary_category === 'Talmud' && showPrimary;
  const current = textTranslation(data);

  return (
    <>
      <ScopeTitle eyebrow={t('This text', 'טקסט זה')} title={textTitle(text)} />
      {showLanguage ? (
        <Field id="sl-a1-show-label" label={t('Show', 'הצגה')}>
          <Segmented
            labelId="sl-a1-show-label"
            options={SHOW_OPTIONS()}
            value={language}
            onChange={(v) => setOption('language', v)}
          />
        </Field>
      ) : null}
      {!sheetID ? (
        <Field label={t('Translation', 'תרגום')}>
          <TranslationRow
            version={current?.version}
            lang={current?.lang}
            count={current?.count}
            onOpen={openTranslations}
          />
        </Field>
      ) : null}
      <div className="sl-a1-rows">
        {showLayout && layoutOpts.length > 1 ? (
          <div className="sl-a1-row">
            <span id="sl-a1-layout-label" className="sl-a1-rowLabel">
              {t('Layout', 'פריסה')}
            </span>
            <Segmented
              labelId="sl-a1-layout-label"
              className="sl-a1-segCompact"
              options={layoutOpts}
              value={text.layout}
              onChange={(v) => setOption(language === 'bilingual' ? 'biLayout' : 'layout', v)}
            />
          </div>
        ) : null}
        <div className="sl-a1-row">
          <span id="sl-a1-size-label" className="sl-a1-rowLabel">
            {t('Text size', 'גודל הטקסט')}
          </span>
          <div className="sl-a1-seg sl-a1-segCompact" role="group" aria-labelledby="sl-a1-size-label">
            <button
              type="button"
              className="sl-a1-segBtn sl-a1-sizeBtn sl-a1-sizeSmall"
              aria-label={t('Smaller text', 'הקטנת הטקסט')}
              title={t('Smaller text', 'הקטנת הטקסט')}
              onClick={() => setOption('fontSize', 'smaller')}
            >
              {heUI() ? 'א' : 'A'}
            </button>
            <button
              type="button"
              className="sl-a1-segBtn sl-a1-sizeBtn sl-a1-sizeLarge"
              aria-label={t('Larger text', 'הגדלת הטקסט')}
              title={t('Larger text', 'הגדלת הטקסט')}
              onClick={() => setOption('fontSize', 'larger')}
            >
              {heUI() ? 'א' : 'A'}
            </button>
          </div>
        </div>
        {showVowels ? (
          <SwitchRow
            id="sl-a1-vowels"
            label={t('Vowels', 'ניקוד')}
            sample={heUI() ? undefined : 'נִקּוּד'}
            checked={vowelsOn}
            onChange={(on) => setOption('vowels', on ? 'partial' : 'none')}
          />
        ) : null}
        {showCantillation ? (
          <SwitchRow
            id="sl-a1-cantillation"
            label={t('Cantillation', 'טעמים')}
            sample={heUI() || !vowelsOn ? undefined : 'טְעָמִים'}
            hint={vowelsOn ? undefined : t('needs vowels', 'דורש ניקוד')}
            checked={vowels === 'all'}
            disabled={!vowelsOn}
            onChange={(on) => setOption('vowels', on ? 'all' : 'partial')}
          />
        ) : null}
        {showAliyot ? (
          <SwitchRow
            id="sl-a1-aliyot"
            label={t('Aliyot', 'עליות')}
            checked={settings.aliyotTorah === 'aliyotOn'}
            onChange={(on) => setOption('aliyotTorah', on ? 'aliyotOn' : 'aliyotOff')}
          />
        ) : null}
        {showPunctuation ? (
          <SwitchRow
            id="sl-a1-punctuation"
            label={t('Punctuation', 'פיסוק')}
            checked={settings.punctuationTalmud !== 'punctuationOff'}
            onChange={(on) => setOption('punctuationTalmud', on ? 'punctuationOn' : 'punctuationOff')}
          />
        ) : null}
      </div>
    </>
  );
};
TextSection.propTypes = { text: PropTypes.object.isRequired, openTranslations: PropTypes.func };
