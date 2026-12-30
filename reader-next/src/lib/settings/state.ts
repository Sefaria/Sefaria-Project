/**
 * What the settings pages show, from `GET /api/settings/state` (reader/views.py settings_state_api): the account tab's values, whether
 * this account has developer settings, and their state. The account's own data: asked for on every visit, never kept on disk.
 *
 * @feature ACC-003 Account settings
 */
import type { DeveloperState } from "./developer/api";

export interface AccountSettings {
  emailNotifications: string;
  interfaceLanguage: string;
  translationLanguagePreference: string | null;
  translationLanguages: { code: string; name: string }[];
  readingHistory: boolean;
  textualCustom: string;
  libraryAssistantEnabled: boolean;
  email: string;
  /** The providers the account signs in with ("google", "apple"); none for an email and password. */
  socialProviders: string[];
  sheetsExport: { gauthEmail: string | null };
  /** Off on a deployment that is not a Torah library: no language, custom or reading-history settings there. */
  torahSpecific: boolean;
  diaspora: boolean;
  readerChoiceAvailable: boolean;
  /** The kill switch is on for a reader who would otherwise have the choice. */
  newReaderPaused: boolean;
  newReaderEnabled: boolean;
}

export interface SettingsState {
  account: AccountSettings;
  /** False exactly where sefaria.org has no developer tab. */
  developerAvailable: boolean;
  developer: DeveloperState | null;
  fullName: string;
  email: string;
}

/** The settings, or null when nobody is signed in. `cookie`: the request's own, when asked from the server. */
export async function fetchSettingsState(origin: string, cookie?: string): Promise<SettingsState | null> {
  const res = await fetch(`${origin}/api/settings/state`, { credentials: "same-origin", cache: "no-store", headers: cookie ? { cookie } : undefined });
  if (res.status === 401 || res.status === 403) return null;
  if (!res.ok) throw new Error(`Settings: HTTP ${res.status}`);
  const state = (await res.json()) as SettingsState;
  if (!state || typeof state.account !== "object") throw new Error("Settings: unexpected answer");
  return state;
}
