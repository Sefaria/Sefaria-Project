// Interface translation strings.
//
// The translation maps live in JSON so they can be edited in Weblate
// (which cannot parse .js). These JSON files are the source of truth, and
// every key is a stable ID (e.g. "header.log_in") — never English text:
//   i18n/interface/{en,he}.json - all interface strings, including ones scoped
//                                 to a specific component (namespace = the
//                                 component, e.g. "follow_button.follow")
// en.json is the Weblate source template and also supplies the English display
// text at runtime; he.json holds the Hebrew.
import interfaceEn from './i18n/interface/en.json';
import interfaceHe from './i18n/interface/he.json';
// TEMPORARY until the My Siddur design strings are in Weblate and merged: see pendingStrings.js
import PendingStrings, { PendingOverrides } from './i18n/pendingStrings';

const Strings = {
  _i18nInterfaceStrings: {
    en: { ...PendingStrings.en, ...interfaceEn, ...PendingOverrides.en },
    he: { ...PendingStrings.he, ...interfaceHe, ...PendingOverrides.he },
  },
};

export default Strings;
