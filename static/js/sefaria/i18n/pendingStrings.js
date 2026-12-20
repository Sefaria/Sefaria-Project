// TEMPORARY: every My Siddur string from the design pass, in one place so they show on the Cauldron before they're in
// Weblate. These win over i18n/interface/{en,he}.json. Once the keys are in Weblate and merged into the JSON, delete
// this file and its import in strings.js.
const PendingStrings = {
  en: {
    'my_siddur.preferences': 'Preferences',
    'my_siddur.menu_title': 'Current Siddur',
    'my_siddur.change': 'Change',
    'my_siddur.sheet_title': 'My Siddur',
    'my_siddur.sheet_subtitle': 'Choose your nusach (custom)',
    'my_siddur.save_to_my_account': 'Save to my account',
    'my_siddur.continue_without_saving': 'Continue without saving',
    'my_siddur.title': 'My Siddur',
    'my_siddur.versions': 'Siddurim',
    'my_siddur.switched': 'Opened in your siddur',
    'my_siddur.menu_note_title': 'Your siddur is saved',
    'my_siddur.menu_note_body': 'Tap {name} in the menu to get back to your nusach anytime.', // {name}: the menu item's icon and bold name
  },
  he: {
    'my_siddur.preferences': 'העדפות',
    'my_siddur.menu_title': 'הסידור הנוכחי',
    'my_siddur.change': 'שינוי',
    'my_siddur.sheet_title': 'הסידור שלי',
    'my_siddur.sheet_subtitle': 'בחירת נוסח',
    'my_siddur.save_to_my_account': 'שמירה לחשבון שלי',
    'my_siddur.continue_without_saving': 'המשך בלי שמירה',
    'my_siddur.title': 'הסידור שלי',
    'my_siddur.versions': 'סידורים',
    'my_siddur.switched': 'נפתח בסידור שלך',
    'my_siddur.menu_note_title': 'הסידור שלך נשמר',
    'my_siddur.menu_note_body': 'לחיצה על {name} בתפריט תחזיר אותך בדיוק לנוסח שלך.',
  },
};

export default PendingStrings;
