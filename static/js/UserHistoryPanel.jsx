import React, { useState, useEffect, useRef } from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from './sefaria/sefaria';
import { useScrollToLoad } from './Hooks';
import { NavSidebar } from './NavSidebar';
import { NotesList } from './NoteListing';
import { SheetBlock, TextPassage } from './Story';
import { LanguageToggleButton, LoadingMessage, InterfaceText } from './Misc';
import Util from './sefaria/util';
import Button from './common/Button';
import { CurrentlyLearningHistory, HistoryOffMessage } from './CurrentlyLearning';

const UserHistoryPanel = ({ menuOpen, toggleLanguage, openDisplaySettings, openNav, compare, toggleSignUpModal }) => {
  const [notes, setNotes] = useState(null);
  const [historyView, setHistoryView] = useState('books'); // the library's history page: 'books' | 'activity'
  const contentRef = useRef();
  // The Currently Learning history page (tabs, Texts view, paging) is library-only; Voices keeps one list, as on prod
  // (the new icons and no language toggle apply to both, Penina 2026-12-13)
  const inLibrary = Sefaria.activeModule === 'library';
  const hasBooksView = menuOpen === 'history' && inLibrary && Sefaria.is_history_enabled;
  // Voices only (Saved and History, as on prod); the library has none (Penina, 2026-12-13)
  const showLanguageToggle = !inLibrary && Sefaria.interfaceLang !== 'hebrew' && Sefaria._siteSettings.TORAH_SPECIFIC;

  useEffect(() => {
    if (menuOpen === 'notes' && Sefaria.activeModule === 'library') {
      Sefaria.allPrivateNotes((data) => {
        if (Array.isArray(data)) {
          const flattenedNotes = data.map(({ ref, text, _id }) => ({ ref, text, _id }));
          setNotes(flattenedNotes);
        } else {
          console.error('Unexpected data format:', data);
        }
      });
    }
  }, [menuOpen]);

  const currentDataStore = menuOpen === 'saved' ? Sefaria.saved : Sefaria.userHistory;
  const store = {
    loaded: currentDataStore?.loaded || false,
    items: currentDataStore?.items || [],
  };

  const title = (
    <span className="sans-serif">
      <a
        href="/saved"
        data-target-module={Sefaria.activeModule === 'library' ? Sefaria.LIBRARY_MODULE : Sefaria.VOICES_MODULE}
        className={'navTitleTab' + (menuOpen === 'saved' ? ' current' : '')}
        onKeyDown={(e) => Util.handleKeyboardClick(e)}
      >
        <img src="/static/icons/lucide_star.svg" alt={Sefaria._('common.saved')} />
        <InterfaceText>common.saved</InterfaceText>
      </a>
      <a
        href="/history"
        className={'navTitleTab' + (menuOpen === 'history' ? ' current' : '')}
        data-target-module={Sefaria.activeModule === 'library' ? Sefaria.LIBRARY_MODULE : Sefaria.VOICES_MODULE}
        onKeyDown={(e) => Util.handleKeyboardClick(e)}
      >
        <img src="/static/icons/lucide_history.svg" alt={Sefaria._('common.history')} />
        <InterfaceText>common.history</InterfaceText>
      </a>
      {Sefaria.activeModule === 'library' && (
        <a
          href="/texts/notes"
          className={'navTitleTab' + (menuOpen === 'notes' ? ' current' : '')}
          onKeyDown={(e) => Util.handleKeyboardClick(e)}
        >
          <img src="/static/icons/lucide_square_pen.svg" alt={Sefaria._('user_history_panel.notes')} />
          <InterfaceText>user_history_panel.notes</InterfaceText>
        </a>
      )}
    </span>
  );

  const sidebarModules = [{ type: 'Promo' }, { type: 'GetTheApp' }, { type: 'SupportSefaria' }];

  const navMenuClasses = classNames({ readerNavMenu: 1, compare, noLangToggleInHebrew: 1 });

  return (
    <div className={navMenuClasses}>
      <div className="content" ref={contentRef}>
        <div className="sidebarLayout">
          <div className="contentInner">
            <div className="navTitle sans-serif-in-hebrew">
              <h1>{title}</h1>
              {/* Language toggle: Voices' Saved and History pages only, beside the title on desktop and phones, as on prod.
                  The library has none on Saved, History or Notes: passages follow the reader's language setting
                  (Penina, 2026-12-13). */}
              {showLanguageToggle && <LanguageToggleButton toggleLanguage={toggleLanguage} />}
            </div>
            {hasBooksView && (
              <div className="clViewToggle" role="group" aria-label={Sefaria._('common.history')}>
                {[
                  ['books', 'currently_learning.history_tabs.texts'], // "Texts" (Penina, 2026-12-13; was "Books")
                  ['activity', 'currently_learning.history_tabs.activity'],
                ].map(([view, label]) => (
                  <button
                    key={view}
                    type="button"
                    className={'clViewToggleButton' + (historyView === view ? ' current' : '')}
                    aria-pressed={historyView === view}
                    onClick={() => setHistoryView(view)}
                  >
                    <InterfaceText>{label}</InterfaceText>
                  </button>
                ))}
              </div>
            )}
            {menuOpen === 'notes' ? (
              <NotesList notes={notes} onDeleteNote={(noteId) => setNotes(notes.filter((n) => n._id !== noteId))} />
            ) : menuOpen === 'history' && inLibrary && !Sefaria.is_history_enabled ? (
              // Library, reading history off: the same note as the header icon's (Penina, 2026-12-13). Voices keeps
              // its own message, as on prod.
              <HistoryOffMessage />
            ) : hasBooksView && historyView === 'books' ? (
              <CurrentlyLearningHistory />
            ) : (
              <UserHistoryList
                store={store}
                scrollableRef={contentRef}
                menuOpen={menuOpen}
                toggleSignUpModal={toggleSignUpModal}
                key={menuOpen}
              />
            )}
          </div>
          <NavSidebar sidebarModules={sidebarModules} />
        </div>
      </div>
    </div>
  );
};

UserHistoryPanel.propTypes = {
  toggleLanguage: PropTypes.func.isRequired,
  openDisplaySettings: PropTypes.func.isRequired,
  openNav: PropTypes.func,
  compare: PropTypes.bool,
  menuOpen: PropTypes.string.isRequired,
};

const ACTIVITY_PAGE_SIZE = 10;

const dedupeItems = (items) => {
  /*
  Deduplicates consecutive items with the same book or sheet_id.  
  Essentially, we don't want two history items in a row that are of the same book (or if we're in voices, the same sheet).
  :param items: list of UserHistory objects to deduplicate
  :return: list of deduplicated items
  */
  const deduped = [];
  const key = Sefaria.activeModule === Sefaria.VOICES_MODULE ? 'sheet_id' : 'book';
  let prevValue;
  for (const item of items) {
    if (item[key] !== prevValue) {
      // item[key] is the name of the sheet or book
      deduped.push(item);
      prevValue = item[key];
    }
  }
  return deduped;
};

const UserHistoryList = ({ store, scrollableRef, menuOpen, toggleSignUpModal }) => {
  // Store raw items in state (never deduped)
  const [rawItems, setRawItems] = useState(store.loaded ? store.items.slice() : null);

  const params = new URLSearchParams({
    saved: +(menuOpen === 'saved'),
    sheets_only: +(Sefaria.activeModule === Sefaria.VOICES_MODULE),
    secondary: 0,
    annotate: 1,
  });

  // The library's "All activity": 10 entries, then "Show more" adds 10, instead of loading on scroll (Penina,
  // 2026-12-13). Back-to-back reads in one book are one entry, so a page of saves can add few entries: it keeps
  // fetching until there are enough. Saved items and the voices module still load on scroll.
  const paged = menuOpen === 'history' && Sefaria.activeModule === 'library';
  const [visible, setVisible] = useState(ACTIVITY_PAGE_SIZE);

  const loader = useScrollToLoad({
    loadOnScroll: !paged,
    scrollableRef: scrollableRef,
    url: `/api/profile/user_history?${params.toString()}`,
    setter: (data) => {
      if (!store.loaded) {
        store.items = []; // Initialize items only once
        store.loaded = true;
      }

      // Push the raw data into the store (no deduping yet)
      store.items.push(...data);

      // Update state with raw data - useMemo will handle transformation
      setRawItems(store.items.slice());
    },
    itemsPreLoaded: rawItems ? rawItems.length : 0,
  });

  // Compute display items: dedupe for history, keep as-is for saved
  let items;
  if (rawItems) {
    items = menuOpen === 'saved' ? rawItems : dedupeItems(rawItems);
  }

  useEffect(() => {
    if (paged && items && items.length <= visible && !loader.isAtEnd() && !loader.isLoading()) loader.loadMore();
  }, [paged, rawItems, visible]);
  const hasMore = paged && items && (items.length > visible || !loader.isAtEnd());

  if (menuOpen === 'history' && !Sefaria.is_history_enabled) {
    return (
      <div className="savedHistoryMessage">
        <span className="int-en">
          Reading history is currently disabled. You can re-enable this feature in your{' '}
          <a href="/settings/account">account settings</a>.
        </span>
        <span className="int-he">
          היסטורית קריאה כבויה כרגע. ניתן להפעילה מחדש במסך <a href="/settings/account">ההגדרות</a>.
        </span>
      </div>
    );
  } else if (!items) {
    return <LoadingMessage />;
  } else if (items.length === 0) {
    return (
      <div className="savedHistoryMessage sans-serif">
        {menuOpen === 'history' ? (
          <InterfaceText>user_history_panel.texts_and_sheets_that_you_read_will_be</InterfaceText>
        ) : (
          <InterfaceText>user_history_panel.saved_empty.star_hint</InterfaceText>
        )}
      </div>
    );
  }

  return (
    <div className="savedHistoryList">
      {(paged ? items.slice(0, visible) : items).map((item, iitem) => {
        const key = item.ref + '|' + item.time_stamp + '|' + iitem;

        const timeStamp =
          menuOpen === 'saved' ? null : (
            <div className="timeStamp sans-serif">{Sefaria.util.naturalTime(item.time_stamp, { short: true })}</div>
          );

        if (item.is_sheet) {
          return (
            <SheetBlock
              sheet={{
                sheet_id: item.sheet_id,
                sheet_title: item.title,
                publisher_name: item.ownerName,
                publisher_id: item.owner,
                publisher_image: item.ownerImageUrl,
                publisher_url: item.ownerProfileUrl,
                publisher_organization: item.ownerOrganization,
                publisher_followed: Sefaria.following.includes(item.owner),
              }}
              afterSave={timeStamp}
              smallfonts={true}
              key={key}
            />
          );
        } else if (item?.text) {
          // item.versions
          return (
            <TextPassage
              text={{
                ref: item.ref,
                heRef: item.he_ref,
                en: item.text.en,
                he: item.text.he,
                versions: item.versions,
              }}
              afterSave={timeStamp}
              toggleSignUpModal={toggleSignUpModal}
              key={key}
            />
          );
        } else {
          return null;
        }
      })}
      {hasMore && (
        <div className="clLoadMore">
          <Button onClick={() => setVisible((v) => v + ACTIVITY_PAGE_SIZE)} className="clContinue">
            <InterfaceText>currently_learning.show_more</InterfaceText>
          </Button>
        </div>
      )}
    </div>
  );
};

export default UserHistoryPanel;
