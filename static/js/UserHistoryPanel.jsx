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
import CurrentlyLearningHistory, { HistoryPageOff } from './currentlyLearning/HistoryPage';
import { ShowMoreButton } from './currentlyLearning/parts';

const ACTIVITY_PAGE_SIZE = 10;
const HISTORY_TABS = [
  // [tab, label, name in analytics]
  ['texts', 'currently_learning.history_tabs.texts', 'texts'],
  ['activity', 'currently_learning.history_tabs.activity', 'all_activity'],
];

const ACTIVITY_TAGS = {
  'data-anl-event': 'section_viewed:scrollIntoView',
  'data-anl-page_type': 'history',
  'data-anl-section_name': 'history_activity',
  'data-anl-section_position': 1,
};

// In analytics, a click on a tab belongs to the list it leaves
const HistoryTabs = ({ current, onSelect }) => (
  <div
    className="clHistoryTabs sans-serif"
    role="tablist"
    aria-label={Sefaria._('common.history')}
    data-anl-page_type="history"
    data-anl-section_name={`history_${current}`}
  >
    {HISTORY_TABS.map(([tab, label, analyticsName]) => (
      <button
        key={tab}
        type="button"
        role="tab"
        className={classNames('clHistoryTab', { current: current === tab })}
        aria-selected={current === tab}
        onClick={() => onSelect(tab)}
        data-anl-event={current === tab ? undefined : 'section_clicked:click'}
        data-anl-item_type="control"
        data-anl-item_id={`${tab}_view`}
        data-anl-element_type="tab"
        data-anl-element_value={analyticsName}
      >
        <InterfaceText>{label}</InterfaceText>
      </button>
    ))}
  </div>
);
HistoryTabs.propTypes = {
  current: PropTypes.string.isRequired,
  onSelect: PropTypes.func.isRequired,
};

const UserHistoryPanel = ({ menuOpen, toggleLanguage, openDisplaySettings, openNav, compare, toggleSignUpModal }) => {
  const [notes, setNotes] = useState(null);
  const [historyTab, setHistoryTab] = useState('texts'); // the library's history page
  // No texts read yet: whether All activity has anything (false while checking)
  const [activityWithoutTexts, setActivityWithoutTexts] = useState(null);
  const contentRef = useRef();
  const isLibrary = Sefaria.activeModule === Sefaria.LIBRARY_MODULE;
  const isLibraryHistory = menuOpen === 'history' && isLibrary;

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

  // With no texts read yet, the Texts / All activity tabs show only if All activity has something, such as sheets.
  // Its first page loads into the store All activity shows from.
  const checkActivity = (nothingRead) => {
    if (!nothingRead) return;
    setActivityWithoutTexts(false);
    const check = () => setActivityWithoutTexts(Sefaria.userHistory.items.length > 0);
    if (Sefaria.userHistory.loaded) check();
    else Sefaria.loadUserHistory(ACTIVITY_PAGE_SIZE, check);
  };
  const showsHistoryTabs = activityWithoutTexts !== false;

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
              {!isLibrary &&
                Sefaria.multiPanel &&
                Sefaria.interfaceLang !== 'hebrew' &&
                Sefaria._siteSettings.TORAH_SPECIFIC && <LanguageToggleButton toggleLanguage={toggleLanguage} />}
            </div>
            {menuOpen === 'notes' ? (
              <NotesList notes={notes} onDeleteNote={(noteId) => setNotes(notes.filter((n) => n._id !== noteId))} />
            ) : isLibraryHistory && !Sefaria.is_history_enabled ? (
              <HistoryPageOff />
            ) : isLibraryHistory ? (
              <>
                {showsHistoryTabs && <HistoryTabs current={historyTab} onSelect={setHistoryTab} />}
                {historyTab === 'texts' ? (
                  <CurrentlyLearningHistory onFirstPage={checkActivity} />
                ) : (
                  <UserHistoryList
                    store={store}
                    scrollableRef={contentRef}
                    menuOpen={menuOpen}
                    toggleSignUpModal={toggleSignUpModal}
                    pageSize={ACTIVITY_PAGE_SIZE}
                    analyticsAttributes={ACTIVITY_TAGS}
                  />
                )}
              </>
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

const UserHistoryList = ({
  store,
  scrollableRef,
  menuOpen,
  toggleSignUpModal,
  pageSize = null,
  analyticsAttributes = {},
}) => {
  // `pageSize`: show this many at a time, with a Show more button, instead of loading more on scroll.
  // Store raw items in state (never deduped)
  const [rawItems, setRawItems] = useState(store.loaded ? store.items.slice() : null);
  const [shownCount, setShownCount] = useState(pageSize);

  const params = new URLSearchParams({
    saved: +(menuOpen === 'saved'),
    sheets_only: +(Sefaria.activeModule === Sefaria.VOICES_MODULE),
    secondary: 0,
    annotate: 1,
  });

  const { loadMore, isAtEnd } = useScrollToLoad({
    loadOnScroll: !pageSize,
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
  // Joining back-to-back reads leaves fewer items than were loaded, so load until there are enough to show.
  const needsMore = !!pageSize && !!items && items.length < shownCount && !isAtEnd;
  useEffect(() => {
    if (needsMore) loadMore();
  }, [needsMore, rawItems?.length]);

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

  const hasMore = !!pageSize && (items.length > shownCount || !isAtEnd);
  return (
    <div className="savedHistoryList" {...analyticsAttributes}>
      {(pageSize ? items.slice(0, shownCount) : items).map((item, iitem) => {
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
      {hasMore && <ShowMoreButton onClick={() => setShownCount(shownCount + pageSize)} />}
    </div>
  );
};

export default UserHistoryPanel;
