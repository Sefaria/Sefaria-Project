// The history page's Texts view: one row per text, newest first, 10 at a time.
import React, { useEffect, useState } from 'react';
import Sefaria from '../sefaria/sefaria';
import { CurrentlyLearningRow, Message, ShowMoreButton } from './parts';

const HISTORY_PAGE_SIZE = 10;

const CurrentlyLearningHistory = () => {
  const [items, setItems] = useState(null);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);

  const loadPage = (skip) => {
    setLoading(true);
    Sefaria.getRecentBooks(HISTORY_PAGE_SIZE, { skip }).then(
      ({ items: page, total }) => {
        const loaded = skip + page.length;
        setItems((current) => (current || []).concat(page));
        // `total` is counted only up to RECENT_BOOKS_MAX + 1
        setHasMore(page.length === HISTORY_PAGE_SIZE && (total > Sefaria.RECENT_BOOKS_MAX || loaded < total));
        setLoading(false);
      },
      () => {
        setItems((current) => current || []);
        setLoading(false);
      }
    );
  };

  useEffect(() => loadPage(0), []);

  if (items === null) return <Message id="currently_learning.loading" />;
  if (!items.length) return <Message id="currently_learning.empty_state" />;
  return (
    <div className="currentlyLearning clHistory sans-serif">
      <ul className="clList">
        {items.map((item) => (
          <CurrentlyLearningRow key={item.book} item={item} />
        ))}
      </ul>
      {hasMore && <ShowMoreButton onClick={() => loadPage(items.length)} disabled={loading} />}
    </div>
  );
};

export default CurrentlyLearningHistory;
