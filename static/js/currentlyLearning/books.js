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

const stripTitle = (ref, title) =>
  title && ref?.startsWith(title) ? ref.slice(title.length).replace(/^[,\s]+/, '') : ref;

// The place without the book's name: "6:3"; a complex text's "Zohar, Bereshit 102:448" is "Bereshit 102:448".
const getPlaceInBook = (item) => {
  const title = getBookTitle(item);
  return { en: stripTitle(Sefaria.humanRef(item.ref), title.en), he: stripTitle(item.he_ref, title.he) };
};

const getFullPlace = (item) => ({ en: Sefaria.humanRef(item.ref), he: item.he_ref });

// "Today", "Nov 29", or "Dec 30, 2025" when it isn't this year
const formatDay = (ts) => {
  const date = new Date(ts * 1000);
  const now = new Date();
  if (date.toDateString() === now.toDateString()) return Sefaria._('currently_learning.today');
  const year = date.getFullYear() !== now.getFullYear() && { year: 'numeric' };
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
  // {items, total}, or a falsy value while loading. Logged-out readers' texts are in a cookie only the browser reads,
  // so they load after mount, as do logged-in texts not loaded yet.
  const [books, setBooks] = useState(() => !fresh && Sefaria.getCachedRecentBooks(limit));
  const load = useCallback(() => {
    Sefaria.getRecentBooks(limit, { fresh }).then(setBooks, () => setBooks({ items: [], total: 0 }));
  }, [limit, fresh]);
  useEffect(load, [load]);
  useEffect(() => Sefaria.onRecentBooksChange(load), [load]);
  return books;
};

export {
  formatCount,
  formatDay,
  getBookCategory,
  getBookTitle,
  getCurrentPath,
  getFullPlace,
  getPlaceInBook,
  getPlaceUrl,
  getSignUpUrl,
  useRecentBooks,
};
