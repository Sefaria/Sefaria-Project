/** Settings of a made-up reader, for the tests and stories of the settings pages. */
import type { PersonalizationState } from "~/lib/assistant/personalization";
import { emptyState } from "~/lib/settings/developer/api";
import type { AccountSettings, SettingsState } from "~/lib/settings/state";

export const account = (change: Partial<AccountSettings> = {}): AccountSettings => ({
  emailNotifications: "daily",
  interfaceLanguage: "english",
  translationLanguagePreference: null,
  translationLanguages: [
    { code: "en", name: "English" },
    { code: "fr", name: "français" },
  ],
  readingHistory: true,
  textualCustom: "sephardi",
  libraryAssistantEnabled: true,
  email: "user1@example.com",
  socialProviders: [],
  sheetsExport: { gauthEmail: null },
  torahSpecific: true,
  diaspora: true,
  readerChoiceAvailable: true,
  newReaderPaused: false,
  newReaderEnabled: true,
  ...change,
});

export const settingsState = (change: Partial<SettingsState> = {}): SettingsState => ({
  account: account(),
  developerAvailable: true,
  developer: emptyState(),
  fullName: "Reader One",
  email: "user1@example.com",
  ...change,
});

export const PROFILE = "# Background\nReads the daily daf in the evening.\n\n# Interests\nMedieval commentary, and how the Rishonim read each other.";
export const personalization = (change: { profile?: Partial<PersonalizationState["profile"]>; instructions?: Partial<PersonalizationState["instructions"]> } = {}): PersonalizationState => ({
  profile: { enabled: true, text: PROFILE, updatedAt: "2026-11-02T09:30:00Z", updatedBy: "la", ...change.profile },
  instructions: { enabled: true, text: "Keep answers short.", updatedAt: "2026-11-01T09:30:00Z", ...change.instructions },
});
