export const SignUpModalKind = {
  AddConnection: Symbol('Add Connection'),
  ViewHistory: Symbol('View History'),
  AddToSheet: Symbol('Add to Sheet'),
  AddTranslation: Symbol('Add Translation'),
  Follow: Symbol('Follow'),
  Notes: Symbol('Notes'),
  Save: Symbol('Save'),
  Default: Symbol('Default'),
};

const signUpModalContent = {
  [SignUpModalKind.ViewHistory]: {
    h2: {
      en: "Want to see where you've been?",
      he: 'מעוניינים לחזור לקריאות האחרונות שלכם?',
    },
    h3: {
      en: 'Create a free account to do more on Sefaria',
      he: 'פתחו חשבון משתמש בחינם כדי לעשות יותר עם ספריא',
    },
    contentList: [
      {
        icon: 'history-white.svg',
        bulletContent: {
          en: 'View your reading history',
          he: 'צפו בהיסטוריית הקריאה שלכם',
        },
      },
      {
        icon: 'lucide-star-white.svg',
        bulletContent: { en: 'Save passages to your favorites', he: 'שמרו קטעים במועדפים' },
      },
      {
        icon: 'note-white.svg',
        bulletContent: { en: 'Take notes', he: 'כתבו הערות' },
      },
      {
        icon: 'sheetsplus-white.svg',
        bulletContent: {
          en: 'Build & share source sheets',
          he: 'צרו ושתפו דפי מקורות',
        },
      },
    ],
  },
  [SignUpModalKind.AddConnection]: {
    h2: {
      en: 'Want to document a connection to another text?',
      he: 'רוצים לתעד חיבור לטקסט נוסף?',
    },
    h3: {
      en: 'Create a free account to do more on Sefaria',
      he: 'פתחו חשבון משתמש בחינם - ותוכלו לעשות הרבה יותר עם ספריא',
    },
    contentList: [
      {
        icon: 'tools-add-connection-white.svg',
        bulletContent: {
          en: 'Add interconnections & translations',
          he: 'הוסיפו תרגומים וחיבורים בין טקסטים',
        },
      },
      {
        icon: 'sheetsplus-white.svg',
        bulletContent: {
          en: 'Build & share source sheets',
          he: 'בנו ושתפו דפי מקורות',
        },
      },
      {
        icon: 'note-white.png',
        bulletContent: { en: 'Take notes', he: 'רשמו הערות' },
      },
      {
        icon: 'email-white.png',
        bulletContent: {
          en: 'Get updates on new texts',
          he: 'התעדכנו בטקסטים חדשים הנוספים לספרייה',
        },
      },
    ],
  },
  [SignUpModalKind.AddToSheet]: {
    h2: {
      en: 'Want to make your own source sheet?',
      he: 'רוצים ליצור דף מקורות משלכם?',
    },
    h3: {
      en: 'Create a free account to join the conversation',
      he: 'פתחו חשבון משתמש בחינם כדי להוסיף דפי מקורות משלכם - ועוד:',
    },
    contentList: [
      {
        icon: 'sheetsplus-white.svg',
        bulletContent: {
          en: 'Build & share source sheets',
          he: 'בנו ושתפו דפי מקורות',
        },
      },
      {
        icon: 'lucide-star-white.svg',
        bulletContent: { en: 'Save passages to your favorites', he: 'שמרו קטעים במועדפים' },
      },
      {
        icon: 'note-white.svg',
        bulletContent: { en: 'Take notes', he: 'רשמו הערות' },
      },
      {
        icon: 'share-icon-white.svg',
        bulletContent: {
          en: 'Connect with other users',
          he: 'התחברו עם משתמשי ספריא אחרים',
        },
      },
    ],
  },
  [SignUpModalKind.AddTranslation]: {
    h2: {
      en: 'Have your own translation of this text?',
      he: 'יש לכם תרגום משלכם לטקסט זה?',
    },
    h3: {
      en: 'Create a free account to add it to the library & do more on Sefaria',
      he: 'פתחו חשבון משתמש בחינם כדי להוסיף אותו לספרייה - ועוד:',
    },
    contentList: [
      {
        icon: 'sheetsplus-white.svg',
        bulletContent: {
          en: 'Build & share source sheets',
          he: 'בנו ושתפו דפי מקורות',
        },
      },
      {
        icon: 'lucide-star-white.svg',
        bulletContent: { en: 'Save passages to your favorites', he: 'שמרו קטעים במועדפים' },
      },
      {
        icon: 'note-white.svg',
        bulletContent: { en: 'Take notes', he: 'רשמו הערות' },
      },
      {
        icon: 'share-icon-white.svg',
        bulletContent: {
          en: 'Connect with other users',
          he: 'התחברו עם משתמשי ספריא אחרים',
        },
      },
    ],
  },
  [SignUpModalKind.Follow]: {
    h2: {
      en: 'Want to connect with other Sefaria users?',
      he: 'רוצים להתחבר עם משתמשים אחרים בספריא?',
    },
    h3: {
      en: 'Create a free account to join the conversation',
      he: 'פתחו חשבון משתמש בחינם והצטרפו לשיח',
    },
    contentList: [
      {
        icon: 'profile-white.svg',
        bulletContent: {
          en: 'Follow your favorite creators',
          he: 'עקבו אחרי היוצרים האהובים עליכם',
        },
      },
      {
        icon: 'sheetsplus-white.svg',
        bulletContent: {
          en: 'Build & share source sheets',
          he: 'בנו ושתפו דפי מקורות',
        },
      },
      {
        icon: 'note-white.svg',
        bulletContent: { en: 'Send messages', he: 'שלחו הודעות דרך ספריא' },
      },
    ],
  },
  [SignUpModalKind.Notes]: {
    h2: { en: 'Don’t lose that thought!', he: 'אל תשכחו את המחשבה שעלתה בכם!' },
    h3: {
      en: 'Create a free account to do more on Sefaria',
      he: 'פתחו חשבון משתמש בחינם כדי לעשות יותר עם ספריא',
    },
    contentList: [
      {
        icon: 'note-white.svg',
        bulletContent: {
          en: 'Take notes on this text',
          he: 'רשמו הערות על הטקסט שאתם לומדים',
        },
      },
      {
        icon: 'sheetsplus-white.svg',
        bulletContent: {
          en: 'Build & create source sheets',
          he: 'בנו ושתפו דפי מקורות',
        },
      },
      {
        icon: 'share-icon-white.svg',
        bulletContent: {
          en: 'Connect with other users',
          he: 'התחברו עם משתמשים אחרים באתר',
        },
      },
      {
        icon: 'email-white.png',
        bulletContent: {
          en: 'Get updates on new features',
          he: 'קבלו עדכונים טכנולוגיים על תכונות חדשות בספריא',
        },
      },
    ],
  },
  [SignUpModalKind.Save]: {
    // Copy: Penina, 2026-12-13 (was "Want to return to this text?" / "View your reading history"). One modal for
    // desktop and phone: "Save to Favorites" in the resources panel opens this one too
    h2: { en: 'Want to save this?', he: 'רוצים לשמור את זה?' },
    h3: {
      en: 'Create a free account to do more on Sefaria',
      he: 'פתחו חשבון משתמש בחינם כדי לעשות יותר עם ספריא',
    },
    contentList: [
      {
        icon: 'lucide-star-white.svg',
        bulletContent: { en: 'Save passages and source sheets', he: 'שמרו קטעים ודפי מקורות' },
      },
      {
        icon: 'note-white.svg',
        bulletContent: { en: 'Take notes', he: 'כתבו הערות' },
      },
      {
        icon: 'history-white.svg',
        bulletContent: {
          en: 'View the texts you are currently learning',
          he: 'צפייה בטקסטים שבלימוד כעת',
        },
      },
      {
        icon: 'sheetsplus-white.svg',
        bulletContent: {
          en: 'Build & share source sheets',
          he: 'צרו ושתפו דפי מקורות',
        },
      },
    ],
  },
  [SignUpModalKind.Default]: {
    h2: { en: 'Love Learning?', he: 'אוהבים ללמוד?' },
    h3: {
      en: 'Sign up to get more from Sefaria',
      he: 'הרשמו כדי לקבל יותר מספריא',
    },
    contentList: [
      {
        icon: 'lucide-star-white.svg',
        bulletContent: { en: 'Save passages to your favorites', he: 'שמרו קטעים במועדפים' },
      },
      {
        icon: 'sheet-white.png',
        bulletContent: { en: 'Make source sheets', he: 'הכינו דפי מקורות' },
      },
      {
        icon: 'note-white.png',
        bulletContent: { en: 'Take notes', he: 'שמרו הערות' },
      },
      {
        icon: 'email-white.png',
        bulletContent: { en: 'Stay in the know', he: 'השארו מעודכנים' },
      },
    ],
  },
};

export function generateContentForModal(signUpModalKind) {
  if (Object.prototype.hasOwnProperty.call(signUpModalContent, signUpModalKind)) {
    return signUpModalContent[signUpModalKind];
  } else {
    return signUpModalContent[SignUpModalKind.Default];
  }
}
