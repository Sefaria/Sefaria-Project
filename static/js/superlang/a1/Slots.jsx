// Concept a1's slot components: triggers that open the one panel, and registrations that tell it where you are.
import React, { useContext, useEffect } from 'react';
import PropTypes from 'prop-types';
import Sefaria from '../../sefaria/sefaria';
import { ReaderPanelContext } from '../../context';
import { app } from '../app';
import { closePanel, openPanel, pendingStart, useA1, useRegister } from './store';
import { Mark } from './controls';
import { PanelHost } from './Panel';
import { VersionPicker } from './Translations';
import { heUI, setTranslationPreferenceFor, t } from './util';

const MarkButton = ({ expanded, onClick, variant }) => (
  <button
    type="button"
    className={`sl-a1-mark sl-a1-mark-${variant} ${expanded ? 'sl-a1-markOn' : ''}`}
    aria-label={t('Language and display', 'שפה ותצוגה')}
    title={t('Language and display', 'שפה ותצוגה')}
    aria-expanded={expanded}
    aria-controls={expanded ? 'sl-a1-panel' : undefined}
    onClick={onClick}
  >
    <Mark />
  </button>
);
MarkButton.propTypes = { expanded: PropTypes.bool, onClick: PropTypes.func.isRequired, variant: PropTypes.string };

// Header (desktop and phone): the Aא mark in place of the globe, for everyone. Opens the panel scoped to the page.
const HeaderMark = (variant) => {
  const Comp = (props) => {
    const { fallback, ...rest } = props;
    useRegister('header', 'header', rest);
    const s = useA1();
    const expanded = s.open && s.scope.kind === 'auto';
    const onClick = (e) => (expanded ? closePanel() : openPanel({ kind: 'auto' }, e.currentTarget));
    return (
      <>
        <MarkButton variant={variant} expanded={expanded} onClick={onClick} />
        <PanelHost priority={0} />
      </>
    );
  };
  Comp.displayName = `A1HeaderMark(${variant})`;
  return Comp;
};

// Book page: no toggle beside the title any more; the page registers its book so the panel can say "This book".
const BookLang = (props) => {
  const { fallback, ...rest } = props;
  const { panelPosition } = useContext(ReaderPanelContext);
  useRegister('book', 'book', { ...rest, panelPosition });
  return null;
};

// Reader header: the same mark, scoped to this text. The header's mark can only reach the first panel, and phones
// hide the site header while reading, so each text keeps its own way in, where today's "A" was.
const ReaderDisplay = (props) => {
  const { fallback, ...rest } = props;
  const ctx = useContext(ReaderPanelContext);
  const n = ctx.panelPosition || 0;
  useRegister('text', n, {
    ...rest,
    layout: ctx.layout,
    width: ctx.width,
    panelMode: ctx.panelMode,
    panelPosition: n,
  });

  // A "When you start reading" choice made on this book's page applies now that its text is open.
  const { currentBook, setOption, settings } = props;
  useEffect(() => {
    const want = currentBook && pendingStart[currentBook];
    if (want) {
      delete pendingStart[currentBook];
      if (settings?.language !== want) {
        setOption('language', want);
      }
    }
  }, [currentBook]);

  const s = useA1();
  const expanded = s.open && s.scope.kind === 'text' && s.scope.panel === n;
  const onClick = (e) => (expanded ? closePanel() : openPanel({ kind: 'text', panel: n }, e.currentTarget));
  return (
    <>
      <MarkButton variant="reader" expanded={expanded} onClick={onClick} />
      <PanelHost priority={1} />
    </>
  );
};
ReaderDisplay.propTypes = {
  currentBook: PropTypes.string,
  setOption: PropTypes.func,
  settings: PropTypes.object,
};

// Resources › Translations: the panel's translation page, in the sidebar.
const Translations = ({
  versionLangMap,
  currObjectVersions,
  currentRef,
  openVersionInReader,
  translationLanguagePreference,
}) => {
  const cur = currObjectVersions?.en;
  const current = cur ? { versionTitle: cur.versionTitle, lang: cur.actualLanguage || cur.language } : null;
  const refLabel = heUI() ? Sefaria.ref(currentRef)?.heRef || currentRef : currentRef;
  const onSelect = (v) => {
    openVersionInReader(v.versionTitle, 'en', v.languageFamilyName);
    setTranslationPreferenceFor(currentRef, v.versionTitle);
  };
  return (
    <div className="sl-a1-sidebar" dir={heUI() ? 'rtl' : 'ltr'}>
      <h2 className="sl-a1-sidebarTitle">{t('Translation', 'תרגום')}</h2>
      <VersionPicker
        byLang={versionLangMap}
        current={current}
        eyebrow={`${t('This text', 'טקסט זה')} · ${t('Previewing', 'תצוגה מקדימה:')} ${refLabel}`}
        onSelect={onSelect}
        preference={translationLanguagePreference}
        setPreference={(lang) => app.setTranslationLanguagePreference(lang)}
        idPrefix="sl-a1-side"
      />
    </div>
  );
};
Translations.propTypes = {
  versionLangMap: PropTypes.object,
  currObjectVersions: PropTypes.object,
  currentRef: PropTypes.string,
  openVersionInReader: PropTypes.func,
  translationLanguagePreference: PropTypes.string,
};

export default {
  headerLang: HeaderMark('header'),
  mobileHeaderLang: HeaderMark('phone'),
  bookLang: BookLang,
  readerDisplay: ReaderDisplay,
  translations: Translations,
};
