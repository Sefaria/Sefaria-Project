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

export type StartResult = { ok: true } | { ok: false; why: "refused" | "cookies" };

export interface StartOptions {
  via: "page" | "link";
  signedIn: boolean;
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
