// The reader's recent books, and how a book and its place are named, dated and linked.
import { useCallback, useEffect, useState } from 'react';
import Sefaria from '../sefaria/sefaria';

const getBookTitle = (item) => {
  // Logged-in recent books come with their title; logged-out ones don't.
  if (item.title) return item.title;
  const index = Sefaria.index(item.book);
  return index ? { en: index.title, he: index.heTitle } : { en: item.book, he: item.book };
};

const getBookCategory = (item) => item.category || Sefaria.index(item.book)?.categories?.[0] || '';

// Analytics tags (data-anl-*) for a link or button to a book. `position`: its place in the list, from 1.
const getBookTags = (item, position) => ({
  'data-anl-item_type': 'book',
  'data-anl-item_id': item.book,
  // As select_content sends it when the book opens, so the two can be joined
  'data-anl-content_type': Sefaria.index(item.book)?.primary_category || getBookCategory(item),
  'data-anl-attributes': position && JSON.stringify({ position }),
});

// What a list of books shows, for its `attributes` tag. `total` is counted only up to RECENT_BOOKS_MAX + 1.
const getListAttributes = (shown, total) =>
  JSON.stringify(total ? { state: 'has_books', books_shown: shown, books_total: total } : { state: 'empty' });

const stripTitle = (ref, title) =>
  title && ref?.startsWith(title) ? ref.slice(title.length).replace(/^[,\s]+/, '') : ref;

// The place without the book's name: "6:3"; a complex text's "Zohar, Bereshit 102:448" is "Bereshit 102:448".
const getPlaceInBook = (item) => {
  const title = getBookTitle(item);
  return { en: stripTitle(Sefaria.humanRef(item.ref), title.en), he: stripTitle(item.he_ref, title.he) };
};

const getFullPlace = (item) => ({ en: Sefaria.humanRef(item.ref), he: item.he_ref });

// "Today", "Nov 29", or "Dec 30, 2025" once that month has come round again, so in January last month is "Dec 30"
const formatDay = (ts) => {
  const date = new Date(ts * 1000);
  const now = new Date();
  if (date.toDateString() === now.toDateString()) return Sefaria._('currently_learning.today');
  const nextMonthLastYear = new Date(now.getFullYear() - 1, now.getMonth() + 1); // its 1st; month 12 rolls over
  const year = date < nextMonthLastYear && { year: 'numeric' };
  return Sefaria.util.localeDate(date, { month: 'short', day: 'numeric', ...year });
};

// "12", or "20+" past what the count goes up to
const formatCount = (total) => (total > Sefaria.RECENT_BOOKS_MAX ? `${Sefaria.RECENT_BOOKS_MAX}+` : `${total}`);

const getPlaceUrl = (item) => {
  const query = new URLSearchParams(Sefaria.util.getUrlVersionsParams(item.versions)).toString();
  return `/${Sefaria.normRef(item.ref)}${query ? `?${query}` : ''}`;
};

const getCurrentPath = () => (typeof window !== 'undefined' ? Sefaria.util.currentPath() : Sefaria.util._initialPath);
const getSignUpUrl = () => `/register?${new URLSearchParams({ next: getCurrentPath() })}`;

const useRecentBooks = (limit, { fresh = false } = {}) => {
  // {books, failed, retry}: `books` is {items, total}, or null while loading. Logged-out readers' texts are in a cookie
  // only the browser reads, so on a server-rendered page they load after mount, as do logged-in texts not loaded yet.
  // `fresh`: a list the reader opened, so not server-rendered: it shows what's on hand at once, the cookie's texts
  // included, and loads again. A failed load keeps a list already shown.
  const [books, setBooks] = useState(() => Sefaria.getCachedRecentBooks(limit, 0, { withCookie: fresh }) || null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => {
    setFailed(false);
    Sefaria.getRecentBooks(limit, { fresh }).then(setBooks, () => setFailed(true));
  }, [limit, fresh]);
  useEffect(load, [load]);
  useEffect(() => Sefaria.onRecentBooksChange(load), [load]);
  return { books, failed, retry: load };
};

export {
  formatCount,
  formatDay,
  getBookCategory,
  getBookTags,
  getBookTitle,
  getCurrentPath,
  getFullPlace,
  getListAttributes,
  getPlaceInBook,
  getPlaceUrl,
  getSignUpUrl,
  useRecentBooks,
};
