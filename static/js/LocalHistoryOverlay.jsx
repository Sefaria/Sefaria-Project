// DEMO ONLY: a "Local history" button on Cauldrons and localhost that shows the reading history kept in this browser
// (sefaria/localHistory.js) and can fill it with samples. Never shown on sefaria.org.
import React, { useEffect, useState } from 'react';
import ReactDOM from 'react-dom';
import Sefaria from './sefaria/sefaria';
import {
  LOCAL_HISTORY_EVENT,
  LOCAL_HISTORY_KEY,
  LOCAL_HISTORY_MAX_ITEMS,
  clearLocalHistory,
  readLocalHistory,
  writeLocalHistory,
} from './sefaria/localHistory';

const ROWS_SHOWN = 100;

export const isDemoHost = (host = window.location.hostname) =>
  host.endsWith('.cauldron.sefaria.org') || host === 'localhost' || host === '127.0.0.1';

const dayOf = (item) =>
  new Date(item.time_stamp * 1000).toLocaleDateString('en-US', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
const timeOf = (item) =>
  new Date(item.time_stamp * 1000).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
const versionsOf = (item) =>
  Object.values(item.versions || {})
    .map((v) => (v && v.versionTitle) || v)
    .filter((v) => typeof v === 'string' && v)
    .join(' / ');

export const summarize = (items) => ({
  readings: items.length,
  days: new Set(items.map(dayOf)).size,
  books: new Set(items.map((x) => x.book)).size,
  sidebar: items.filter((x) => x.secondary).length,
});

const SAMPLE_BOOKS = [
  ['Genesis', 50, 'Rashi on Genesis'],
  ['Exodus', 40, 'Ramban on Exodus'],
  ['Psalms', 150, 'Radak on Psalms'],
  ['Mishnah Berakhot', 9, 'Bartenura on Mishnah Berakhot'],
  ['Pirkei Avot', 6, null],
];
export const sampleHistory = (days, daysApart, perDay) => {
  // Newest first: `perDay` readings on each of `days` days, `daysApart` days apart; every third is in the sidebar.
  const now = Sefaria.util.epoch_time();
  const items = [];
  for (let d = 0; d < days; d++) {
    const [book, chapters, commentary] = SAMPLE_BOOKS[d % SAMPLE_BOOKS.length];
    for (let i = 0; i < perDay; i++) {
      const place = `${((d * 7 + Math.floor(i / 3)) % chapters) + 1}:${Math.floor(i / 3) + 1}`;
      const secondary = i % 3 === 0 && !!commentary;
      items.push({
        ref: secondary ? `${commentary} ${place}:1` : `${book} ${place}`,
        versions: secondary ? { en: null, he: null } : {},
        book: secondary ? commentary : book,
        language: secondary ? 'hebrew' : 'bilingual',
        ...(secondary && { secondary: true }),
        time_stamp: now - d * daysApart * 86400 - i * 150,
      });
    }
  }
  return items;
};
const SAMPLES = [
  ['5 days', () => sampleHistory(5, 2, 6)],
  ['30 days', () => sampleHistory(30, 2, 9)],
  ['Full (3,000)', () => sampleHistory(LOCAL_HISTORY_MAX_ITEMS / 12, 1, 12)],
];

const CSS = `
.localHistory{position:fixed;bottom:16px;left:16px;z-index:10000;display:flex;flex-direction:column;align-items:flex-start;gap:8px;font:14px/1.4 Roboto,Helvetica,Arial,sans-serif;color:#222;text-align:left}
.localHistory button{min-height:44px;padding:0 14px;border:1px solid #ccc;border-radius:6px;background:#fff;color:#222;font:inherit;cursor:pointer}
.localHistory button[aria-pressed=true]{background:#18345d;border-color:#18345d;color:#fff}
.localHistoryPanel{box-sizing:border-box;width:min(680px,calc(100vw - 32px));max-height:calc(100vh - 140px);overflow:auto;padding:16px;border:1px solid #ccc;border-radius:6px;background:#fff;box-shadow:0 2px 12px rgba(0,0,0,.2)}
.localHistoryPanel p{margin:0 0 12px}
.localHistoryPanel h2{margin:0 0 4px;font:500 18px/1.3 Roboto,Helvetica,Arial,sans-serif}
.localHistoryRow{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-bottom:12px}
.localHistoryPanel table{width:100%;border-collapse:collapse}
.localHistoryPanel td,.localHistoryPanel th{padding:6px 8px 6px 0;border-bottom:1px solid #eee;text-align:left;vertical-align:top;font-weight:400}
.localHistoryPanel th{color:#595959}
.localHistoryPanel th.day{padding-top:14px;color:#222;font-weight:500}
.localHistoryPanel td:first-child{white-space:nowrap}
.localHistoryPanel td small{display:block;color:#595959}
.localHistoryPanel pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}
`;

export const LocalHistoryOverlay = () => {
  const [open, setOpen] = useState(false);
  const [raw, setRaw] = useState(false);
  const [all, setAll] = useState(false);
  const [items, setItems] = useState(readLocalHistory);
  useEffect(() => {
    const refresh = () => setItems(readLocalHistory());
    window.addEventListener(LOCAL_HISTORY_EVENT, refresh); // this tab
    window.addEventListener('storage', refresh); // other tabs
    return () => {
      window.removeEventListener(LOCAL_HISTORY_EVENT, refresh);
      window.removeEventListener('storage', refresh);
    };
  }, []);

  const { readings, days, books, sidebar } = summarize(items);
  const shown = all ? items : items.slice(0, ROWS_SHOWN);
  const fill = (make) => {
    if (!items.length || window.confirm('Replace the history in this browser with a sample?')) {
      writeLocalHistory(make());
    }
  };
  const clear = () => window.confirm('Clear the history in this browser?') && clearLocalHistory();

  return (
    <div className="localHistory" dir="ltr" lang="en">
      <style>{CSS}</style>
      {open && (
        <div className="localHistoryPanel" role="dialog" aria-label="Local history">
          <h2>Local history</h2>
          <p>
            Readings: {readings.toLocaleString()} of {LOCAL_HISTORY_MAX_ITEMS.toLocaleString()} · Days: {days} · Books:{' '}
            {books} · In the sidebar: {sidebar.toLocaleString()} · Size:{' '}
            {Math.round((window.localStorage.getItem(LOCAL_HISTORY_KEY) || '').length / 1000)} KB
          </p>
          {Sefaria._uid && <p>You are logged in, so new readings go to your account, not here.</p>}
          <div className="localHistoryRow" role="group" aria-label="View">
            <button type="button" aria-pressed={!raw} onClick={() => setRaw(false)}>
              Readable
            </button>
            <button type="button" aria-pressed={raw} onClick={() => setRaw(true)}>
              Raw data
            </button>
            <button type="button" onClick={clear} disabled={!readings}>
              Clear
            </button>
          </div>
          <div className="localHistoryRow" role="group" aria-label="Fill with a sample">
            <span>Fill with a sample:</span>
            {SAMPLES.map(([label, make]) => (
              <button key={label} type="button" onClick={() => fill(make)}>
                {label}
              </button>
            ))}
          </div>
          {!readings && <p>Nothing yet. Open a text, logged out, and stay on it for 3 seconds.</p>}
          {raw && <pre>{shown.map((x) => JSON.stringify(x)).join('\n')}</pre>}
          {!raw && !!readings && (
            <table>
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Passage</th>
                  <th>Where</th>
                  <th>Language</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((x, i) => (
                  <React.Fragment key={i}>
                    {(i === 0 || dayOf(x) !== dayOf(shown[i - 1])) && (
                      <tr>
                        <th className="day" colSpan="4">
                          {dayOf(x)}
                        </th>
                      </tr>
                    )}
                    <tr>
                      <td>{timeOf(x)}</td>
                      <td>
                        {x.sheet_title ? `${x.sheet_title} (${x.ref})` : x.ref}
                        <small>{versionsOf(x)}</small>
                      </td>
                      <td>{x.secondary ? 'Sidebar' : 'Main'}</td>
                      <td>{x.language}</td>
                    </tr>
                  </React.Fragment>
                ))}
              </tbody>
            </table>
          )}
          {readings > shown.length && (
            <button type="button" onClick={() => setAll(true)}>
              Show all {readings.toLocaleString()}
            </button>
          )}
        </div>
      )}
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? 'Close local history' : `Local history (${readings.toLocaleString()})`}
      </button>
    </div>
  );
};

export const mountLocalHistoryOverlay = () => {
  if (!isDemoHost()) return;
  const el = document.createElement('div');
  document.body.appendChild(el);
  ReactDOM.render(<LocalHistoryOverlay />, el);
};
