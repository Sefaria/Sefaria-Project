/**
 * What the Currently Learning prompts need to decide whether to show (the old sefaria.js getCurrentlyLearningPrompts,
 * isWelcomeBackAllowed, getLastSavedPlace, isNearPlace, carryAnonPrompts, mergeAnonHistory):
 *
 *  - which prompts the reader has seen or stopped: on the account when signed in (the profile's
 *    `settings.currently_learning_prompts`, read from `GET /api/profile/<slug>` and written with `POST /api/profile`), else in
 *    this browser's localStorage;
 *  - the reader's saved place in a book from before this page (signed in: `GET /api/profile/user_history?book=…&last_place=1`;
 *    signed out: the `user_history` cookie), looked up before this page's first save in the book replaces it;
 *  - whether that place is near where the reader landed;
 *  - after signing in: what was read and seen while signed out moves into the account.
 *
 * @feature USL-016 Currently learning: welcome back and first-read prompts
 */
import { queryOptions, type QueryClient } from "@tanstack/react-query";
import { postForm, sameOrigin } from "~/lib/auth/http";
import { POLICIES } from "~/lib/cache/policies";
import { clearAnonHistory, readAnonHistory, syncHistory, type HistoryItem } from "./history";
import { trackHistorySave } from "./history-pending";
import type { RecentBook } from "./recent-books";
import { profileSlug } from "./textual-custom";

export interface PromptsSeen {
  /** The first-read note has shown (it shows once ever). */
  firstReadShown?: boolean;
  /** The reader used or closed the welcome back card: it never shows again. */
  welcomeDone?: boolean;
  /** Signed in: how many times the card showed and was left alone. */
  welcomeShown?: number;
  /** Signed out: the day (YYYY-MM-DD) the card last showed for each book. */
  welcomeShownOn?: Record<string, string>;
}

export const PROMPTS_KEY = "currently_learning_prompts";
/** A signed-in reader who leaves the welcome back card alone this many times stops getting it. */
export const WELCOME_BACK_MAX_IGNORED = 3;

/** Today as YYYY-MM-DD in the reader's time zone (the old Sefaria.util.localDate). */
export const localDate = (now = new Date()): string => now.toLocaleDateString("en-CA");

export function readAnonPrompts(): PromptsSeen {
  try {
    return (JSON.parse(localStorage.getItem(PROMPTS_KEY) ?? "null") as PromptsSeen | null) ?? {};
  } catch {
    return {};
  }
}

function writeAnonPrompts(prompts: PromptsSeen): void {
  try {
    localStorage.setItem(PROMPTS_KEY, JSON.stringify(prompts));
  } catch {
    /* storage is full or blocked: the prompts just show again */
  }
}

/** The owner's settings in a profile API answer ({} for anyone else, who gets no settings). */
export interface OwnSettings {
  reading_history?: boolean;
  currently_learning_prompts?: PromptsSeen;
}

/** The signed-in reader's own profile settings: reading history on or off, and the prompts they have seen. */
export const ownSettingsQuery = (profileUrl: string | undefined) => {
  const slug = profileSlug(profileUrl);
  return queryOptions({
    queryKey: ["user", "own-settings", slug ?? ""] as const,
    queryFn: async ({ signal }): Promise<OwnSettings> => {
      if (!slug) return {};
      try {
        const r = await fetch(sameOrigin(`/api/profile/${encodeURIComponent(slug)}`), { credentials: "same-origin", signal });
        if (!r.ok) return {};
        return ((await r.json()) as { settings?: OwnSettings } | null)?.settings ?? {};
      } catch {
        return {};
      }
    },
    staleTime: 5 * 60_000,
    gcTime: POLICIES.user.gcTime,
  });
};

/** Reading history is on unless the reader turned it off (a signed-out reader's always is). */
export const historyEnabled = (settings: OwnSettings | undefined): boolean => settings?.reading_history !== false;

/**
 * Whether the welcome back card may still show for `book`: never once used; signed in, until it was left alone
 * {@link WELCOME_BACK_MAX_IGNORED} times; signed out, once a day per book.
 */
export function welcomeBackAllowed(prompts: PromptsSeen, book: string, signedIn: boolean, today = localDate()): boolean {
  if (prompts.welcomeDone) return false;
  return signedIn ? (prompts.welcomeShown ?? 0) < WELCOME_BACK_MAX_IGNORED : prompts.welcomeShownOn?.[book] !== today;
}

/** What showing the card for `book` adds to what the reader has seen. */
export const welcomeShownChange = (prompts: PromptsSeen, book: string, signedIn: boolean, today = localDate()): PromptsSeen =>
  signedIn ? { welcomeShown: (prompts.welcomeShown ?? 0) + 1 } : { welcomeShownOn: { ...prompts.welcomeShownOn, [book]: today } };

/** Saves `changes` to the account (the server merges them into the setting). Never throws: the prompt just shows again. */
export async function saveAccountPrompts(changes: PromptsSeen): Promise<void> {
  try {
    await postForm("/api/profile", new URLSearchParams({ json: JSON.stringify({ settings: { [PROMPTS_KEY]: changes } }) }));
  } catch {
    /* not saved */
  }
}

/**
 * Records `changes`: signed in on the account (and in the query cache, so this page sees them at once), signed out in this
 * browser.
 */
export function updatePrompts(qc: QueryClient, profileUrl: string | undefined, signedIn: boolean, changes: PromptsSeen): void {
  if (!signedIn) return writeAnonPrompts({ ...readAnonPrompts(), ...changes });
  qc.setQueryData<OwnSettings>(ownSettingsQuery(profileUrl).queryKey, (old) => ({ ...old, [PROMPTS_KEY]: { ...old?.[PROMPTS_KEY], ...changes } }));
  void saveAccountPrompts(changes);
}

/**
 * Signed in: what the reader saw or stopped while signed out in this browser moves to their account, so a welcome back card they
 * used (or signed up from) does not come back. Returns what was carried (nothing when there was nothing).
 */
export function carryAnonPrompts(): PromptsSeen | null {
  let anon: PromptsSeen | null = null;
  try {
    anon = JSON.parse(localStorage.getItem(PROMPTS_KEY) ?? "null") as PromptsSeen | null;
    localStorage.removeItem(PROMPTS_KEY);
  } catch {
    return null;
  }
  if (!anon) return null;
  const carried: PromptsSeen = { ...(anon.welcomeDone ? { welcomeDone: true } : {}), ...(anon.firstReadShown ? { firstReadShown: true } : {}) };
  return Object.keys(carried).length ? carried : null;
}

/**
 * Signed in: the places read before signing in (or signing up) move from the cookie into the account. Resolves to whether
 * anything was sent. `enabled`: the reader keeps a reading history (with it off the cookie is only forgotten).
 */
export async function mergeAnonHistory(enabled: boolean): Promise<boolean> {
  if (typeof document === "undefined" || !/(?:^|;\s*)user_history=/.test(document.cookie)) return false;
  const items = readAnonHistory();
  clearAnonHistory();
  if (!items.length || !enabled) return false;
  await trackHistorySave(syncHistory(items)).catch(() => undefined);
  return true;
}

// ── the place saved before this page ─────────────────────────────────────────────────────────────────────

const lookups = new Map<string, Promise<RecentBook | undefined>>();
const savedHere = new Set<string>();

async function loadLastSavedPlace(uid: number | null, book: string): Promise<RecentBook | undefined> {
  const asBook = (x: HistoryItem | undefined): RecentBook | undefined => (x ? { book, ref: x.ref, he_ref: x.he_ref, versions: x.versions, time_stamp: x.time_stamp ?? 0 } : undefined);
  if (uid === null) return asBook(readAnonHistory().find((x) => x.book === book));
  const params = new URLSearchParams({ book, last_place: "1", secondary: "0", limit: "1" });
  const r = await fetch(sameOrigin(`/api/profile/user_history?${params}`), { credentials: "same-origin", headers: { accept: "application/json" } });
  if (!r.ok) throw new Error(`Last place: HTTP ${r.status}`);
  const data = (await r.json()) as HistoryItem[] | { error?: string };
  return asBook(Array.isArray(data) ? data[0] : undefined);
}

/**
 * The reader's saved place in `book` from before this page (never one saved on this page), or undefined. Asked once a book; this
 * page's first save in the book waits for it ({@link beforeFirstSave}), so it is not the place the reader has just opened.
 */
export function lastSavedPlace(uid: number | null, book: string): Promise<RecentBook | undefined> {
  let p = lookups.get(book);
  if (!p) lookups.set(book, (p = loadLastSavedPlace(uid, book)));
  return p;
}

/**
 * Before a save of a place in `book`: a promise to wait for, or null when there is nothing to wait for. Only this page's first
 * save in a book replaces a place from an earlier visit, and only a book the card may still show for is looked up.
 */
export function beforeFirstSave(uid: number | null, book: string, allowed: boolean): Promise<unknown> | null {
  if (!book || savedHere.has(book)) return null;
  savedHere.add(book);
  return allowed ? lastSavedPlace(uid, book).catch(() => undefined) : null; // the read is saved all the same
}

/** Test helper: forget this page's lookups and saves. */
export function resetPlaceLookups(): void {
  lookups.clear();
  savedHere.clear();
}

// ── is the saved place near where the reader landed? ─────────────────────────────────────────────────────

/** What the reading column knows of the section the reader landed in. */
export interface LandedSection {
  sectionRef: string;
  next: string | null;
  prev: string | null;
  /** How many segments the section has. */
  length: number;
}

/** "Genesis 6:3" in section "Genesis 6" → 3; a ref that is the section itself → 1 (a section stands for its first segment). */
export function segmentIn(ref: string, sectionRef: string): number | null {
  if (ref === sectionRef) return 1;
  if (!ref.startsWith(sectionRef)) return null;
  const m = /^[ :](\d+)(?:-\d+)?$/.exec(ref.slice(sectionRef.length));
  return m ? Number(m[1]) : null;
}

/**
 * Whether `savedRef` is fewer than `count` segments from `landedRef`, in its section or the one next to it (the old isNearPlace).
 * `lengthOf` gives a section's number of segments when the place is in the section before the one landed in (null: not known, and
 * the place then counts as far).
 */
export async function isNearPlace(savedRef: string, landedRef: string, landed: LandedSection, count: number, lengthOf: (sectionRef: string) => Promise<number | null>): Promise<boolean> {
  const landedAt = segmentIn(landedRef, landed.sectionRef) ?? 1;
  const here = segmentIn(savedRef, landed.sectionRef);
  if (here !== null) return Math.abs(here - landedAt) < count;
  const after = landed.next ? segmentIn(savedRef, landed.next) : null;
  if (after !== null) return landed.length - landedAt + after < count;
  const before = landed.prev ? segmentIn(savedRef, landed.prev) : null;
  if (before === null) return false;
  const prevLength = await lengthOf(landed.prev!).catch(() => null);
  return prevLength !== null && prevLength - before + landedAt < count;
}
