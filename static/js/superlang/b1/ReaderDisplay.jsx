import React, { useContext, useState } from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from '../../sefaria/sefaria';
import { ReaderPanelContext } from '../../context';
import { layoutOptions } from '../../constants';
import { app } from '../app';
import Glyph from './Glyph';
import Popover, { CardChoice, Chevron, DialogHead } from './Popover';
import { SitePanel, SitePill } from './SiteLanguage';
import { L, LAYOUTS, cellsFor, describeText, isHebrewInterface, textLanguageNames } from './common';

const TORAH = ['Genesis', 'Exodus', 'Leviticus', 'Numbers', 'Deuteronomy'];
const hasAliyot = (book) => !!book && (TORAH.includes(book) || TORAH.map((b) => `Onkelos ${b}`).includes(book));

// eslint-disable-next-line no-misleading-character-class -- Hebrew points are intentional
const VOWELS_RE = /[ְ-׃ׇ]/;
const CANTILLATION_RE = /[֑-֯]/;
const sampleHas = (data, key, re) => {
  let sample = data?.[key];
  while (Array.isArray(sample)) sample = sample[0];
  return re.test(sample || '');
};

// Same rule as LayoutButtons: which side-by-side layouts make sense for these two texts.
const layoutState = (language, data, panelMode) => {
  if (language !== 'bilingual') return 'mono';
  const [p, t] = [data?.primaryDirection, data?.translationDirection];
  return p !== t || panelMode === 'Sheet' ? 'mixed' : p === 'rtl' ? 'bi-rtl' : 'bi-ltr';
};

const LAYOUT_LABELS = {
  stacked: ['Stacked', 'זה מעל זה'],
  heRight: ['Hebrew right', 'מקור מימין'],
  heLeft: ['Hebrew left', 'מקור משמאל'],
  segmented: ['Segmented', 'מפוצל'],
  continuous: ['Paragraph', 'פסקה'],
};

const MARKS = [
  { value: 'none', word: 'בראשית', label: ['Letters', 'אותיות בלבד'] },
  { value: 'partial', word: 'בְּרֵאשִׁית', label: ['Vowels', 'ניקוד'] },
  { value: 'all', word: 'בְּרֵאשִׁ֖ית', label: ['Cantillation', 'ניקוד וטעמים'] },
];

// Lines for the one-language layouts, which the glyph cannot draw.
const MonoLayoutArt = ({ layout }) => (
  <svg aria-hidden="true" width="34" height="26" viewBox="0 0 34 26" className="sl-b1-monoArt">
    {layout === 'segmented' ? (
      <g stroke="currentColor" strokeWidth="2" strokeLinecap="round">
        <path d="M3 4h28M3 9h20M3 17h28M3 22h16" />
      </g>
    ) : (
      <g stroke="currentColor" strokeWidth="2" strokeLinecap="round">
        <path d="M3 4h28M3 9.5h28M3 15h28M3 20.5h18" />
      </g>
    )}
  </svg>
);
MonoLayoutArt.propTypes = { layout: PropTypes.string };

const Switch = ({ id, label, checked, onChange }) => (
  <label className="sl-b1-switch" htmlFor={id}>
    <span>{label}</span>
    <input id={id} type="checkbox" role="switch" checked={checked} onChange={onChange} />
  </label>
);
Switch.propTypes = {
  id: PropTypes.string.isRequired,
  label: PropTypes.node.isRequired,
  checked: PropTypes.bool,
  onChange: PropTypes.func.isRequired,
};

// Font size as a five-step meter around the default (62.5, steps of x1.15).
const sizeStep = (fontSize) =>
  Math.max(1, Math.min(5, 3 + Math.round(Math.log((fontSize || 62.5) / 62.5) / Math.log(1.15))));

/** The body of the text display popover (desktop) and bottom sheet (phone). */
const DisplayPanel = (props) => {
  const { titleId, close, sheet, settings, setOption, data, displayVersionTitle, openTranslations, sheetID } = props;
  const ctx = useContext(ReaderPanelContext);
  const [view, setView] = useState('display');
  const language = ctx.language || settings.language;
  const width = ctx.width || 1000;
  const panelMode = ctx.panelMode || props.mode;
  const data_ = ctx.textsData || data;
  const narrow = sheet || width <= 500;
  const biLayout = narrow ? 'stacked' : LAYOUTS.includes(settings.biLayout) ? settings.biLayout : 'stacked';
  const monoSplit = narrow ? 'heRight' : biLayout;
  const names = textLanguageNames(data_);
  const id = (k) => `${titleId}-${k}`;
  const pick = (option) => (value) => setOption(option, value);

  if (view === 'site') {
    return (
      <SitePanel
        titleId={titleId}
        close={close}
        onBack={() => setView('display')}
        showClose
        firstPanel={{ mode: panelMode, settings }}
        defaultPanelSettings={app.getDefaultPanelSettings()}
        translationLanguagePreference={props.translationLanguagePreference}
        setTranslationLanguagePreference={
          props.setTranslationLanguagePreference || app.setTranslationLanguagePreference
        }
      />
    );
  }

  const showOptions = [
    { value: 'hebrew', label: L('Source', 'מקור') },
    { value: 'english', label: L('Translation', 'תרגום') },
    { value: 'bilingual', label: L('Both', 'מקור ותרגום') },
  ].map((o) => ({
    ...o,
    ariaLabel: `${o.label}: ${describeText(o.value, biLayout, names)}`,
    art: (
      <Glyph register="text" {...cellsFor(o.value)} split={o.value === 'bilingual' ? biLayout : monoSplit} size="lg" />
    ),
  }));

  const state = layoutState(language, data_, panelMode);
  const showLayouts =
    !((width <= 600 || sheet) && language === 'bilingual') && !(panelMode === 'Sheet' && state === 'mono');
  const layoutValues =
    state === 'mono' ? ['segmented', 'continuous'] : LAYOUTS.filter((l) => layoutOptions[state].includes(l));
  const layoutChoices = layoutValues.map((v) => ({
    value: v,
    label: L(...LAYOUT_LABELS[v]),
    ariaLabel: state === 'mono' ? undefined : `${L(...LAYOUT_LABELS[v])}: ${describeText('bilingual', v, names)}`,
    art: state === 'mono' ? <MonoLayoutArt layout={v} /> : <Glyph register="text" en he split={v} size="lg" />,
  }));
  const currentLayout = state === 'mono' ? ctx.layout : settings.biLayout;

  const showPrimary = language !== 'english';
  const showTranslation = language !== 'hebrew';
  const hasVowels =
    (showPrimary && sampleHas(data_, 'he', VOWELS_RE)) || (showTranslation && sampleHas(data_, 'text', VOWELS_RE));
  const hasCantillation =
    (showPrimary && sampleHas(data_, 'he', CANTILLATION_RE)) ||
    (showTranslation && sampleHas(data_, 'text', CANTILLATION_RE));
  const marks = MARKS.filter((m) => m.value !== 'all' || hasCantillation);
  let marksValue = ctx.vowelsAndCantillationState || settings.vowels || 'all';
  if (marksValue === 'all' && !hasCantillation) marksValue = 'partial';

  const isSheet = panelMode === 'Sheet' || !!sheetID;
  const showPunctuation = data_?.primary_category === 'Talmud' && showPrimary && !isSheet;
  const aliyotOn = (ctx.aliyotShowStatus || settings.aliyotTorah) === 'aliyotOn';
  const versionTitle =
    (isHebrewInterface() ? displayVersionTitle?.he || displayVersionTitle?.en : displayVersionTitle?.en) ||
    data_?.versionTitle;
  const steps = sizeStep(settings.fontSize);

  return (
    <>
      <DialogHead titleId={titleId} title={L('Text display', 'תצוגת הטקסט')} close={sheet ? () => close(true) : null} />
      <CardChoice
        labelId={id('show')}
        label={L('Show', 'הצגה')}
        value={language}
        onChange={pick('language')}
        options={showOptions}
      />
      {showLayouts ? (
        <CardChoice
          labelId={id('layout')}
          label={L('Layout', 'עימוד')}
          value={currentLayout}
          onChange={pick(state === 'mono' ? 'layout' : 'biLayout')}
          options={layoutChoices}
          className="sl-b1-choice--layout"
        />
      ) : null}
      {!isSheet && openTranslations ? (
        <button
          type="button"
          className="sl-b1-rowLink"
          onClick={() => {
            close(false);
            openTranslations();
          }}
        >
          <span className="sl-b1-rowLinkText">
            <span className="sl-b1-groupLabel">{L('Translation', 'תרגום')}</span>
            <span className="sl-b1-rowLinkValue">
              <span className="sl-b1-versionName" lang="en" dir="auto">
                {versionTitle || L('Default translation', 'תרגום ברירת מחדל')}
              </span>
              <span className="sl-b1-rowLinkMeta">
                {language === 'hebrew'
                  ? ` · ${L('not shown now', 'לא מוצג כעת')}`
                  : isHebrewInterface()
                    ? ''
                    : ` · ${names.translation}`}
              </span>
            </span>
          </span>
          <span className="sl-b1-rowLinkAction">{L('Change', 'החלפה')}</span>
          <Chevron />
        </button>
      ) : null}
      {hasVowels ? (
        <CardChoice
          labelId={id('marks')}
          label={L('Hebrew marks', 'ניקוד וטעמים')}
          value={marksValue}
          onChange={pick('vowels')}
          className="sl-b1-choice--marks"
          options={marks.map((m) => ({
            value: m.value,
            label: L(...m.label),
            art: (
              <span className="sl-b1-markWord" lang="he" dir="rtl">
                {m.word}
              </span>
            ),
          }))}
        />
      ) : null}
      <div className="sl-b1-toolsRow">
        <div className="sl-b1-size" role="group" aria-label={L('Text size', 'גודל הטקסט')}>
          <button
            type="button"
            className="sl-b1-sizeBtn sl-b1-sizeBtn--smaller"
            aria-label={L('Smaller text', 'הקטנת הטקסט')}
            onClick={() => setOption('fontSize', 'smaller')}
          >
            {isHebrewInterface() ? 'א' : 'A'}
          </button>
          <span className="sl-b1-sizeDots" aria-hidden="true">
            {[1, 2, 3, 4, 5].map((n) => (
              <span key={n} className={classNames('sl-b1-sizeDot', { 'is-on': n <= steps })} />
            ))}
          </span>
          <button
            type="button"
            className="sl-b1-sizeBtn sl-b1-sizeBtn--larger"
            aria-label={L('Larger text', 'הגדלת הטקסט')}
            onClick={() => setOption('fontSize', 'larger')}
          >
            {isHebrewInterface() ? 'א' : 'A'}
          </button>
        </div>
        {hasAliyot(data_?.book || props.currentBook) && !isSheet ? (
          <Switch
            id={id('aliyot')}
            label={L('Aliyot', 'עליות')}
            checked={aliyotOn}
            onChange={() => setOption('aliyotTorah', aliyotOn ? 'aliyotOff' : 'aliyotOn')}
          />
        ) : null}
        {showPunctuation ? (
          <Switch
            id={id('punct')}
            label={L('Punctuation', 'פיסוק')}
            checked={(ctx.punctuationState || settings.punctuationTalmud) === 'punctuationOn'}
            onChange={() =>
              setOption(
                'punctuationTalmud',
                (ctx.punctuationState || settings.punctuationTalmud) === 'punctuationOn'
                  ? 'punctuationOff'
                  : 'punctuationOn'
              )
            }
          />
        ) : null}
      </div>
      {sheet ? (
        <button type="button" className="sl-b1-rowLink sl-b1-rowLink--site" onClick={() => setView('site')}>
          <SitePill size="sm" />
          <span className="sl-b1-rowLinkText">{L('Site language', 'שפת האתר')}</span>
          <span className="sl-b1-rowLinkAction">{Sefaria.interfaceLang === 'hebrew' ? 'עברית' : 'English'}</span>
          <Chevron />
        </button>
      ) : null}
    </>
  );
};
DisplayPanel.propTypes = {
  titleId: PropTypes.string.isRequired,
  close: PropTypes.func.isRequired,
  sheet: PropTypes.bool,
  settings: PropTypes.object.isRequired,
  setOption: PropTypes.func.isRequired,
  data: PropTypes.object,
  displayVersionTitle: PropTypes.object,
  openTranslations: PropTypes.func,
  sheetID: PropTypes.any,
  mode: PropTypes.string,
  currentBook: PropTypes.string,
  translationLanguagePreference: PropTypes.string,
  setTranslationLanguagePreference: PropTypes.func,
};

/** readerDisplay: the text tile in the reader header. Its cells and split follow the panel's settings live. */
const ReaderDisplay = (props) => {
  const ctx = useContext(ReaderPanelContext);
  const { settings, multiPanel } = props;
  const language = ctx.language || settings.language;
  const width = ctx.width || 1000;
  const sheet = !multiPanel;
  const narrow = sheet || width <= 500;
  const biLayout = narrow ? 'stacked' : LAYOUTS.includes(settings.biLayout) ? settings.biLayout : 'stacked';
  const split = language === 'bilingual' ? biLayout : narrow ? 'heRight' : biLayout;
  const label = `${L('Text display', 'תצוגת הטקסט')}: ${describeText(language, biLayout, textLanguageNames(ctx.textsData || props.data))}`;
  return (
    <Popover
      sheet={sheet}
      buttonLabel={label}
      buttonClassName="sl-b1-tileBtn--reader"
      buttonContent={<Glyph register="text" {...cellsFor(language)} split={split} />}
      panelClassName="sl-b1-panel--reader"
    >
      {({ close, titleId }) => <DisplayPanel {...props} sheet={sheet} close={close} titleId={titleId} />}
    </Popover>
  );
};
ReaderDisplay.propTypes = {
  settings: PropTypes.object.isRequired,
  setOption: PropTypes.func.isRequired,
  multiPanel: PropTypes.bool,
  data: PropTypes.object,
};

export default ReaderDisplay;
