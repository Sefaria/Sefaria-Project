/**
 * Entering an experiment, from the Experiments page or a try-link's sheet: the server's enrolment first (signed in: it runs
 * may_enter and may refuse), then the routing cookie, the analytics, the active slug in the query cache, and the move to where the
 * experiment starts.
 *
 * @feature SHL-095 Reader experiments: active experiment and try-link
 * @feature SHL-098 Reader experiments: the Experiments page, feedback and the exit prompt
 */
import type { QueryClient } from "@tanstack/react-query";
import { experimentAnalytics } from "~/lib/analytics";
import { enterExperiment, exitExperiment } from "~/lib/experiments/api";
import type { Experiment } from "~/lib/experiments/catalogue";
import { setExperimentCookie } from "~/lib/experiments/cookie";
import { isReaderPath } from "~/lib/reader/paths";
import { storeActiveSlug } from "./active-slug";

const SINCE_KEY = "reader_exp_since";

/** Seconds since this browser entered `slug`, or null when unknown. */
export function secondsIn(slug: string): number | null {
  try {
    const [s, t] = (localStorage.getItem(SINCE_KEY) ?? "").split(":");
    return s === slug && Number(t) ? Math.round((Date.now() - Number(t)) / 1000) : null;
  } catch {
    return null;
  }
}
export function markEntered(slug: string | null): void {
  try {
    if (slug) localStorage.setItem(SINCE_KEY, `${slug}:${Date.now()}`);
    else localStorage.removeItem(SINCE_KEY);
  } catch {
    /* storage blocked: no duration */
  }
}

// ── return visits ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
// The server adds a day to the enrolment (days_entered: "came back", tried in the last 14 days, Trending) only on POST /enter. A
// reader who stays inside through the cookie never starts again, so while an experiment is active and the reader is signed in the
// shell enters again, at most once per UTC day per browser and account. The same call enrols a reader who started signed out and
// signed in since (the confirmation sheet was already accepted). /enter is idempotent within a day.

const DAY_KEY = "reader_exp_day";
/** The UTC calendar day of `now`, as the server writes it in days_entered. */
export const utcDay = (now: number): string => new Date(now).toISOString().slice(0, 10);
const dayMark = (slug: string, uid: number, now: number) => `${slug}:${uid}:${utcDay(now)}`;

function readDayMark(): string | null {
  try {
    return localStorage.getItem(DAY_KEY);
  } catch {
    return null;
  }
}
/** Records that `uid` entered `slug` on the day of `now` in this browser. */
export function markEnteredToday(slug: string, uid: number, now: number = Date.now()): void {
  try {
    localStorage.setItem(DAY_KEY, dayMark(slug, uid, now));
  } catch {
    /* storage blocked: the next load asks again, which the server takes as the same day */
  }
}

let inFlight: string | null = null;
/**
 * Enters `slug` again for `uid` unless this browser already did today (UTC). Only a 200 is remembered: a refusal (paused meanwhile)
 * is the 30-second check's to act on, and an outage is retried on the next load.
 */
export async function enterOncePerDay(slug: string, uid: number, now: number = Date.now()): Promise<"entered" | "already" | "failed"> {
  const mark = dayMark(slug, uid, now);
  if (readDayMark() === mark || inFlight === mark) return "already";
  inFlight = mark;
  try {
    const r = await enterExperiment(slug);
    if (!r.ok) return "failed";
    markEnteredToday(slug, uid, now);
    return "entered";
  } finally {
    inFlight = null;
  }
}

export type StartResult = { ok: true } | { ok: false; why: "refused" | "cookies" };

export interface StartOptions {
  via: "page" | "link";
  signedIn: boolean;
  /** The signed-in reader's id: a successful enrolment counts as today's entry (enterOncePerDay). */
  uid?: number | null;
  qc: QueryClient;
  navigate: (href: string) => Promise<void> | void;
  /** The address now (pathname + search + hash, `exp` already dropped). */
  here: { pathname: string; href: string };
  /** The experiment this browser is in now, which this one replaces. */
  previous: string | null;
}

export async function startExperiment(e: Experiment, o: StartOptions): Promise<StartResult> {
  if (o.signedIn) {
    const r = await enterExperiment(e.slug);
    // a refusal is the server's word (paused meanwhile, needs an account); anything else (an outage) does not keep the reader out
    if (r.status === 403 || r.status === 404) return { ok: false, why: "refused" };
    if (r.ok && o.uid) markEnteredToday(e.slug, o.uid);
  }
  if (!setExperimentCookie(e.slug)) return { ok: false, why: "cookies" };
  if (o.previous && o.previous !== e.slug) {
    experimentAnalytics.exited(o.previous, secondsIn(o.previous), "switch");
    if (o.signedIn) void exitExperiment(o.previous);
  }
  markEntered(e.slug);
  experimentAnalytics.entered(e.slug, o.via, o.signedIn);
  storeActiveSlug(o.qc, e.slug);
  // from the Experiments page: the experiment's start page; from a link on a text: that text, where the reader already is
  const stay = !e.startPath || (o.via === "link" && isReaderPath(o.here.pathname));
  await o.navigate(stay ? o.here.href : e.startPath!);
  return { ok: true };
}
