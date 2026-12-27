/**
 * What My Siddur remembers in the browser, and its three calls to Django.
 *
 *  - `siddur_choice` (session cookie): a logged-out reader's siddur for the visit. Django reads it (sefaria/helper/siddur.py
 *    `visit_choice`), and /api/siddur/save-choice saves only a siddur that matches it, so a link from elsewhere saves nothing.
 *  - `siddur_picker_seen` (session cookie): the sheet was closed or answered this visit; it does not open by itself again.
 *  - `siddur_saved` (set by Django for five minutes after save-choice saved): read once, then cleared.
 *  - `mySiddurMenuNote` (localStorage): "pending" after the first save, "done" once the note has shown.
 *
 * The cookie and storage names are sefaria.org's, so a reader who moves between the two clients keeps their answers.
 *
 * @feature SHL-099 Saving and switching siddur
 */
import { postForm } from "~/lib/auth/http";
import { parseCookieHeader } from "~/lib/reader/settings";
import type { SiddurData } from "./books";

/** The remote-config switch (off by default). */
export const SIDDUR_FLAG = "siddur_personalization";
export const siddurFlagOn = (remoteConfig: Record<string, unknown> | undefined): boolean => Boolean(remoteConfig?.[SIDDUR_FLAG]);

export const CHOICE_COOKIE = "siddur_choice";
export const PICKER_SEEN_COOKIE = "siddur_picker_seen";
export const SAVED_COOKIE = "siddur_saved";
export const MENU_NOTE_KEY = "mySiddurMenuNote";
/** The source login and registration record for a sign-up that started at the sheet. */
export const SIGNUP_SOURCE = "siddur_picker";

const setSessionCookie = (name: string, value: string): void => {
  if (typeof document !== "undefined") document.cookie = `${name}=${encodeURIComponent(value)}; path=/; samesite=lax`;
};
const readCookie = (name: string): string | undefined => (typeof document === "undefined" ? undefined : parseCookieHeader(document.cookie)[name]);

/** Keep a logged-out reader's siddur for the visit. */
export const keepChoiceForVisit = (siddurId: string): void => setSessionCookie(CHOICE_COOKIE, siddurId);

export const pickerSeen = (): boolean => readCookie(PICKER_SEEN_COOKIE) !== undefined;
export const markPickerSeen = (): void => setSessionCookie(PICKER_SEEN_COOKIE, "1");

/** True once, when Django has just saved the choice on the way back from login or registration. */
export function takeSavedAfterLogin(): boolean {
  if (readCookie(SAVED_COOKIE) === undefined) return false;
  document.cookie = `${SAVED_COOKIE}=; path=/; max-age=0`;
  return true;
}

// ── the menu note ("Your siddur is saved"), shown once per browser ────────────────────────────────────────────────────────────────
type NoteState = "pending" | "done" | null;
const noteListeners = new Set<() => void>();
const storage = (): Storage | null => {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null; // storage blocked: the note is simply never shown
  }
};
export const menuNoteState = (): NoteState => {
  const v = storage()?.getItem(MENU_NOTE_KEY);
  return v === "pending" || v === "done" ? v : null;
};
const setMenuNote = (state: "pending" | "done"): void => {
  try {
    storage()?.setItem(MENU_NOTE_KEY, state);
  } catch {
    /* storage full or blocked */
  }
  for (const l of noteListeners) l();
};
/** After a save that worked: the note shows next, unless it already has. */
export const markMenuNotePending = (): void => {
  if (menuNoteState() !== "done") setMenuNote("pending");
};
export const markMenuNoteDone = (): void => setMenuNote("done");
export const subscribeMenuNote = (cb: () => void): (() => void) => (noteListeners.add(cb), () => void noteListeners.delete(cb));

// ── Django ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
/** The reader's choice and the siddurim offered. `cookie`: the request's own, when asked from the server. */
export async function fetchSiddurData(origin: string, cookie?: string, signal?: AbortSignal): Promise<SiddurData> {
  const res = await fetch(`${origin}/api/siddur/choice`, { credentials: "same-origin", signal, headers: cookie ? { cookie } : undefined });
  if (!res.ok) throw new Error(`My Siddur: HTTP ${res.status}`);
  const data = (await res.json()) as Partial<SiddurData>;
  return { siddurId: typeof data.siddurId === "string" ? data.siddurId : null, siddurBooks: { nusachim: data.siddurBooks?.nusachim ?? [] } };
}

export type SaveOutcome = { ok: true } | { ok: false; error: string };
/**
 * Save the siddur to the signed-in reader's profile (`settings.siddur`), as the old client's editProfileAPI. The error is a stable
 * code for analytics: `http_<status>`, `network_error`, or `unknown` when the profile API answers 200 with an `error` (it does when
 * the session has ended).
 */
export async function saveSiddurToProfile(siddurId: string): Promise<SaveOutcome> {
  const r = await postForm("/api/profile", new URLSearchParams({ json: JSON.stringify({ settings: { siddur: siddurId } }) }));
  if (r.networkError) return { ok: false, error: "network_error" };
  if (!r.ok) return { ok: false, error: `http_${r.status}` };
  if (r.data && typeof r.data === "object" && "error" in r.data && r.data.error) return { ok: false, error: "unknown" };
  return { ok: true };
}

/** How a switch landed: the same place, the same prayer, a nearby one, the service's start, or only the book. */
export type SwitchHow = "same" | "prayer" | "fallback" | "service" | "book";
export interface SwitchLanding {
  ref: string;
  how: SwitchHow;
}
/** Where the reader lands in `book`, coming from `ref` (/api/siddur/switch). Null when the lookup fails or is refused. */
export async function findInSiddur(ref: string, book: string, signal?: AbortSignal): Promise<SwitchLanding | null> {
  try {
    const res = await fetch(`/api/siddur/switch?${new URLSearchParams({ ref, book }).toString()}`, { credentials: "same-origin", signal });
    if (!res.ok) return null;
    const data = (await res.json()) as { ref?: unknown; how?: unknown; error?: unknown };
    if (data.error || typeof data.ref !== "string" || typeof data.how !== "string") return null;
    return { ref: data.ref, how: data.how as SwitchHow };
  } catch {
    return null;
  }
}
