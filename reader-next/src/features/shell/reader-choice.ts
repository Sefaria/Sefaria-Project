/**
 * The reader's choice between this client and the classic one, as the new reader sees it (the
 * client half; Django owns the other). The routing cookie `reader_version=next` (set by Django: sefaria/helper/reader_choice.py) is what sends a page
 * request here in the chart's `optin` mode; while it is present the opt-in exists for this reader, so the menus offer the way back.
 *
 *  - Back to the classic reader: POST READER_CHOICE_URL {reader: "legacy"} (Django stores the profile choice and clears the cookie;
 *    sefaria/helper/reader_choice.py), then clear the cookie here too (and reader_follow, reader_social) and reload without `follow`: the
 *    next request goes to the classic reader.
 *  - Kill switch: remote config `feature.reader.next.disabled` true clears the cookie (and the routing cookies of follow me and Social,
 *    which bring readers who never opted in; follow/params.ts, shell/social-optin.ts; and an experiment's, lib/experiments/cookie.ts) and reloads into the classic reader, without a `follow` parameter, at most once
 *    every RELOAD_INTERVAL_MS per browser session (a deployment that still serves this client must not reload forever, and a switch
 *    flipped again later still takes effect). Django must not set the cookie again meanwhile (Django's ReaderChoiceMiddleware).
 *
 * @feature ACC-003 Account settings page (the reader choice)
 */
import { postJson, type PostResult } from "~/lib/auth/http";
import { clearFollowCookie, hasFollowCookie, withoutFollowParam } from "~/features/reader-state/follow/params";
import { reportError } from "~/lib/monitoring/error-reporter";
import { clearSocialCookie, hasSocialCookie } from "./social-optin";
import { clearExperimentCookie, hasExperimentCookie } from "~/lib/experiments/cookie";
import { withoutTryLink } from "~/lib/experiments/param";

/** Django's reader-choice endpoint (one constant, so it changes in one place). */
export const READER_CHOICE_URL = "/api/reader-choice";
export const READER_COOKIE = "reader_version";
export const KILL_SWITCH_KEY = "feature.reader.next.disabled";
const KILLED_KEY = "reader_next_kill_switch_reloaded";
/** The kill switch reloads at most this often (per browser session). */
export const RELOAD_INTERVAL_MS = 10 * 60_000;
/** Back to classic waits this long for Django, then goes anyway. */
export const BACK_TIMEOUT_MS = 3_000;

export function readerCookie(cookie: string): string | null {
  for (const part of cookie.split(/;\s*/)) {
    const i = part.indexOf("=");
    if (i > 0 && part.slice(0, i) === READER_COOKIE) return decodeURIComponent(part.slice(i + 1));
  }
  return null;
}

/** The reader came here by opting in (the cookie Django set). */
export const optedIn = (cookie: string) => readerCookie(cookie) === "next";

/** Is the remote kill switch on? A bool entry (or 1 / "1" / "true"). */
export function killSwitchOn(remote: Record<string, unknown> | undefined): boolean {
  const v = remote?.[KILL_SWITCH_KEY];
  return v === true || v === 1 || v === "1" || v === "true";
}

/** The cookie domains to clear: the host itself and each parent domain (Django sets it on the site's cookie domain, ".sefaria.org"). */
export function cookieDomains(hostname: string): string[] {
  if (!hostname.includes(".") || /^\d+\.\d+\.\d+\.\d+$/.test(hostname)) return [];
  const parts = hostname.split(".");
  const out: string[] = [];
  for (let i = 0; i < parts.length - 1; i++) out.push(parts.slice(i).join("."));
  return out;
}

/** Clear the routing cookie on this host and its parent domains. */
export function clearReaderCookie(doc: Document = document, hostname: string = location.hostname): void {
  const expire = `${READER_COOKIE}=; path=/; max-age=0; samesite=lax`;
  doc.cookie = expire;
  for (const d of cookieDomains(hostname)) doc.cookie = `${expire}; domain=${d}`;
}

export interface LeaveDeps {
  doc?: Document;
  hostname?: string;
  reload?: () => void;
  storage?: Pick<Storage, "getItem" | "setItem"> | null;
  now?: () => number;
}

/**
 * The kill switch's client half: when the switch is on and this reader came by the cookie, clear it and reload (at most once per
 * RELOAD_INTERVAL_MS in a session; the time of the last reload is kept in sessionStorage).
 * Returns whether it reloaded.
 */
export function applyKillSwitch(remote: Record<string, unknown> | undefined, deps: LeaveDeps = {}): boolean {
  const doc = deps.doc ?? document;
  if (!killSwitchOn(remote) || !(readerCookie(doc.cookie) || hasFollowCookie(doc.cookie) || hasSocialCookie(doc.cookie) || hasExperimentCookie(doc.cookie))) return false;
  const storage = deps.storage === undefined ? safeSession() : deps.storage;
  const now = (deps.now ?? Date.now)();
  try {
    const last = Number(storage?.getItem(KILLED_KEY));
    if (last && now - last < RELOAD_INTERVAL_MS) return false;
    storage?.setItem(KILLED_KEY, String(now));
  } catch {
    /* storage blocked: still leave once */
  }
  clearReaderCookie(doc, deps.hostname ?? location.hostname);
  clearFollowCookie(doc);
  clearSocialCookie(doc);
  clearExperimentCookie(doc);
  (deps.reload ?? reloadWithoutFollow)();
  return true;
}

/**
 * Reload; an address still carrying `follow` or an experiment's `exp` (both routed to this client by nginx) is replaced by the same
 * address without them.
 *
 * @feature SHL-095 Reader experiments: active experiment and try-link (the kill switch and back to classic leave experiments too)
 */
export function reloadWithoutFollow(loc: Pick<Location, "pathname" | "search" | "hash" | "reload" | "replace"> = location): void {
  const search = withoutTryLink(`/${withoutFollowParam(loc.search)}`).slice(1);
  if (search === loc.search) loc.reload();
  else loc.replace(`${loc.pathname}${search}${loc.hash}`);
}

function safeSession(): Storage | null {
  try {
    return sessionStorage;
  } catch {
    return null;
  }
}

/**
 * A signed-in reader on a Social page is opted in to this client for good (sefaria/helper/reader_choice.py): POST READER_CHOICE_URL
 * {reader: "next", via: "social"}, and Django stores it on their profile and sets the routing cookie. Skipped when this browser is
 * already opted in (the cookie), and tried at most once per tab session per account (a refusal, e.g. under the kill switch, is not
 * retried on every Social page). A signed-out visitor stays on this client by Social's own cookie (shell/social-optin.ts); the
 * middleware opts them in when they sign in. Returns whether it posted.
 */
export async function optInThroughSocial(
  viewerId: number | string | null | undefined,
  deps: { doc?: Document; post?: typeof postJson; storage?: Pick<Storage, "getItem" | "setItem"> | null } = {},
): Promise<boolean> {
  const doc = deps.doc ?? document;
  if (viewerId == null || optedIn(doc.cookie)) return false;
  const storage = deps.storage === undefined ? safeSession() : deps.storage;
  const key = `${SOCIAL_OPTIN_TRIED_KEY}:${viewerId}`;
  try {
    if (storage?.getItem(key)) return false;
    storage?.setItem(key, "1");
  } catch {
    /* storage blocked: post anyway */
  }
  const res = await (deps.post ?? postJson)(READER_CHOICE_URL, { reader: "next", via: "social" });
  if (!res.ok && res.status !== 403) reportError("error", new Error(`reader-choice: Social opt-in failed (HTTP ${res.status})`));
  return true;
}
const SOCIAL_OPTIN_TRIED_KEY = "reader_social_optin_tried";

/**
 * Back to the classic reader: tell Django (profile + cookie), waiting at most BACK_TIMEOUT_MS, then clear the cookie here as well and
 * reload, whatever Django answered. A failure or a timeout is reported (src/lib/monitoring/error-reporter.ts).
 */
export async function backToClassic(deps: LeaveDeps & { post?: typeof postJson; timeoutMs?: number } = {}): Promise<{ ok: boolean; status: number; timedOut: boolean }> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<"timeout">((r) => (timer = setTimeout(() => r("timeout"), deps.timeoutMs ?? BACK_TIMEOUT_MS)));
  const res: PostResult | "timeout" = await Promise.race([(deps.post ?? postJson)(READER_CHOICE_URL, { reader: "legacy" }), timeout]);
  clearTimeout(timer);
  const timedOut = res === "timeout";
  const ok = !timedOut && res.ok;
  const status = timedOut ? 0 : res.status;
  if (!ok) reportError("error", new Error(`reader-choice: back to classic ${timedOut ? "timed out" : `failed (HTTP ${status})`}`));
  // the cookie is ours to clear whatever Django said: this browser goes back now. Follow me's routing cookie too (and the address's
  // `follow`), or nginx would send the reload straight back here while this browser is in a follow session
  const doc = deps.doc ?? document;
  clearReaderCookie(doc, deps.hostname ?? location.hostname);
  clearFollowCookie(doc);
  clearSocialCookie(doc);
  clearExperimentCookie(doc);
  (deps.reload ?? (() => reloadWithoutFollow()))();
  return { ok, status, timedOut };
}
