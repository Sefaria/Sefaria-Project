// translations: the Resources › Translations sidebar gets language chips (each language in its own name)
// that filter the list, and the "open every text in <language>" preference that left the globe.
// TranslationSheet: the phone's bottom sheet, opened by the bar's translation chip.
import React, { useEffect, useMemo, useRef, useState } from 'react';
import ReactDOM from 'react-dom';
import Sefaria from '../../sefaria/sefaria';
import { app } from '../app';
import { a2, setA2 } from './state';
import { CheckRow, CloseIcon, cx, isHe, t, uiDir } from './ui';
import { langName, nativeName, shortTitle } from './model';

const MAX_CHIPS = 7;

// Current language first, then the preferred one, then by how many translations each has.
export const sortLangs = (map, first, pref) =>
  Object.keys(map || {})
    .filter((l) => (map[l] || []).length)
    .sort((a, b) => {
      const rank = (l) => (l === first ? 0 : l === pref ? 1 : 2);
      return rank(a) - rank(b) || map[b].length - map[a].length || a.localeCompare(b);
    });

export function LangChips({ langs, map, value, onChange, pill }) {
  const [all, setAll] = useState(false);
  const refs = useRef([]);
  const shown = all || langs.length <= MAX_CHIPS + 1 ? langs : langs.slice(0, MAX_CHIPS);
  // Keep the chosen language visible even when it is past the fold.
  if (!shown.includes(value) && langs.includes(value)) {
    shown.push(value);
  }
  const onKeyDown = (e, i) => {
    const rtl = isHe();
    const keys = { ArrowRight: rtl ? -1 : 1, ArrowLeft: rtl ? 1 : -1 };
    if (!(e.key in keys)) {
      return;
    }
    e.preventDefault();
    const n = (i + keys[e.key] + shown.length) % shown.length;
    refs.current[n]?.focus();
    onChange(shown[n]);
  };
  return (
    <div className={cx('sl-a2-langchips', pill && 'sl-a2-langchips-pill')}>
      <div role="radiogroup" aria-label={t('Translation language', 'שפת התרגום')} className="sl-a2-langchiprow">
        {shown.map((l, i) => (
          <button
            key={l}
            type="button"
            role="radio"
            aria-checked={l === value}
            tabIndex={l === value ? 0 : -1}
            ref={(el) => (refs.current[i] = el)}
            lang={l}
            className={cx('sl-a2-langchip', l === value && 'sl-a2-langon')}
            onClick={() => onChange(l)}
            onKeyDown={(e) => onKeyDown(e, i)}
          >
            <bdi>{nativeName(l)}</bdi>{' '}
            <span className="sl-a2-count" lang="en">
              {map[l].length}
            </span>
          </button>
        ))}
        {langs.length > shown.length ? (
          <button type="button" className="sl-a2-langchip sl-a2-more" onClick={() => setAll(true)}>
            {t(`${langs.length - shown.length} more`, `עוד ${langs.length - shown.length}`)}
          </button>
        ) : null}
      </div>
    </div>
  );
}

// "Open every text in <language> when there is a translation" = the translation language preference.
export function PrefRow({ lang, pref, setPref }) {
  const name = langName(lang);
  return (
    <div className="sl-a2-pref">
      <CheckRow checked={pref === lang} onChange={(on) => setPref(on ? lang : null)}>
        {t(`Open every text in ${name} when there is a translation`, `לפתוח כל טקסט ב${name} כשיש תרגום`)}
      </CheckRow>
      {pref && pref !== lang ? (
        <div className="sl-a2-prefnote">
          {t(
            `Texts now open in ${langName(pref)} when there is a translation.`,
            `טקסטים נפתחים עכשיו ב${langName(pref)} כשיש תרגום.`
          )}
        </div>
      ) : null}
    </div>
  );
}

const usePref = (initial) => {
  const [pref, setLocal] = useState(initial || app.getTranslationLanguagePreference() || null);
  useEffect(() => {
    if (initial !== undefined) {
      setLocal(initial || null);
    }
  }, [initial]);
  const setPref = (lang) => {
    setLocal(lang);
    app.setTranslationLanguagePreference(lang);
  };
  return [pref, setPref];
};

const refLabel = (ref) => {
  if (!ref) {
    return '';
  }
  if (isHe()) {
    try {
      return Sefaria.getRefFromCache?.(ref)?.heRef || Sefaria.ref(ref)?.heRef || ref;
    } catch (e) {
      return ref;
    }
  }
  return ref;
};

export default function Translations(props) {
  const {
    versionLangMap,
    currObjectVersions,
    srefs,
    openVersionInReader,
    openVersionInSidebar,
    onRangeClick,
    translationLanguagePreference,
    VersionsBlocksList,
  } = props;
  // Tell the bar its translation chip is "open" while this sidebar is up.
  useEffect(() => {
    setA2({ translationsOpen: a2.translationsOpen + 1 });
    return () => setA2({ translationsOpen: Math.max(0, a2.translationsOpen - 1) });
  }, []);
  const [pref, setPref] = usePref(translationLanguagePreference);
  const current = currObjectVersions?.en?.actualLanguage;
  const langs = useMemo(() => sortLangs(versionLangMap, current, pref), [versionLangMap, current]);
  const [chosen, setChosen] = useState(null);
  const active = chosen && langs.includes(chosen) ? chosen : langs[0];
  if (!active) {
    return props.fallback;
  }
  return (
    <div className="sl-a2-trans" dir={uiDir()}>
      <div className="sl-a2-transhead">
        <h3 className="sl-a2-transtitle">{t('Translations', 'תרגומים')}</h3>
        <div className="sl-a2-transsub">
          {t('Previewing', 'תצוגה מקדימה של')} <span className="sl-a2-ref">{refLabel(srefs?.[0])}</span>
          {' · '}
          {t(`${langs.length} ${langs.length === 1 ? 'language' : 'languages'}`, `${langs.length} שפות`)}
        </div>
      </div>
      <LangChips langs={langs} map={versionLangMap} value={active} onChange={setChosen} />
      <div className="sl-a2-translist">
        <VersionsBlocksList
          versionsByLanguages={{ [active]: versionLangMap[active] }}
          currObjectVersions={currObjectVersions}
          sortPrioritizeLanugage={active}
          currentRef={srefs[0]}
          openVersionInReader={openVersionInReader}
          openVersionInSidebar={openVersionInSidebar}
          viewExtendedNotes={undefined}
          inTranslationBox={true}
          showNotes={false}
          showLanguageHeaders={false}
          srefs={srefs}
          onRangeClick={onRangeClick}
        />
      </div>
      <div className="sl-a2-transfoot">
        <PrefRow lang={active} pref={pref} setPref={setPref} />
      </div>
    </div>
  );
}

// First segment of a version's text, without footnotes or markup.
const previewText = (text) => {
  let s = text;
  while (Array.isArray(s)) {
    s = s.find((x) => (Array.isArray(x) ? x.length : !!x)) ?? s[0];
  }
  if (typeof s !== 'string') {
    return '';
  }
  const div = document.createElement('div');
  div.innerHTML = s;
  div.querySelectorAll('i.footnote, sup.footnote-marker, .footnote').forEach((n) => n.remove());
  return div.textContent.trim();
};

export function TranslationSheet({ m, previewRef, panelPosition, currentRef, onClose }) {
  const [map, setMap] = useState(null);
  const [pref, setPref] = usePref(app.getTranslationLanguagePreference());
  const [chosen, setChosen] = useState(null);
  const closeRef = useRef(null);
  const sheetRef = useRef(null);
  useEffect(() => {
    let live = true;
    Sefaria.getAllTranslationsWithText(previewRef)
      .then((r) => live && setMap(r || {}))
      .catch(() => live && setMap({}));
    return () => {
      live = false;
    };
  }, [previewRef]);
  useEffect(() => {
    const opener = document.activeElement;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    closeRef.current?.focus();
    return () => {
      document.body.style.overflow = overflow;
      opener?.focus?.();
    };
  }, []);
  const langs = useMemo(() => sortLangs(map, m.trCode, pref), [map]);
  const active = chosen && langs.includes(chosen) ? chosen : langs[0];
  const selectedTitle = m.trV?.versionTitle;
  const select = (v) => {
    app.selectVersion(panelPosition, v.versionTitle, 'en', v.languageFamilyName);
    Sefaria.setVersionPreference(currentRef, v.versionTitle, 'en');
    onClose();
  };
  const onKeyDown = (e) => {
    // Keep keys inside the sheet: ReaderPanel closes on Escape, and Tab should not leave a modal.
    e.stopPropagation();
    if (e.key === 'Escape') {
      onClose();
    } else if (e.key === 'Tab') {
      const f = sheetRef.current?.querySelectorAll('button:not([disabled]), input, a[href]');
      if (!f?.length) {
        return;
      }
      const first = f[0];
      const last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  };
  const list = (active && map?.[active]) || [];
  return ReactDOM.createPortal(
    <div className="sl-a2-sheetwrap" dir={uiDir()} onKeyDown={onKeyDown} onClick={(e) => e.stopPropagation()}>
      <div className="sl-a2-scrim" onClick={onClose} aria-hidden="true" />
      <section
        className={cx('sl-a2-sheet', isHe() && 'sl-a2-he')}
        role="dialog"
        aria-modal="true"
        aria-labelledby="sl-a2-sheet-title"
        ref={sheetRef}
      >
        <div className="sl-a2-grab" aria-hidden="true" />
        <div className="sl-a2-sheethead">
          <div className="sl-a2-sheethead-text">
            <h2 id="sl-a2-sheet-title">{t('Translation', 'תרגום')}</h2>
            <div className="sl-a2-transsub">
              {t('Previewing', 'תצוגה מקדימה של')} <span className="sl-a2-ref">{refLabel(previewRef)}</span>
            </div>
          </div>
          <button
            type="button"
            ref={closeRef}
            className="sl-a2-iconbtn"
            aria-label={t('Close translations', 'סגירת התרגומים')}
            onClick={onClose}
          >
            <CloseIcon />
          </button>
        </div>
        {map === null ? (
          <div className="sl-a2-sheetmsg">{t('Loading…', 'טוען…')}</div>
        ) : !langs.length ? (
          <div className="sl-a2-sheetmsg">{t('No translations for this text yet.', 'אין עדיין תרגומים לטקסט זה.')}</div>
        ) : (
          <>
            <LangChips pill langs={langs} map={map} value={active} onChange={setChosen} />
            <div
              role="radiogroup"
              aria-label={t(`${langName(active)} translations`, `תרגומים ב${langName(active)}`)}
              className="sl-a2-sheetlist"
            >
              {list.map((v) => {
                const on = v.versionTitle === selectedTitle;
                return (
                  <button
                    key={v.versionTitle}
                    type="button"
                    role="radio"
                    aria-checked={on}
                    className={cx('sl-a2-sheetitem', on && 'sl-a2-radioon')}
                    onClick={() => select(v)}
                  >
                    <span className="sl-a2-dot" aria-hidden="true" />
                    <span className="sl-a2-sheetitem-text">
                      <span className="sl-a2-preview" dir={v.direction || 'auto'} lang={v.actualLanguage}>
                        {previewText(v.text)}
                      </span>
                      <span className="sl-a2-vtitle">
                        <span dir="auto">{shortTitle(v)}</span>
                        {on ? <span className="sl-a2-selected"> · {t('Selected', 'נבחר')}</span> : null}
                      </span>
                    </span>
                  </button>
                );
              })}
            </div>
            <div className="sl-a2-sheetfoot">
              <PrefRow lang={active} pref={pref} setPref={setPref} />
            </div>
          </>
        )}
      </section>
    </div>,
    document.body
  );
}
