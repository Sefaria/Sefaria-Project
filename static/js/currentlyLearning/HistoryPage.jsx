// The history page's Texts view: one row per text, newest first, 10 at a time.
import React, { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from '../sefaria/sefaria';
import { getListAttributes } from './books';
import { CurrentlyLearningRow, HistoryOffNote, LoadError, Message, ShowMoreButton } from './parts';

const HISTORY_PAGE_SIZE = 10;

// `attributes`: what the list shows, for analytics
const HistoryPageBody = ({ attributes, children }) => (
  <div
    className="currentlyLearning clHistory sans-serif"
    data-anl-event="section_viewed:scrollIntoView"
    data-anl-page_type="history"
    data-anl-section_name="history_texts"
    data-anl-section_position="1"
    data-anl-attributes={attributes}
  >
    {children}
  </div>
);
HistoryPageBody.propTypes = { attributes: PropTypes.string.isRequired, children: PropTypes.node };

const HistoryPageOff = () => (
  <HistoryPageBody attributes={JSON.stringify({ state: 'history_off' })}>
    <HistoryOffNote />
  </HistoryPageBody>
);

// `onFirstPage(isEmpty)`: once the first page loads, whether the reader has read nothing yet
const CurrentlyLearningHistory = ({ onFirstPage }) => {
  const [items, setItems] = useState(() => Sefaria.getCachedRecentBooks(HISTORY_PAGE_SIZE)?.items ?? null);
  const [bookCount, setBookCount] = useState(() => Sefaria.getCachedRecentBooks(HISTORY_PAGE_SIZE)?.total);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [failedAt, setFailedAt] = useState(null); // where the last failed load started, to try it again

  const loadPage = (skip) => {
    setLoading(true);
    setFailedAt(null);
    Sefaria.getRecentBooks(HISTORY_PAGE_SIZE, { skip }).then(
      ({ items: page, total }) => {
        const loaded = skip + page.length;
        setItems((current) => (skip ? current.concat(page) : page));
        setBookCount(total);
        // `total` is counted only up to RECENT_BOOKS_MAX + 1
        setHasMore(page.length === HISTORY_PAGE_SIZE && (total > Sefaria.RECENT_BOOKS_MAX || loaded < total));
        setLoading(false);
        if (!skip) onFirstPage?.(!page.length);
      },
      () => {
        setFailedAt(skip);
        setLoading(false);
      }
    );
  };

  useEffect(() => loadPage(0), []);

  const tryAgain = failedAt !== null && <LoadError onRetry={() => loadPage(failedAt)} />;
  if (items === null) {
    // Nothing on hand yet: no "Loading…" to flash
    return (
      tryAgain && <HistoryPageBody attributes={JSON.stringify({ state: 'load_failed' })}>{tryAgain}</HistoryPageBody>
    );
  }
  if (!items.length) {
    return (
      <HistoryPageBody attributes={getListAttributes(0, 0)}>
        <Message id="currently_learning.empty_state" />
      </HistoryPageBody>
    );
  }
  return (
    <HistoryPageBody attributes={getListAttributes(items.length, bookCount)}>
      <ul className="clList">
        {items.map((item, i) => (
          <CurrentlyLearningRow key={item.book} item={item} position={i + 1} />
        ))}
      </ul>
      {tryAgain || (hasMore && <ShowMoreButton onClick={() => loadPage(items.length)} disabled={loading} />)}
    </HistoryPageBody>
  );
};
CurrentlyLearningHistory.propTypes = { onFirstPage: PropTypes.func };

export { HistoryPageOff };
export default CurrentlyLearningHistory;
