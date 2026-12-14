import React, { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from '../../sefaria/sefaria';
import Glyph from './Glyph';
import Popover, { CardChoice, Chevron, DialogHead } from './Popover';
import { L, cellsFor } from './common';

const bookDescription = (language) =>
  language === 'hebrew'
    ? L('Hebrew', 'עברית')
    : language === 'english'
      ? L('English', 'אנגלית')
      : L('English and Hebrew', 'אנגלית ועברית');

// "56 in 15 languages", from the (cached) versions list.
function useVersionCount(title) {
  const [count, setCount] = useState(null);
  useEffect(() => {
    let live = true;
    if (title) {
      Sefaria.getVersions(title)
        .then((byLang) => {
          if (!live || !byLang) return;
          const langs = Object.keys(byLang).filter((k) => byLang[k]?.length);
          setCount({ versions: langs.reduce((n, k) => n + byLang[k].length, 0), languages: langs.length });
        })
        .catch(() => {});
    }
    return () => {
      live = false;
    };
  }, [title]);
  return count;
}

/** bookLang: the square text tile beside the book title; opens "Book language". */
export const BookLang = ({ title, language, setOption, multiPanel, setTab, tab }) => {
  const count = useVersionCount(title);
  // The book page is always in Hebrew on the Hebrew site, as today (which hides the toggle there).
  if (Sefaria.interfaceLang === 'hebrew' || !setOption) return null;
  const value = ['english', 'hebrew', 'bilingual'].includes(language) ? language : 'english';
  const options = [
    { value: 'english', label: 'English', lang: 'en' },
    { value: 'hebrew', label: 'עברית', lang: 'he' },
    { value: 'bilingual', label: L('Both', 'שתיהן') },
  ].map((o) => ({ ...o, art: <Glyph register="text" {...cellsFor(o.value)} split="heRight" size="lg" /> }));
  return (
    <Popover
      sheet={!multiPanel}
      buttonLabel={`${L('Book language', 'שפת הספר')}: ${bookDescription(value)}`}
      buttonClassName="sl-b1-tileBtn--book"
      buttonContent={<Glyph register="text" {...cellsFor(value)} split="heRight" />}
      panelClassName="sl-b1-panel--book"
    >
      {({ close, titleId }) => (
        <>
          <DialogHead
            titleId={titleId}
            title={L('Book language', 'שפת הספר')}
            subtitle={L('Titles, chapters, portions and description', 'כותרות, פרקים, פרשות ותיאור')}
            close={multiPanel ? null : () => close(true)}
          />
          <CardChoice value={value} onChange={(v) => setOption('language', v)} options={options} />
          {setTab ? (
            <button
              type="button"
              className="sl-b1-footLink"
              onClick={() => {
                setTab('versions');
                close(true);
              }}
            >
              <span>
                <span className="sl-b1-footLinkStrong">{L('Versions', 'גרסאות')}</span>
                {count
                  ? L(
                      ` · ${count.versions} in ${count.languages} languages`,
                      ` · ${count.versions} ב־${count.languages} שפות`
                    )
                  : null}
              </span>
              <Chevron />
            </button>
          ) : null}
        </>
      )}
    </Popover>
  );
};
BookLang.propTypes = {
  title: PropTypes.string,
  language: PropTypes.string,
  setOption: PropTypes.func,
  multiPanel: PropTypes.bool,
  setTab: PropTypes.func,
  tab: PropTypes.string,
};

/**
 * bookBar: with "Both", show the Hebrew title under the English one. The book page itself renders "Both" as English
 * (ReaderPanel collapses bilingual to English for menus), so this is what makes the second filled cell true.
 */
export const BookBar = ({ language, heTitle }) =>
  Sefaria.interfaceLang !== 'hebrew' && language === 'bilingual' && heTitle ? (
    <div className="sl-b1-bookHeTitle" lang="he" dir="rtl">
      {heTitle}
    </div>
  ) : null;
BookBar.propTypes = { language: PropTypes.string, heTitle: PropTypes.string };
