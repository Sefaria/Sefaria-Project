import React, { useEffect, useMemo, useState } from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from '../../sefaria/sefaria';
import { VersionBlockUtils } from '../../VersionBlock/VersionBlock';
import { app } from '../app';
import { Check } from './Popover';
import { L, isHebrewInterface, plainText } from './common';

const CHIP_LIMIT = 7;
const langName = (code) => Sefaria.translateISOLanguageCode(code, true);
const isCurrent = (version, currObjectVersions) =>
  Object.values(currObjectVersions || {}).some(
    (v) => v && v.versionTitle === version.versionTitle && (v.actualLanguage || v.language) === version.actualLanguage
  );
const shortTitle = (v) =>
  (
    (isHebrewInterface() && (v.shortVersionTitleInHebrew || v.versionTitleInHebrew)) ||
    v.shortVersionTitle ||
    v.versionTitle
  ).replace(/\s*\[[a-z]{2,3}\]$/, '');

// Source versions of the ref, bucketed by language like versionLangMap.
function useSourceVersions(ref, active) {
  const [map, setMap] = useState(null);
  useEffect(() => {
    let live = true;
    if (active && ref) {
      Sefaria.getTextsFromAPIV3(ref, [{ languageFamilyName: 'source', versionTitle: 'all' }], false)
        .then((res) => live && setMap(Sefaria._sortVersionsIntoBuckets(res?.versions || [])))
        .catch(() => live && setMap({}));
    }
    return () => {
      live = false;
    };
  }, [ref, active]);
  return map;
}

/** translations: Resources › Translations as the glyph's two halves, language chips and 1:1 version lines. */
const Translations = ({
  versionLangMap,
  currObjectVersions,
  currentRef,
  openVersionInReader,
  openVersionInSidebar,
  translationLanguagePreference,
}) => {
  const [tab, setTab] = useState('translation');
  const sourceMap = useSourceVersions(currentRef, tab === 'source');
  const map = tab === 'source' ? sourceMap || {} : versionLangMap || {};
  const [pref, setPref] = useState(translationLanguagePreference || null);
  useEffect(() => setPref(translationLanguagePreference || null), [translationLanguagePreference]);

  const currentTranslationLang = Object.values(currObjectVersions || {}).find((v) => v && !v.isSource)?.actualLanguage;
  const langs = useMemo(() => {
    const first = [currentTranslationLang, pref, 'en'];
    return Object.keys(map)
      .filter((k) => map[k]?.length)
      .sort((a, b) => {
        const [ia, ib] = [first.indexOf(a), first.indexOf(b)].map((i) => (i < 0 ? 99 : i));
        return ia - ib || map[b].length - map[a].length || a.localeCompare(b);
      });
  }, [map, currentTranslationLang, pref]);
  const [chosen, setChosen] = useState(null);
  const [showAll, setShowAll] = useState(false);
  const lang = langs.includes(chosen) ? chosen : langs[0];
  const chips = showAll ? langs : langs.slice(0, CHIP_LIMIT);
  if (lang && !chips.includes(lang)) chips.push(lang);
  const versions = (lang && map[lang]) || [];

  const book = Sefaria.parseRef(currentRef)?.index;
  const heBook = (book && Sefaria.index(book)?.heTitle) || book;
  const select = (version, e) =>
    VersionBlockUtils.openVersionInMainPanel(
      currentRef,
      version,
      currObjectVersions,
      tab === 'translation' ? 'translation' : 'source',
      null,
      openVersionInReader,
      e
    );
  const togglePref = (e) => {
    const next = e.target.checked ? lang : null;
    setPref(next);
    app.setTranslationLanguagePreference(next);
  };

  const tabs = [
    { id: 'translation', mark: 'A', label: L('Translation', 'תרגום') },
    { id: 'source', mark: 'א', label: L('Source', 'מקור') },
  ];
  return (
    <div className="sl-b1-versions">
      <h2 className="sl-b1-versionsTitle">
        {book ? L(`Versions of ${book}`, `גרסאות ${heBook}`) : L('Versions', 'גרסאות')}
      </h2>
      <div className="sl-b1-halves" role="tablist" aria-label={L('Version type', 'סוג הגרסה')} dir="ltr">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`sl-b1-tab-${t.id}`}
            aria-selected={tab === t.id}
            aria-controls="sl-b1-versions-panel"
            tabIndex={tab === t.id ? 0 : -1}
            className={classNames('sl-b1-half', `sl-b1-half--${t.id}`, { 'is-on': tab === t.id })}
            dir={isHebrewInterface() ? 'rtl' : 'ltr'}
            onClick={() => setTab(t.id)}
            onKeyDown={(e) => {
              if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
                e.preventDefault();
                const next = t.id === 'translation' ? 'source' : 'translation';
                setTab(next);
                document.getElementById(`sl-b1-tab-${next}`)?.focus();
              }
            }}
          >
            <span className="sl-b1-halfMark" aria-hidden="true">
              {t.mark}
            </span>
            {t.label}
          </button>
        ))}
      </div>
      <div id="sl-b1-versions-panel" role="tabpanel" aria-labelledby={`sl-b1-tab-${tab}`}>
        {tab === 'source' && !sourceMap ? (
          <p className="sl-b1-muted">{L('Loading…', 'טוען…')}</p>
        ) : (
          <>
            <div
              className="sl-b1-chips"
              role="group"
              aria-label={
                tab === 'source' ? L('Source language', 'שפת המקור') : L('Translation language', 'שפת התרגום')
              }
            >
              {chips.map((code) => (
                <button
                  key={code}
                  type="button"
                  aria-pressed={code === lang}
                  className={classNames('sl-b1-chip', { 'is-on': code === lang })}
                  onClick={() => setChosen(code)}
                >
                  <bdi lang={code}>{langName(code)}</bdi> <span className="sl-b1-chipCount">{map[code].length}</span>
                </button>
              ))}
              {langs.length > CHIP_LIMIT ? (
                <button
                  type="button"
                  className="sl-b1-chip sl-b1-chip--more"
                  aria-expanded={showAll}
                  onClick={() => setShowAll(!showAll)}
                >
                  {showAll
                    ? L('Fewer languages', 'פחות שפות')
                    : L(`${langs.length - CHIP_LIMIT} more languages`, `עוד ${langs.length - CHIP_LIMIT} שפות`)}
                </button>
              ) : null}
            </div>
            {tab === 'translation' && lang ? (
              <div className="sl-b1-prefFoot">
                <label className="sl-b1-check">
                  <input type="checkbox" checked={pref === lang} onChange={togglePref} />
                  <span>
                    {L(
                      `Prefer ${langName(lang)} translations on every text`,
                      `להעדיף תרגומים ב${Sefaria.translateISOLanguageName(lang)} בכל טקסט`
                    )}
                  </span>
                </label>
              </div>
            ) : null}
            <ul className="sl-b1-versionList">
              {versions.map((v) => {
                const selected = isCurrent(v, currObjectVersions);
                const line = plainText(v.text);
                const dir = v.direction || (Sefaria.hebrew.isHebrew(line) ? 'rtl' : 'ltr');
                return (
                  <li key={`${v.actualLanguage}|${v.versionTitle}`} className={classNames({ 'is-current': selected })}>
                    {tab === 'translation' && openVersionInSidebar ? (
                      <button
                        type="button"
                        className="sl-b1-line"
                        dir={dir}
                        title={L('Read this translation in the sidebar', 'קריאת התרגום בחלונית הצד')}
                        onClick={() => openVersionInSidebar(v.versionTitle, v.language)}
                      >
                        {line}
                      </button>
                    ) : (
                      <div className="sl-b1-line" dir={dir}>
                        {line}
                      </div>
                    )}
                    <div className="sl-b1-versionMeta">
                      <i>{shortTitle(v)}</i>
                      <span aria-hidden="true"> · </span>
                      {selected ? (
                        <span className="sl-b1-selected">
                          <Check /> {L('Currently selected', 'נבחר כעת')}
                        </span>
                      ) : (
                        <a
                          className="sl-b1-pick"
                          href={VersionBlockUtils.makeVersionLink(currentRef, v, currObjectVersions, true) || '#'}
                          onClick={(e) => select(v, e)}
                          aria-label={`${L('Select', 'בחירה')}: ${shortTitle(v)}`}
                        >
                          {L('Select', 'בחירה')}
                        </a>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </div>
    </div>
  );
};
Translations.propTypes = {
  versionLangMap: PropTypes.object,
  currObjectVersions: PropTypes.object,
  currentRef: PropTypes.string,
  openVersionInReader: PropTypes.func,
  openVersionInSidebar: PropTypes.func,
  translationLanguagePreference: PropTypes.string,
};

export default Translations;
