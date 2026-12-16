// App-level actions any concept may call without prop plumbing. ReaderApp fills these on mount.
// setTranslationLanguagePreference(lang|null), setDefaultOption(option, value),
// getTranslationLanguagePreference() -> 'en' | 'fr' | ... | null, getDefaultPanelSettings() -> object,
// selectVersion(panelIndex, versionTitle, versionLanguage) switches the version shown in that reader panel.
export const app = {
  setTranslationLanguagePreference: () => {},
  setDefaultOption: () => {},
  getTranslationLanguagePreference: () => null,
  getDefaultPanelSettings: () => ({}),
  selectVersion: () => {},
};
