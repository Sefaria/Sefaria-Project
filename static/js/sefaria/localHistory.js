// Reading history for logged-out readers, kept in this browser only.
// Each item is exactly what a logged-in reader's browser posts to /api/profile/sync (`ref`, `book`, `versions`,
// `language`, `secondary`, `time_stamp`, `sheet_owner`, `sheet_title`), so it can be synced into an account as is.
// The server derives the rest of a Mongo `user_history` record (he_ref, categories, authors, context_refs) on save.
export const LOCAL_HISTORY_KEY = 'user_history';
export const LOCAL_HISTORY_MAX_ITEMS = 3000; // MAX_LEN_USER_HISTORY in reader/views.py: the most one sync accepts
export const LOCAL_HISTORY_EVENT = 'localHistoryChange'; // fired on window; `storage` events only reach other tabs

export const readLocalHistory = () => {
  // Newest first.
  try {
    const items = JSON.parse(window.localStorage.getItem(LOCAL_HISTORY_KEY));
    return Array.isArray(items) ? items : [];
  } catch (e) {
    return []; // storage blocked or not ours to parse
  }
};

export const writeLocalHistory = (items) => {
  // Keeps the newest items. When the browser is out of room, drops the older half and tries again.
  for (let kept = items.slice(0, LOCAL_HISTORY_MAX_ITEMS); kept.length; kept = kept.slice(0, kept.length >> 1)) {
    try {
      window.localStorage.setItem(LOCAL_HISTORY_KEY, JSON.stringify(kept));
      window.dispatchEvent(new Event(LOCAL_HISTORY_EVENT));
      return;
    } catch (e) {
      // no room, or storage is blocked: reading goes on either way
    }
  }
};

export const addToLocalHistory = (items) => {
  if (typeof window !== 'undefined') {
    // A sidebar that is still loading after 3 seconds reports a read with no ref.
    writeLocalHistory(items.filter((x) => x.ref).concat(readLocalHistory()));
  }
};

export const clearLocalHistory = () => {
  try {
    window.localStorage.removeItem(LOCAL_HISTORY_KEY);
    window.dispatchEvent(new Event(LOCAL_HISTORY_EVENT));
  } catch (e) {
    // storage is blocked, so there is nothing to clear
  }
};
