/**
 * The one place the client talks to analytics. Components call these functions (or declare `data-anl-*` attributes, see
 * declarative.ts); nothing else touches gtag, Simple Analytics or GTM's `ga` shim. Event names and parameters are the old
 * site's, so GA4 reports and dashboards keep working across the switch.
 *
 * Three channels, all as sefaria.org sends them today (VERIFIED 2026-10-06 by recording dataLayer on www.sefaria.org/Genesis.1):
 *  - gtag:  `gtag("event", name, params)` — GA4 property configured in scripts.ts.
 *  - sa:    `sa_event(name, params)` — Simple Analytics (impressions are sent to both).
 *  - ua:    the old Universal Analytics `Track.event(category, action, label, value)`: LOGGED ONLY, never sent. Owner decision
 *           2026-11-10: on www.sefaria.org the old client's UA calls never fire (track.js binds `ga` before GTM's analytics.js has made
 *           its tracker, so they go to its mock; VERIFIED on the live site) and the UA property is shut down, so the
 *           new reader sends no UA hits either. The log keeps the old names, so tests still see which UA event a control stands for.
 *
 * Every event is also appended to an in-memory log (`analyticsLog`, `window.__SEFARIA_ANALYTICS__`) — tests assert on it and
 * never on network calls. Without IDs configured (development, tests) the vendors are absent and only the log is written.
 *
 * @feature ANL-016 Legacy Universal Analytics wrapper and TrackG4
 */
export type AnalyticsParams = Record<string, string | number | boolean | null | undefined>;
export interface LoggedEvent {
  channel: "gtag" | "sa" | "ua";
  name: string;
  params?: AnalyticsParams;
}

type Gtag = (...args: unknown[]) => void;
type SaEvent = (name: string, params?: AnalyticsParams) => void;

declare global {
  interface Window {
    gtag?: Gtag;
    sa_event?: SaEvent;
    dataLayer?: unknown[];
    __SEFARIA_ANALYTICS__?: LoggedEvent[];
  }
}

const inBrowser = typeof window !== "undefined";
export const analyticsLog: LoggedEvent[] = inBrowser ? (window.__SEFARIA_ANALYTICS__ ??= []) : [];

/** Undefined parameters are dropped, as gtag would (keeps the log comparable with what is sent). */
const clean = (params?: AnalyticsParams): AnalyticsParams | undefined => {
  if (!params) return undefined;
  const out: AnalyticsParams = {};
  for (const [k, v] of Object.entries(params)) if (v !== undefined) out[k] = v;
  return out;
};

const record = (e: LoggedEvent) => {
  if (!inBrowser) return;
  analyticsLog.push(e);
  if (analyticsLog.length > 500) analyticsLog.splice(0, analyticsLog.length - 500);
};

/** A GA4 event: `gtag("event", name, params)`. */
/**
 * Dimensions every event and page view carries while they are set: the active reader experiment's slug (`experiment`), so an
 * experiment's effect on ordinary reading can be measured (src/features/experiments/ExperimentShell.tsx sets it).
 *  - gtag events: added to the parameters here; GA4 page views: `gtag("set", …)`, which GA4 attaches to every later hit.
 *  - Simple Analytics events: added to the parameters here; its page views: `window.sa_metadata`, which the script sends with
 *    every page view and event (session.ts setSaMetadata keeps the dimensions when it rewrites the object).
 * A full load's first page view can go before the shell has set it (the shell is a lazy chunk); later page views carry it.
 *
 * @feature SHL-098 Reader experiments: the Experiments page, feedback and the exit prompt
 */
const dimensions: Record<string, string> = {};
export function setAnalyticsDimension(name: string, value: string | null): void {
  if (value) dimensions[name] = value;
  else delete dimensions[name];
  if (!inBrowser) return;
  try {
    window.gtag?.("set", { [name]: value || null });
    const meta = window.sa_metadata;
    if (meta) {
      if (value) meta[name] = value;
      else delete meta[name];
    }
  } catch {
    /* analytics never breaks the page */
  }
}
/** The dimensions set now (a copy). */
export const analyticsDimensions = (): Record<string, string> => ({ ...dimensions });
const withDimensions = (params?: AnalyticsParams) => (Object.keys(dimensions).length ? clean({ ...dimensions, ...params }) : clean(params));

export function gtagEvent(name: string, params?: AnalyticsParams): void {
  if (!inBrowser) return;
  const p = withDimensions(params);
  record({ channel: "gtag", name, params: p });
  try {
    if (p) window.gtag?.("event", name, p);
    else window.gtag?.("event", name);
  } catch {
    /* analytics never breaks the page */
  }
}

/** A Simple Analytics event. */
export function saEvent(name: string, params?: AnalyticsParams): void {
  if (!inBrowser) return;
  const p = withDimensions(params);
  record({ channel: "sa", name, params: p });
  try {
    if (p) window.sa_event?.(name, p);
    else window.sa_event?.(name);
  } catch {
    /* ignore */
  }
}

/** Both: the old site sends its impression events (header_viewed, reader_app_mounted, banner_probe_viewed…) to each. */
export function bothEvent(name: string, params?: AnalyticsParams): void {
  saEvent(name, params);
  gtagEvent(name, params);
}

/** The old `Sefaria.track.event(category, action, label, value)` (static/js/sefaria/track.js): recorded in the log only, never sent to
 *  `ga` (owner decision 2026-11-10, see the header). */
export function uaEvent(category: string, action: string, label?: string, value?: number): void {
  if (!inBrowser) return;
  record({ channel: "ua", name: `${category}|${action}`, params: clean({ label, value }) });
}

/** Once per browser session (sessionStorage key, the old site's names such as "sa.header_viewed"). */
export function oncePerSession(key: string, fn: () => void): void {
  if (!inBrowser) return;
  try {
    if (sessionStorage.getItem(key) !== null) return;
    sessionStorage.setItem(key, "true");
  } catch {
    /* storage blocked: still send once for this page */
  }
  fn();
}
