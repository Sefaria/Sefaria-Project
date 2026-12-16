// bookLang: the book's two titles, "Genesis | בְּרֵאשִׁית", are the control for the book page's language.
// bookBar: under them, the column heads the reader will open with (source and translation, each naming its version).
import React, { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from '../../sefaria/sefaria';
import { app } from '../app';
import { findVersion, hasText, isHebrewUI, nativeName, t, translationCode, uiDir, versionName } from './util';
import { Check, Chevron, Plus } from './icons';

// What the book page shows. In the Hebrew interface the book page is always Hebrew (ReaderPanel forces it).
const shownLanguage = (language) => (isHebrewUI() || language === 'hebrew' ? 'hebrew' : 'english');

export const BookTitles = ({ title, heTitle, category, language, setOption }) => {
  const shown = shownLanguage(language);
  const cats = (Sefaria.index(title)?.categories || [category]).filter(Boolean).slice(0, 2);
  const lockedHebrew = isHebrewUI();
  const tiles = {
    english: {
      lang: 'en',
      dir: 'ltr',
      title,
      sub: cats.join(' · '),
    },
    hebrew: {
      lang: 'he',
      dir: 'rtl',
      title: heTitle,
      sub: cats.map((c) => Sefaria.hebrewTerm(c)).join(' · '),
    },
  };
  const order = lockedHebrew ? ['hebrew', 'english'] : ['english', 'hebrew'];
  const choose = (lang) => {
    if (lang !== shown && !(lockedHebrew && lang === 'english')) {
      setOption('language', lang);
    }
  };
  const onKeyDown = (e) => {
    if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key) && !lockedHebrew) {
      e.preventDefault();
      const next = shown === 'english' ? 'hebrew' : 'english';
      choose(next);
      e.currentTarget.querySelector(`[data-lang="${next}"]`)?.focus();
    }
  };
  return (
    <div className="sl-b2-bookTitles" dir={uiDir()}>
      <div id="sl-b2-bookTitles-label" className="sl-b2-eyebrow">
        {t('Show this book in', 'הצגת הספר ב')}
      </div>
      <div role="radiogroup" aria-labelledby="sl-b2-bookTitles-label" className="sl-b2-titlePair" onKeyDown={onKeyDown}>
        {order.map((key, i) => {
          const tile = tiles[key];
          const checked = shown === key;
          const disabled = lockedHebrew && key === 'english';
          return (
            <React.Fragment key={key}>
              {i === 1 && <span className="sl-b2-titlePair-rule" aria-hidden="true" />}
              <button
                type="button"
                role="radio"
                aria-checked={checked}
                aria-disabled={disabled || undefined}
                tabIndex={checked ? 0 : -1}
                data-lang={key}
                lang={tile.lang}
                dir={tile.dir}
                title={disabled ? 'בממשק העברי דף הספר מוצג בעברית' : undefined}
                className={`sl-b2-titleTile${checked ? ' is-on' : ''}${disabled ? ' is-locked' : ''}`}
                onClick={() => choose(key)}
              >
                <span className="sl-b2-titleTile-title">{tile.title}</span>
                {tile.sub && <span className="sl-b2-titleTile-sub">{tile.sub}</span>}
                {checked && (
                  <span className="sl-b2-titleTile-check">
                    <Check size={18} />
                  </span>
                )}
              </button>
            </React.Fragment>
          );
        })}
      </div>
    </div>
  );
};
BookTitles.propTypes = {
  title: PropTypes.string,
  heTitle: PropTypes.string,
  category: PropTypes.string,
  language: PropTypes.string,
  setOption: PropTypes.func,
};

// Which version each column will open with: the reader's own choice for the first section of the book.
const useOpeningVersions = (firstRef, currVersions) => {
  const [data, setData] = useState(null);
  const en = currVersions?.en?.versionTitle;
  const he = currVersions?.he?.versionTitle;
  useEffect(() => {
    if (!firstRef) {
      return undefined;
    }
    let live = true;
    Sefaria.getTextFromCurrVersions(firstRef, currVersions || {}, app.getTranslationLanguagePreference())
      .then((d) => live && setData(d))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [firstRef, en, he]);
  return data;
};

export const BookHeads = ({ language, setOption, setTab, currVersions, indexDetails }) => {
  const data = useOpeningVersions(indexDetails?.firstSectionRef, currVersions);
  if (!indexDetails?.firstSectionRef) {
    return null;
  }
  const lang = language || 'bilingual';
  const showSource = lang !== 'english';
  const showTranslation = lang !== 'hebrew';
  const hasTranslation = !data || hasText(data.text);
  const code = data ? translationCode(data) : 'en';
  const sourceName = data ? versionName(findVersion(data, data.heVersionTitle, true), data.heVersionTitle, true) : '…';
  const translationName = data ? versionName(findVersion(data, data.versionTitle, false), data.versionTitle) : '…';
  const toVersions = () => {
    setTab?.('versions');
    setTimeout(() => {
      document.querySelector('.bookPage .tabs')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 50);
  };
  const source = showSource ? (
    <button
      key="source"
      type="button"
      className="sl-b2-chip"
      dir="rtl"
      lang="he"
      aria-label={t(`Source column: ${sourceName}. Change`, `עמודת המקור: ${sourceName}. החלפה`)}
      onClick={toVersions}
    >
      <span className="sl-b2-chip-lang sl-b2-he">מקור</span>
      <span className="sl-b2-chip-version sl-b2-he">{sourceName}</span>
      <Chevron />
    </button>
  ) : (
    <button
      key="source"
      type="button"
      className="sl-b2-chip sl-b2-chip-add"
      lang="he"
      aria-label={t('Add the source column', 'הוספת עמודת המקור')}
      onClick={() => setOption('language', 'bilingual')}
    >
      <Plus />
      <span className="sl-b2-he">מקור</span>
    </button>
  );
  const translation = !hasTranslation ? null : showTranslation ? (
    <button
      key="translation"
      type="button"
      className="sl-b2-chip"
      dir="ltr"
      lang={code}
      aria-label={t(`Translation column: ${translationName}. Change`, `עמודת התרגום: ${translationName}. החלפה`)}
      onClick={toVersions}
    >
      <span className="sl-b2-chip-lang">{nativeName(code)}</span>
      <span className="sl-b2-chip-version">{translationName}</span>
      <Chevron />
    </button>
  ) : (
    <button
      key="translation"
      type="button"
      className="sl-b2-chip sl-b2-chip-add"
      lang={code}
      aria-label={t(`Add the ${nativeName(code)} column`, `הוספת עמודת ה${nativeName(code)}`)}
      onClick={() => setOption('language', 'bilingual')}
    >
      <Plus />
      <span>{nativeName(code)}</span>
    </button>
  );
  return (
    <div className="sl-b2-bookHeads" dir={uiDir()}>
      <span className="sl-b2-bookHeads-label">{t('Reader opens with', 'הטקסט ייפתח עם')}</span>
      <div className="sl-b2-bookHeads-chips">
        {source}
        {translation}
      </div>
    </div>
  );
};
BookHeads.propTypes = {
  language: PropTypes.string,
  setOption: PropTypes.func,
  setTab: PropTypes.func,
  currVersions: PropTypes.object,
  indexDetails: PropTypes.object,
};
