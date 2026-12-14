import React, { useEffect, useMemo, useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from '../../sefaria/sefaria';
import { CheckIcon, DownIcon, SearchIcon } from './controls';
import { byPriority, heUI, isRtlLang, nativeLangName, previewText, t, uiLangName, versionName } from './util';

const FIRST_SHOWN = 4;

// Load every translation of `ref` with its text: the same (cached) request Resources › Translations makes.
// Returns { byLang, ref, heRef, isSection } once loaded, else null.
export const useTranslationsWithText = (ref, enabled = true) => {
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!enabled || !ref || ref.startsWith('Sheet')) {
      return undefined;
    }
    let live = true;
    Sefaria.getTextsFromAPIV3(ref, [{ languageFamilyName: 'translation', versionTitle: 'all' }], false)
      .then((r) => {
        if (live) {
          setResult({
            key: ref,
            byLang: Sefaria._sortVersionsIntoBuckets(r.versions || []),
            ref: r.ref || ref,
            heRef: r.heRef || ref,
            isSection: (r.textDepth || 0) > (r.sections || []).length,
          });
        }
      })
      .catch(() => live && setResult({ key: ref, byLang: {}, ref, heRef: ref, isSection: false }));
    return () => {
      live = false;
    };
  }, [ref, enabled]);
  return result && result.key === ref ? result : null;
};

// "Genesis 1:1": the segment the previews come from.
export const previewLabel = (loaded) => {
  if (!loaded) {
    return '';
  }
  if (heUI()) {
    return loaded.isSection ? `${loaded.heRef}:${Sefaria.hebrew.encodeHebrewNumeral(1)}` : loaded.heRef;
  }
  return loaded.isSection ? `${loaded.ref}:1` : loaded.ref;
};

const matches = (q, code, v) => {
  if (!q) {
    return true;
  }
  const hay = [
    code,
    nativeLangName(code),
    uiLangName(code),
    Sefaria.ISOMap?.[code]?.name,
    v.versionTitle,
    v.shortVersionTitle,
  ]
    .filter(Boolean)
    .join(' ')
    .toLowerCase();
  return hay.includes(q);
};

const VersionRow = ({ v, lang, selected, onSelect }) => {
  const preview = previewText(v.text);
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      className={`sl-a1-version ${selected ? 'sl-a1-versionOn' : ''}`}
      onClick={() => !selected && onSelect(v)}
    >
      <span className="sl-a1-radio" aria-hidden="true" />
      <span className="sl-a1-versionBody">
        {preview ? (
          <span className="sl-a1-versionPreview" lang={lang} dir={isRtlLang(lang) ? 'rtl' : 'ltr'}>
            {preview}
          </span>
        ) : null}
        <span className="sl-a1-versionTitle">
          <span lang={heUI() ? undefined : 'en'}>{versionName(v)}</span>
          {selected ? <span className="sl-a1-selected"> · {t('Selected', 'נבחר')}</span> : null}
        </span>
      </span>
    </button>
  );
};
VersionRow.propTypes = {
  v: PropTypes.object.isRequired,
  lang: PropTypes.string.isRequired,
  selected: PropTypes.bool,
  onSelect: PropTypes.func.isRequired,
};

/**
 * Every translation of one text, grouped by language: the current language open with a preview of each version,
 * other languages by their own names, and the "open every text in <language>" preference.
 */
export const VersionPicker = ({ byLang, current, eyebrow, onSelect, preference, setPreference, idPrefix }) => {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState({});
  const [showAll, setShowAll] = useState(false);
  const q = query.trim().toLowerCase();

  const currentLang = current?.lang || preference || 'en';
  const groups = useMemo(() => {
    if (!byLang) {
      return [];
    }
    return Object.entries(byLang)
      .map(([code, versions]) => ({
        code,
        versions: [...versions].sort(byPriority).filter((v) => matches(q, code, v)),
        total: versions.length,
      }))
      .filter((g) => g.versions.length)
      .sort((a, b) => (a.code === currentLang ? -1 : b.code === currentLang ? 1 : b.total - a.total));
  }, [byLang, q, currentLang]);

  if (!byLang) {
    return <div className="sl-a1-loading">{t('Loading translations…', 'טוען תרגומים…')}</div>;
  }

  const isSelected = (v) => !!current && v.versionTitle === current.versionTitle;
  const rows = (g, limit) => (
    <div role="radiogroup" aria-labelledby={`${idPrefix}-grp-${g.code}`} className="sl-a1-versions">
      {g.versions.slice(0, limit).map((v) => (
        <VersionRow key={v.versionTitle} v={v} lang={g.code} selected={isSelected(v)} onSelect={onSelect} />
      ))}
    </div>
  );

  const [first, ...others] = groups;
  const firstIsCurrent = first && first.code === currentLang;
  const limit = showAll || q ? Infinity : FIRST_SHOWN;

  return (
    <div className="sl-a1-picker">
      <div className="sl-a1-pickerTop">
        {eyebrow ? <div className="sl-a1-eyebrow">{eyebrow}</div> : null}
        <label className="sl-a1-filter">
          <SearchIcon />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t('Filter by language or translator', 'סינון לפי שפה או מתרגם')}
            aria-label={t('Filter translations', 'סינון תרגומים')}
          />
        </label>
      </div>
      <div className="sl-a1-pickerList">
        {!groups.length ? <p className="sl-a1-note">{t('No translations match.', 'אין תרגומים מתאימים.')}</p> : null}
        {firstIsCurrent ? (
          <section className="sl-a1-group">
            <h3 className="sl-a1-groupHead" id={`${idPrefix}-grp-${first.code}`}>
              <span lang={first.code}>{nativeLangName(first.code)}</span>
              {uiLangName(first.code) !== nativeLangName(first.code) ? (
                <span className="sl-a1-muted"> · {uiLangName(first.code)}</span>
              ) : null}
              <span className="sl-a1-count">{first.total}</span>
            </h3>
            {rows(first, limit)}
            {first.versions.length > limit ? (
              <button type="button" className="sl-a1-more" onClick={() => setShowAll(true)}>
                {t(
                  `Show ${first.versions.length - FIRST_SHOWN} more in ${uiLangName(first.code)}`,
                  `עוד ${first.versions.length - FIRST_SHOWN} ב${uiLangName(first.code)}`
                )}
              </button>
            ) : null}
          </section>
        ) : null}
        <div className="sl-a1-otherLangs">
          {(firstIsCurrent ? others : groups).map((g) => {
            const expanded = !!open[g.code] || !!q;
            const lead = g.versions[0];
            return (
              <section key={g.code} className="sl-a1-group sl-a1-groupOther">
                <h3 className="sl-a1-groupHeadOther">
                  <button
                    type="button"
                    id={`${idPrefix}-grp-${g.code}`}
                    aria-expanded={expanded}
                    className="sl-a1-langToggle"
                    onClick={() => setOpen({ ...open, [g.code]: !open[g.code] })}
                  >
                    <span className="sl-a1-langText">
                      <span className="sl-a1-langName">
                        <span lang={g.code}>{nativeLangName(g.code)}</span>
                        <span className="sl-a1-muted">
                          {uiLangName(g.code) !== nativeLangName(g.code) ? ` · ${uiLangName(g.code)}` : ''} · {g.total}
                        </span>
                      </span>
                      {!expanded && lead ? (
                        <span className="sl-a1-langPreview" lang={g.code} dir={isRtlLang(g.code) ? 'rtl' : 'ltr'}>
                          {previewText(lead.text)}
                        </span>
                      ) : null}
                    </span>
                    <span className={`sl-a1-chev ${expanded ? 'sl-a1-chevUp' : ''}`}>
                      <DownIcon />
                    </span>
                  </button>
                </h3>
                {expanded ? rows(g, Infinity) : null}
              </section>
            );
          })}
        </div>
      </div>
      {setPreference ? (
        <div className="sl-a1-prefBar">
          <button
            type="button"
            role="checkbox"
            aria-checked={preference === currentLang}
            className="sl-a1-check"
            onClick={() => setPreference(preference === currentLang ? null : currentLang)}
          >
            <span className="sl-a1-checkBox" aria-hidden="true">
              {preference === currentLang ? <CheckIcon /> : null}
            </span>
            <span>
              {t(
                `Open every text in ${/^[aeiou]/i.test(uiLangName(currentLang)) ? 'an' : 'a'} ${uiLangName(currentLang)} translation`,
                `לפתוח כל טקסט בתרגום ל${uiLangName(currentLang)}`
              )}
            </span>
          </button>
        </div>
      ) : null}
    </div>
  );
};
VersionPicker.propTypes = {
  byLang: PropTypes.object,
  current: PropTypes.shape({ versionTitle: PropTypes.string, lang: PropTypes.string }),
  eyebrow: PropTypes.node,
  onSelect: PropTypes.func.isRequired,
  preference: PropTypes.string,
  setPreference: PropTypes.func,
  idPrefix: PropTypes.string.isRequired,
};
