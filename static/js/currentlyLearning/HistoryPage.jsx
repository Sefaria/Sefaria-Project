// The history page's Texts view: one row per text, newest first, 10 at a time.
import React, { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from '../sefaria/sefaria';
import { trackSectionClick, useSectionTracking } from '../uiAnalytics';
import { getListAttributes } from './books';
import { CurrentlyLearningRow, HistoryOffNote, LoadError, Message, ShowMoreButton } from './parts';

const HISTORY_PAGE_SIZE = 10;

const HistoryPageBody = ({ sectionRef, children }) => (
  <div className="currentlyLearning clHistory sans-serif" ref={sectionRef}>
    {children}
  </div>
);
HistoryPageBody.propTypes = { sectionRef: PropTypes.func.isRequired, children: PropTypes.node };

// The history page's lists, each a section for analytics: 'history_texts' (this one) or 'history_activity'
const useHistorySectionTracking = (sectionName, options) =>
  useSectionTracking({
    pageType: 'history',
    sectionName,
    sectionPosition: 1,
    ...options,
  });
// `element`: its elementType and elementValue
const trackHistoryControl = (sectionName, control, element) =>
  trackSectionClick('history', sectionName, { ...element, itemType: 'control', itemId: control });

const HistoryPageOff = () => {
  const sectionRef = useHistorySectionTracking('history_texts', { attributes: { state: 'history_off' } });
  return (
    <HistoryPageBody sectionRef={sectionRef}>
      <HistoryOffNote />
    </HistoryPageBody>
  );
};

// `onFirstPage(isEmpty)`: once the first page loads, whether the reader has read nothing yet
const CurrentlyLearningHistory = ({ onFirstPage }) => {
  const [items, setItems] = useState(() => Sefaria.getCachedRecentBooks(HISTORY_PAGE_SIZE)?.items ?? null);
  const [bookCount, setBookCount] = useState(() => Sefaria.getCachedRecentBooks(HISTORY_PAGE_SIZE)?.total);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [failedAt, setFailedAt] = useState(null); // where the last failed load started, to try it again
  const [settled, setSettled] = useState(items !== null); // for analytics: the first load worked or failed

  const loadPage = (skip) => {
    setLoading(true);
    setFailedAt(null);
    Sefaria.getRecentBooks(HISTORY_PAGE_SIZE, { skip }).then(
      ({ items: page, total }) => {
        const loaded = skip + page.length;
        setItems((current) => (skip ? current.concat(page) : page));
        setBookCount(total);
        setSettled(true);
        // `total` is counted only up to RECENT_BOOKS_MAX + 1
        setHasMore(page.length === HISTORY_PAGE_SIZE && (total > Sefaria.RECENT_BOOKS_MAX || loaded < total));
        setLoading(false);
        if (!skip) onFirstPage?.(!page.length);
      },
      () => {
        setFailedAt(skip);
        setSettled(true);
        setLoading(false);
      }
    );
  };

  useEffect(() => loadPage(0), []);

  const sectionRef = useHistorySectionTracking('history_texts', {
    attributes: items === null ? { state: 'load_failed' } : getListAttributes(items.length, bookCount),
    ready: settled,
  });
  const showMore = () => {
    trackHistoryControl('history_texts', 'show_more', { elementType: 'button' });
    loadPage(items.length);
  };

  const tryAgain = failedAt !== null && <LoadError onRetry={() => loadPage(failedAt)} />;
  if (items === null) return <HistoryPageBody sectionRef={sectionRef}>{tryAgain}</HistoryPageBody>; // nothing on hand yet: no "Loading…" to flash
  if (!items.length) {
    return (
      <HistoryPageBody sectionRef={sectionRef}>
        <Message id="currently_learning.empty_state" />
      </HistoryPageBody>
    );
  }
  return (
    <HistoryPageBody sectionRef={sectionRef}>
      <ul className="clList">
        {items.map((item, i) => (
          <CurrentlyLearningRow key={item.book} item={item} position={i + 1} />
        ))}
      </ul>
      {tryAgain || (hasMore && <ShowMoreButton onClick={showMore} disabled={loading} />)}
    </HistoryPageBody>
  );
};
CurrentlyLearningHistory.propTypes = { onFirstPage: PropTypes.func };

export { HistoryPageOff, trackHistoryControl, useHistorySectionTracking };
export default CurrentlyLearningHistory;
