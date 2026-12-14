// translations: the shelf the translation head opens. Language tabs in each language's own name, each version's
// line for this verse, "Open every text in <language>" (translation preference) and "Add as a column".
import React, { useEffect, useMemo, useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from '../../sefaria/sefaria';
import { VersionBlockUtils } from '../../VersionBlock/VersionBlock';
import { app } from '../app';
import { isHebrewUI, nativeName, plainLine, t, uiDir, uiName } from './util';
import { Check, Plus } from './icons';

const MAX_TABS = 6;

const titleOf = (v) =>
  isHebrewUI()
    ? v.shortVersionTitleInHebrew || v.versionTitleInHebrew || v.shortVersionTitle || v.versionTitle
    : v.shortVersionTitle || v.versionTitle;

export const TranslationShelf = ({
  versionLangMap,
  currObjectVersions,
  currentRef,
  openVersionInReader,
  openVersionInSidebar,
  translationLanguagePreference,
}) => {
  const currentKeys = Object.values(currObjectVersions || {})
    .filter(Boolean)
    .map((v) => `${v.actualLanguage || v.language}|${v.versionTitle}`);
  const currentLang =
    currObjectVersions?.en?.actualLanguage ||
    Object.keys(versionLangMap).find((lang) =>
      versionLangMap[lang].some((v) => currentKeys.includes(`${lang}|${v.versionTitle}`))
    );

  const langs = useMemo(() => {
    const first = [currentLang, translationLanguagePreference, 'en'].filter((l, i, a) => l && a.indexOf(l) === i);
    return Object.keys(versionLangMap)
      .filter((l) => versionLangMap[l]?.length)
      .sort((a, b) => {
        const ia = first.indexOf(a);
        const ib = first.indexOf(b);
        if (ia !== -1 || ib !== -1) {
          return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
        }
        return versionLangMap[b].length - versionLangMap[a].length || a.localeCompare(b);
      });
  }, [versionLangMap, currentLang, translationLanguagePreference]);

  const [tab, setTab] = useState(langs[0]);
  const [allTabs, setAllTabs] = useState(false);
  const [pref, setPref] = useState(translationLanguagePreference || null);
  useEffect(() => setPref(translationLanguagePreference || null), [translationLanguagePreference]);
  const lang = langs.includes(tab) ? tab : langs[0];
  const versions = versionLangMap[lang] || [];
  const isCurrent = (v) => currentKeys.includes(`${v.actualLanguage || lang}|${v.versionTitle}`);
  const [picked, setPicked] = useState(null);
  const pickedVersion = versions.find((v) => v.versionTitle === picked) || versions.find(isCurrent) || versions[0];

  const shownTabs = allTabs || langs.length <= MAX_TABS + 1 ? langs : langs.slice(0, MAX_TABS);
  if (!shownTabs.includes(lang)) {
    shownTabs.push(lang);
  }
  const hiddenCount = langs.length - shownTabs.length;

  const read = (v, e) => {
    VersionBlockUtils.openVersionInMainPanel(
      currentRef,
      v,
      currObjectVersions,
      'translation',
      null,
      openVersionInReader,
      e
    );
  };
  const addColumn = (e) => {
    if (pickedVersion) {
      VersionBlockUtils.openVersionInSidebar(currentRef, pickedVersion, currObjectVersions, openVersionInSidebar, e);
    }
  };
  const setEvery = (checked) => {
    const next = checked ? lang : null;
    setPref(next);
    app.setTranslationLanguagePreference(next);
  };
  const onTabKey = (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key] * (isHebrewUI() ? -1 : 1);
    if (step) {
      e.preventDefault();
      const i = shownTabs.indexOf(lang);
      const next = shownTabs[(i + step + shownTabs.length) % shownTabs.length];
      setTab(next);
      setPicked(null);
      e.currentTarget.querySelector(`[data-lang="${next}"]`)?.focus();
    }
  };

  return (
    <section className="sl-b2-shelf" dir={uiDir()} aria-label={t('Translations', 'תרגומים')}>
      <h3 className="sl-b2-shelf-title">
        {t('Translations of', 'תרגומים של')} <span className="sl-b2-shelf-ref">{Sefaria._r(currentRef)}</span>
      </h3>
      <div
        role="tablist"
        aria-label={t('Translation language', 'שפת התרגום')}
        className="sl-b2-tabs"
        onKeyDown={onTabKey}
      >
        {shownTabs.map((l) => (
          <button
            key={l}
            type="button"
            role="tab"
            id={`sl-b2-tab-${l}`}
            aria-selected={l === lang}
            aria-controls="sl-b2-tabpanel"
            tabIndex={l === lang ? 0 : -1}
            data-lang={l}
            lang={l}
            className={`sl-b2-tab${l === lang ? ' is-on' : ''}`}
            onClick={() => {
              setTab(l);
              setPicked(null);
            }}
          >
            {nativeName(l)} <span className="sl-b2-tab-count">{versionLangMap[l].length}</span>
          </button>
        ))}
        {hiddenCount > 0 && (
          <button
            type="button"
            className="sl-b2-tab sl-b2-tab-more"
            aria-expanded={false}
            onClick={() => setAllTabs(true)}
          >
            {t(`${hiddenCount} more`, `עוד ${hiddenCount}`)}
          </button>
        )}
      </div>
      <div id="sl-b2-tabpanel" role="tabpanel" aria-labelledby={`sl-b2-tab-${lang}`}>
        <ul className="sl-b2-versions" aria-label={t(`${uiName(lang)} versions`, `מהדורות ב${uiName(lang)}`)}>
          {versions.map((v) => {
            const current = isCurrent(v);
            const on = pickedVersion === v;
            const line = plainLine(v.text);
            return (
              <li
                key={v.versionTitle}
                className={`sl-b2-version${on ? ' is-picked' : ''}${current ? ' is-current' : ''}`}
              >
                <button
                  type="button"
                  className="sl-b2-version-pick"
                  aria-pressed={on}
                  onClick={() => setPicked(v.versionTitle)}
                >
                  <span className="sl-b2-version-line" lang={lang} dir={v.direction || 'ltr'}>
                    {line || '…'}
                  </span>
                  <span className="sl-b2-version-title">{titleOf(v)}</span>
                </button>
                {current ? (
                  <span className="sl-b2-version-reading">
                    <Check size={15} />
                    {t('Reading', 'בקריאה')}
                  </span>
                ) : (
                  <a
                    className="sl-b2-version-read"
                    href={VersionBlockUtils.makeVersionLink(currentRef, v, currObjectVersions, true) || '#'}
                    onClick={(e) => read(v, e)}
                  >
                    {t('Read this', 'לקריאה')}
                  </a>
                )}
              </li>
            );
          })}
        </ul>
      </div>
      <div className="sl-b2-shelf-foot">
        <label className="sl-b2-check">
          <input type="checkbox" checked={pref === lang} onChange={(e) => setEvery(e.target.checked)} />
          <span>{t(`Open every text in ${uiName(lang)}`, `לפתוח כל טקסט ב${uiName(lang)}`)}</span>
        </label>
        <button
          type="button"
          className="sl-b2-btnOutline"
          onClick={addColumn}
          disabled={!pickedVersion}
          aria-label={
            pickedVersion
              ? t(`Add as a column: ${titleOf(pickedVersion)}`, `הוספה כעמודה: ${titleOf(pickedVersion)}`)
              : undefined
          }
        >
          <Plus />
          {t('Add as a column', 'הוספה כעמודה')}
        </button>
      </div>
    </section>
  );
};
TranslationShelf.propTypes = {
  versionLangMap: PropTypes.object.isRequired,
  currObjectVersions: PropTypes.object,
  currentRef: PropTypes.string,
  openVersionInReader: PropTypes.func,
  openVersionInSidebar: PropTypes.func,
  translationLanguagePreference: PropTypes.string,
};
