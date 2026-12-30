/**
 * Coming in through Social opts a browser in to this client. In the chart's optin mode nginx sends /social and /social/… here
 * whatever the cookies say (legacy Django has no Social pages), and any page request carrying `reader_social=1`
 * (helm-chart/sefaria/conf/nginx.template.conf.tpl, `$reader_page`). A Social page sets that cookie, so whoever arrived by a Social
 * link (a room invite, a shiur) keeps the new reader on every later page and reload, signed in or not, staff or not.
 *
 * Its own cookie, not `reader_version`: Django's ReaderChoiceMiddleware clears `reader_version=next` for anyone outside the opt-in
 * audience, and leaves this one alone. Host-only (no Domain), a year. The kill switch and "back to the classic reader" clear it
 * (./reader-choice.ts); like the other routing cookies it is routing, not access.
 *
 * The same cookie turns the `social` lab on for this browser (src/lib/labs.ts): whoever opened a Social link gets the Social pages and
 * the social surface beside the reader from then on, wherever the deployment's default has the lab off. Remote config's
 * `feature.reader.labs.social` false still turns it off for everyone.
 *
 * @feature SHL-076 Social lab and /social routes
 */
import type { QueryClient } from "@tanstack/react-query";
import { LAB_OPTINS_KEY, type LabName } from "~/lib/labs";

export const SOCIAL_COOKIE = "reader_social";
export const SOCIAL_COOKIE_MAX_AGE_S = 365 * 24 * 60 * 60;

function maybeDocument(): Document | null {
  return typeof document === "undefined" ? null : document;
}

export function hasSocialCookie(cookie: string): boolean {
  return cookie.split(/;\s*/).includes(`${SOCIAL_COOKIE}=1`);
}

/** The labs a cookie string opts this browser in to: `social` while reader_social=1 is set. */
export function labOptIns(cookie: string): LabName[] {
  return hasSocialCookie(cookie) ? ["social"] : [];
}

/** Put this browser's lab opt-ins in the query cache, where useLab reads them; left alone when unchanged (no needless re-render). */
export function storeLabOptIns(qc: QueryClient, labs: readonly LabName[]): void {
  const prev = qc.getQueryData<readonly LabName[]>(LAB_OPTINS_KEY);
  if (prev && prev.length === labs.length && prev.every((l, i) => l === labs[i])) return;
  qc.setQueryData(LAB_OPTINS_KEY, [...labs]);
}

/** Opening a Social page opts this browser in to the `social` lab, at once (the cookie carries it to later pages and visits). */
export function optInToSocialLab(qc: QueryClient): void {
  const prev = qc.getQueryData<readonly LabName[]>(LAB_OPTINS_KEY) ?? [];
  if (!prev.includes("social")) storeLabOptIns(qc, [...prev, "social"]);
}

function cookieTail(doc: Document): string {
  const secure = doc.location?.protocol === "https:" ? "; secure" : "";
  return `; path=/; samesite=lax${secure}`;
}

/** Set on a Social page; refreshes the year each visit. */
export function setSocialCookie(doc: Document | null = maybeDocument()): void {
  if (!doc) return;
  try {
    doc.cookie = `${SOCIAL_COOKIE}=1; max-age=${SOCIAL_COOKIE_MAX_AGE_S}${cookieTail(doc)}`;
  } catch {
    /* cookies blocked: Social's own pages still reach this client; other pages go to the classic reader */
  }
}

export function clearSocialCookie(doc: Document | null = maybeDocument()): void {
  if (!doc || !hasSocialCookie(doc.cookie)) return;
  try {
    doc.cookie = `${SOCIAL_COOKIE}=; max-age=0${cookieTail(doc)}`;
  } catch {
    /* blocked */
  }
}
