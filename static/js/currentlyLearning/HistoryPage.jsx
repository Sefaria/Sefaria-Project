// The history page's Texts view: one row per text, newest first, 10 at a time.
import React, { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from '../sefaria/sefaria';
import { CurrentlyLearningRow, LoadError, Message, ShowMoreButton } from './parts';

const HISTORY_PAGE_SIZE = 10;

const CurrentlyLearningHistory = ({ onEmpty }) => {
  const [items, setItems] = useState(null);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [failedAt, setFailedAt] = useState(null); // where the last failed load started, to try it again

  const loadPage = (skip) => {
    setLoading(true);
    setFailedAt(null);
    new Promise((resolve) => resolve(Sefaria.getRecentBooks(HISTORY_PAGE_SIZE, { skip }))).then(
      ({ items: page, total }) => {
        const loaded = skip + page.length;
        setItems((current) => (current || []).concat(page));
        // `total` is counted only up to RECENT_BOOKS_MAX + 1
        setHasMore(page.length === HISTORY_PAGE_SIZE && (total > Sefaria.RECENT_BOOKS_MAX || loaded < total));
        setLoading(false);
      },
      () => {
        // Shown as an error with Try again, never as an empty history (Penina, design QA)
        setFailedAt(skip);
        setLoading(false);
      }
    );
  };

  useEffect(() => loadPage(0), []);
  // Tells the page when there's nothing read yet, which then hides the Texts / All activity tabs (Penina, design QA)
  useEffect(() => onEmpty?.(items !== null && items.length === 0), [items]);

  const tryAgain = <LoadError onRetry={() => loadPage(failedAt)} />;
  if (items === null) {
    return failedAt === null ? (
      <div className="currentlyLearning clHistory sans-serif">
        <Message id="currently_learning.loading" />
      </div>
    ) : (
      <div className="currentlyLearning clHistory sans-serif">{tryAgain}</div>
    );
  }
  // In the page's sans-serif, not the reader's serif (Penina, design QA)
  if (!items.length) {
    return (
      <div className="currentlyLearning clHistory sans-serif">
        <Message id="currently_learning.empty_state" />
      </div>
    );
  }
  return (
    <div className="currentlyLearning clHistory sans-serif">
      <ul className="clList">
        {items.map((item) => (
          <CurrentlyLearningRow key={item.book} item={item} />
        ))}
      </ul>
      {failedAt !== null
        ? tryAgain
        : hasMore && <ShowMoreButton onClick={() => loadPage(items.length)} disabled={loading} />}
    </div>
  );
};

CurrentlyLearningHistory.propTypes = { onEmpty: PropTypes.func };

export default CurrentlyLearningHistory;
