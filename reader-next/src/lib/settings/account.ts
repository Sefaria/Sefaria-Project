/**
 * The account tab's writes. Each answers in one of four ways: done, refused by the server (its message is shown), failed (nothing is
 * known to have been saved), or the session has ended (Django answers such a call with its login page, a 200 that is not JSON).
 *
 * @feature ACC-003 Account settings
 */
import { postForm, sameOrigin, type PostResult } from "~/lib/auth/http";
import { LANGUAGE_COOKIE } from "~/lib/versions/preferences";
import type { AccountSettings } from "./state";

export type SaveOutcome = { kind: "ok" } | { kind: "refused"; message: string } | { kind: "failed" } | { kind: "signed-out" };

export function outcomeOf(r: Pick<PostResult, "ok" | "status" | "data" | "networkError">): SaveOutcome {
  if (r.status === 401) return { kind: "signed-out" };
  if (r.networkError || !r.ok) return { kind: "failed" };
  // every one of these endpoints answers with an object that has something in it
  if (typeof r.data !== "object" || r.data === null || !Object.keys(r.data).length) return { kind: "signed-out" };
  if ("error" in r.data) return { kind: "refused", message: String(r.data.error) };
  return { kind: "ok" };
}

/** What the reader chose on the tab. `translationLanguage`: "" when none is chosen. */
export interface AccountChoices {
  emailNotifications: string;
  interfaceLanguage: string;
  translationLanguage: string;
  readingHistory: boolean;
  textualCustom: string;
  readerVersion: "next" | "classic";
}

/** The profile settings to post. The reader choice goes only when it changed. */
export function profileSettings(account: AccountSettings, chosen: AccountChoices, readerChanged: boolean): Record<string, unknown> {
  return {
    email_notifications: chosen.emailNotifications,
    ...(account.torahSpecific
      ? {
          interface_language: chosen.interfaceLanguage,
          textual_custom: chosen.textualCustom,
          reading_history: chosen.readingHistory,
          ...(account.translationLanguages.length ? { translation_language_preference: chosen.translationLanguage || null } : {}),
        }
      : {}),
    translation_language_preference_suggested: true,
    ...(readerChanged ? { reader_version: chosen.readerVersion } : {}),
  };
}

const profilePost = (settings: Record<string, unknown>) => postForm("/api/profile", new URLSearchParams({ json: JSON.stringify({ settings }) }));

/** The translation preference is kept in this browser too, where a signed-out reader's is read from. */
export async function saveProfileSettings(settings: Record<string, unknown>): Promise<SaveOutcome> {
  const language = settings.translation_language_preference;
  if (language) document.cookie = `${LANGUAGE_COOKIE}=${encodeURIComponent(String(language))}; path=/`;
  document.cookie = `${LANGUAGE_COOKIE}_suggested=1; path=/`;
  return outcomeOf(await profilePost(settings));
}

/** How long the assistant's switch waits for an answer before it counts as failed. */
export const SWITCH_TIMEOUT_MS = 20_000;

/** The assistant on or off. Resolves to null when done, else to a fixed code for what went wrong. */
export async function saveAssistantEnabled(on: boolean): Promise<string | null> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<"timeout">((r) => (timer = setTimeout(() => r("timeout"), SWITCH_TIMEOUT_MS)));
  const r = await Promise.race([profilePost({ library_assistant: on }), timeout]);
  clearTimeout(timer);
  if (r === "timeout" || r.networkError) return "network_error";
  const outcome = outcomeOf(r);
  if (outcome.kind === "ok") return null;
  if (outcome.kind === "signed-out") return "logged_out";
  return outcome.kind === "refused" ? "server_error" : `http_${r.status}`;
}

export const changeEmail = async (fields: { email: string; confirmEmail: string; confirmPassword: string }): Promise<SaveOutcome> =>
  outcomeOf(await postForm("/settings/account/user", new URLSearchParams({ json: JSON.stringify(fields) })));

export async function disconnectGoogleDrive(): Promise<SaveOutcome> {
  try {
    const res = await fetch(sameOrigin("/unlink-gauth?redirect=0"), { credentials: "same-origin" });
    const data = ((await res.json().catch(() => null)) ?? {}) as Record<string, unknown>;
    return outcomeOf({ ok: res.ok, status: res.status, data, networkError: false });
  } catch {
    return { kind: "failed" };
  }
}
