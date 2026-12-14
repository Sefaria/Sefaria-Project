// bookBar: under the book title. "Book info: English | עברית" switches the title, chapter grid, portions and
// About text (the page chrome stays in the site language), plus the reader's own chips, which here set the
// defaults for when you start reading. bookLang renders nothing: today's struck A/א is gone.
//
// Book info and reading language are one setting in today's app (the panel's `language`), so the bar keeps
// the reading choice itself and applies it the moment a link into the text is clicked.
import React, { useEffect, useRef, useState } from 'react';
import Sefaria from '../../sefaria/sefaria';
import { app } from '../app';
import { a2 } from './state';
import { makeModel, nativeName, shortTitle } from './model';
import { AaChip, ShowChip, TranslationChip } from './chips';
import { PopChip, RadioList, Segmented, isHe, t, uiDir } from './ui';

export const BookLang = () => null;

// The translation that "Start reading" would open: the panel's, the saved preference, the preferred
// language's first, else the first English one.
const pickTranslation = (versions, title, currVersions) => {
  const translations = versions.filter((v) => !v.isSource);
  let prefTitle = null;
  try {
    prefTitle = Sefaria.versionPreferences?.getVersionPref(title)?.en || null;
  } catch (e) {
    prefTitle = null;
  }
  const want = currVersions?.en?.versionTitle || prefTitle;
  const langPref = app.getTranslationLanguagePreference();
  return (
    (want && translations.find((v) => v.versionTitle === want)) ||
    (langPref && translations.find((v) => v.actualLanguage === langPref)) ||
    translations.find((v) => v.actualLanguage === 'en') ||
    translations[0]
  );
};

function BookTranslationChip({ m, versions, title, onPick, onAllVersions }) {
  const lang = m.trV?.actualLanguage || 'en';
  const list = versions.filter((v) => !v.isSource && v.actualLanguage === lang);
  const others = versions.filter((v) => !v.isSource && v.actualLanguage !== lang);
  const labelId = 'sl-a2-booktr-label';
  return (
    <PopChip
      panelLabel={t('Translation', 'תרגום')}
      panelClassName="sl-a2-booktrpanel"
      renderChip={(p) => <TranslationChip m={m} {...p} />}
    >
      {(close) => (
        <>
          <div id={labelId} className="sl-a2-menutitle">
            <span lang={lang}>{nativeName(lang)}</span> · {t('Translation to read', 'תרגום לקריאה')}
          </div>
          <RadioList
            labelledBy={labelId}
            className="sl-a2-scrolllist"
            value={m.trV?.versionTitle}
            onChange={(vt) => {
              const v = list.find((x) => x.versionTitle === vt);
              onPick(v);
              close();
            }}
            options={list.map((v) => ({
              value: v.versionTitle,
              title: <span dir="auto">{shortTitle(v)}</span>,
            }))}
          />
          <button
            type="button"
            className="sl-a2-linkbtn"
            onClick={() => {
              close();
              onAllVersions();
            }}
          >
            {others.length
              ? t(
                  `All versions, in ${new Set(others.map((v) => v.actualLanguage)).size + 1} languages ›`,
                  `כל הגרסאות, ב-${new Set(others.map((v) => v.actualLanguage)).size + 1} שפות ›`
                )
              : t('All versions ›', 'כל הגרסאות ›')}
          </button>
        </>
      )}
    </PopChip>
  );
}

export function BookBar(props) {
  const { settings = {}, setOption, title, heTitle, category, currVersions, setTab } = props;
  const he = isHe();
  const rootRef = useRef(null);
  const [versions, setVersions] = useState([]);
  const [readingLang, setReadingLangState] = useState(
    () => a2.readingLang || app.getDefaultPanelSettings()?.language || settings.language || 'bilingual'
  );
  const [, setPicked] = useState(0);
  const live = useRef({});
  live.current = { readingLang, settings, setOption };

  useEffect(() => {
    let on = true;
    Sefaria.getVersions(title)
      .then((r) => on && setVersions(Object.values(r || {}).flat()))
      .catch(() => {});
    return () => {
      on = false;
    };
  }, [title]);

  // Apply the reading choice when a link into the text is clicked (Start/Continue reading, chapters, portions).
  // A native listener on .bookPage runs before React's delegated click handlers open the text.
  useEffect(() => {
    const root = rootRef.current?.closest('.bookPage');
    if (!root) {
      return undefined;
    }
    const onClick = (e) => {
      const a = e.target.closest?.('a[href]');
      if (!a || !root.contains(a) || rootRef.current?.contains(a)) {
        return;
      }
      const href = a.getAttribute('href') || '';
      if (!href.startsWith('/')) {
        return;
      }
      let path = href.slice(1).split('?')[0];
      try {
        path = decodeURIComponent(path);
      } catch (err) {
        // keep the raw path
      }
      const intoText = a.classList.contains('sectionLink') || a.classList.contains('readButton') || Sefaria.isRef(path);
      if (!intoText) {
        return;
      }
      const { readingLang: lang, settings: s, setOption: set } = live.current;
      if (lang && s.language !== lang) {
        set('language', lang);
      }
      app.setDefaultOption('language', lang);
    };
    root.addEventListener('click', onClick);
    return () => root.removeEventListener('click', onClick);
  }, []);

  const infoLang = settings.language === 'hebrew' ? 'he' : 'en';

  // The About text renders in the interface language only; while Book info is Hebrew, show the index's
  // Hebrew description in its place (an approximation from outside the sidebar module).
  const heDesc = props.indexDetails?.heDesc || props.indexDetails?.heShortDesc;
  useEffect(() => {
    if (he || infoLang !== 'he' || !heDesc) {
      return undefined;
    }
    const page = rootRef.current?.closest('.bookPage');
    const english = [...(page?.querySelectorAll('.navSidebarModule > span.int-en, .about span.int-en') || [])].find(
      (el) => el.querySelector('.reactMarkdown')
    );
    const module = english?.parentElement;
    if (!module) {
      return undefined;
    }
    const box = document.createElement('div');
    box.className = 'sl-a2-heabout';
    box.dir = 'rtl';
    box.lang = 'he';
    heDesc
      .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
      .replace(/[*_]{2}/g, '')
      .split(/\n\s*\n/)
      .filter((para) => para.trim())
      .forEach((para) => {
        const p = document.createElement('p');
        p.textContent = para.trim();
        box.appendChild(p);
      });
    module.setAttribute('data-sl-a2-he', '1');
    english.after(box);
    return () => {
      box.remove();
      module.removeAttribute('data-sl-a2-he');
    };
  }, [infoLang, heDesc, he]);
  const setInfo = (v) => {
    if (v === 'he') {
      setOption('language', 'hebrew');
    } else {
      setOption('language', readingLang === 'hebrew' ? 'english' : readingLang);
    }
  };
  const setReadingLang = (l) => {
    setReadingLangState(l);
    a2.readingLang = l;
    // In Hebrew the book page always shows Hebrew info, so the panel language can follow the reading choice;
    // in English it does whenever that keeps the info in English.
    if (he || (infoLang === 'en' && l !== 'hebrew')) {
      setOption('language', l);
    }
  };

  const trV = pickTranslation(versions, title, currVersions);
  const m = makeModel({
    surface: 'book',
    language: readingLang,
    setLanguage: setReadingLang,
    settings,
    setOption,
    versions,
    trTitle: trV?.versionTitle,
    category,
    book: title,
  });

  const showAllVersions = () => {
    setTab?.('versions');
    setTimeout(() => {
      const tabs = rootRef.current?.closest('.bookPage')?.querySelector('.tabs, .largeTabs');
      tabs?.scrollIntoView?.({ block: 'start', behavior: 'smooth' });
    }, 50);
  };

  return (
    <div
      ref={rootRef}
      role="toolbar"
      aria-label={t(`Language for ${title}`, `שפה עבור ${heTitle || title}`)}
      dir={uiDir()}
      className="sl-a2-bar sl-a2-bookbar"
    >
      {he ? null : (
        <>
          <span id="sl-a2-info-label" className="sl-a2-label">
            {t('Book info', 'מידע על הספר')}
          </span>
          <Segmented
            labelledBy="sl-a2-info-label"
            className="sl-a2-infoseg"
            value={infoLang}
            onChange={setInfo}
            options={[
              { value: 'en', content: 'English', lang: 'en' },
              { value: 'he', content: 'עברית', lang: 'he' },
            ]}
          />
          <span className="sl-a2-div" aria-hidden="true" />
        </>
      )}
      <ShowChip m={m} ariaPrefix={t('Opens in', 'נפתח ב')} />
      {m.hasTranslation ? (
        <BookTranslationChip
          m={m}
          versions={versions}
          title={title}
          onAllVersions={showAllVersions}
          onPick={(v) => {
            if (v) {
              Sefaria.setVersionPreference(title, v.versionTitle, 'en');
              setPicked((n) => n + 1);
            }
          }}
        />
      ) : null}
      <AaChip m={m} items={['layout', 'size', 'vowels', 'cantillation', 'aliyot', 'punctuation']} />
    </div>
  );
}
