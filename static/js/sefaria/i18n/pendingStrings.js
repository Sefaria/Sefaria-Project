// TEMPORARY: My Siddur strings from the design pass (2026-12-14) that are not in Weblate yet. The keys are the ones to
// create in Weblate; once they're there and merged into i18n/interface/{en,he}.json, delete this file and its import
// in strings.js. The JSON wins when a key is in both. Kept out of the JSON so this branch doesn't conflict with Weblate.
const PendingStrings = {
  en: {
    'my_siddur.save_my_preference': 'Save my preference',
    'my_siddur.change': 'Change',
    'my_siddur.preferences': 'Preferences',
  },
  he: {
    'my_siddur.save_my_preference': 'שמירת ההעדפה שלי',
    'my_siddur.change': 'שינוי',
    'my_siddur.preferences': 'העדפות',
  },
};

// TEMPORARY: changes to strings already in Weblate. These win over the JSON on this branch; change them in Weblate,
// then delete them.
export const PendingOverrides = {
  en: {
    'my_siddur.choose_nusach': 'Choose your nusach (custom)',
  },
  he: {
    'my_siddur.choose_nusach': 'בחירת נוסח',
    'my_siddur.continue_without_saving': 'המשך בלי שמירה',
  },
};

export default PendingStrings;
