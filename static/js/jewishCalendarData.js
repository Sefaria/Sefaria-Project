// POC: one cycle, from Tevet 5787 to Kislev 5788, on the Diaspora calendar. Dates are fixed, not calculated.
const JEWISH_CALENDAR = [
  {
    title: { en: 'Tevet', he: 'טבת' },
    year: 5787,
    dates: { en: 'Dec 11, 2026 – Jan 8, 2027', he: '11 בדצמבר 2026 – 8 בינואר 2027' },
    holidays: [
      {
        id: 'asarah-betevet',
        kind: 'fast',
        title: { en: 'Asarah BeTevet', he: 'עשרה בטבת' },
        date: { en: 'Sunday, December 20, 2026', he: 'יום ראשון, 20 בדצמבר 2026' },
        hebrewDate: { en: '10 Tevet', he: 'י׳ בטבת' },
        blurb: {
          en: 'A minor fast, from dawn until nightfall, that marks the start of the Babylonian siege of Jerusalem in the sixth century BCE, which ended with the destruction of the First Temple.',
          he: 'צום קל שנמשך מעלות השחר ועד הלילה, לזכר המצור הבבלי על ירושלים במאה השישית לפנה״ס, שהסתיים בחורבן בית המקדש הראשון.',
        },
        links: [
          { url: '/Ezekiel.24.1-2', title: { en: 'The day the siege began', he: 'היום שבו החל המצור' } },
          { url: '/Mishneh_Torah%2C_Fasts.5.1-2', title: { en: 'Rambam: why we fast', he: 'רמב״ם: טעם הצום' } },
          {
            url: '/Peninei_Halakhah%2C_Zemanim.6.2.2-3',
            title: { en: 'The many meanings of the tenth of Tevet', he: 'משמעויותיו של עשרה בטבת' },
          },
          { url: '/topics/asarah-betevet', title: { en: 'Asarah BeTevet on Sefaria', he: 'עשרה בטבת בספריא' } },
        ],
      },
    ],
  },
  {
    title: { en: 'Shevat', he: 'שבט' },
    year: 5787,
    dates: { en: 'Jan 9 – Feb 7, 2027', he: '9 בינואר – 7 בפברואר 2027' },
    holidays: [
      {
        id: 'tu-bishvat',
        kind: 'minor',
        title: { en: 'Tu BiShvat', he: 'ט״ו בשבט' },
        date: { en: 'Saturday, January 23', he: 'שבת, 23 בינואר' },
        hebrewDate: { en: '15 Shevat', he: 'ט״ו בשבט' },
        blurb: {
          en: 'The New Year for trees and planting. It is often celebrated by eating fruit, especially the kinds that grow in the Land of Israel.',
          he: 'ראש השנה לאילנות. נהוג לחגוג אותו באכילת פירות, ובמיוחד פירות שנשתבחה בהם ארץ ישראל.',
        },
        links: [
          { url: '/Mishnah_Rosh_Hashanah.1.1', title: { en: '“The New Year for trees”', he: '״ראש השנה לאילן״' } },
          { url: '/Deuteronomy.8.7-10', title: { en: 'The seven species of the Land', he: 'שבעת המינים' } },
          { url: '/Taanit.23a', title: { en: 'Honi and the carob tree', he: 'חוני המעגל ועץ החרוב' } },
          {
            url: '/Peri_Etz_Hadar',
            title: { en: 'Pri Etz Hadar: the kabbalistic seder', he: 'פרי עץ הדר: סדר ט״ו בשבט' },
          },
          { url: '/topics/tu-bishvat', title: { en: 'Tu BiShvat on Sefaria', he: 'ט״ו בשבט בספריא' } },
        ],
      },
      {
        id: 'shabbat-shirah',
        kind: 'shabbat',
        title: { en: 'Shabbat Shirah', he: 'שבת שירה' },
        date: { en: 'Saturday, January 23', he: 'שבת, 23 בינואר' },
        hebrewDate: { en: '15 Shevat', he: 'ט״ו בשבט' },
        blurb: {
          en: 'The “Shabbat of Song,” when the Torah reading includes the song the Israelites sang after crossing the Red Sea.',
          he: 'השבת שבה קוראים בתורה את שירת הים, ששרו בני ישראל לאחר קריעת ים סוף.',
        },
        links: [
          { url: '/Exodus.15.1-21', title: { en: 'The Song of the Sea', he: 'שירת הים' } },
          { url: '/Exodus.13.17-17.16', title: { en: 'Torah: Exodus 13:17-17:16', he: 'תורה: שמות י״ג:י״ז-י״ז:ט״ז' } },
          { url: '/Judges.4.4-5.31', title: { en: 'Haftarah: Judges 4:4-5:31', he: 'הפטרה: שופטים ד׳:ד׳-ה׳:ל״א' } },
          { url: '/topics/parashat-beshalach', title: { en: 'Parashat Beshalach on Sefaria', he: 'פרשת בשלח בספריא' } },
        ],
      },
    ],
  },
  {
    title: { en: 'Adar I', he: 'אדר א׳' },
    year: 5787,
    dates: { en: 'Feb 8 – Mar 9, 2027', he: '8 בפברואר – 9 במרץ 2027' },
    holidays: [
      {
        id: 'purim-katan',
        kind: 'minor',
        title: { en: 'Purim Katan', he: 'פורים קטן' },
        date: { en: 'Sunday, February 21', he: 'יום ראשון, 21 בפברואר' },
        hebrewDate: { en: '14 Adar I', he: 'י״ד באדר א׳' },
        blurb: {
          en: '“Little Purim.” In a leap year, Purim is celebrated in the second Adar, and the same date in the first Adar keeps a trace of its joy.',
          he: 'בשנה מעוברת חוגגים את פורים באדר ב׳, ואילו י״ד באדר א׳ נקרא פורים קטן ונשמר בו מעט משמחת החג.',
        },
        links: [
          { url: '/Mishnah_Megillah.1.4', title: { en: 'What sets the two Adars apart', he: 'ההבדל בין שני האדרים' } },
          {
            url: '/Shulchan_Arukh%2C_Orach_Chayim.697.1',
            title: { en: 'Shulchan Arukh: the laws of the day', he: 'שולחן ערוך: דיני היום' },
          },
          { url: '/topics/purim-katan', title: { en: 'Purim Katan on Sefaria', he: 'פורים קטן בספריא' } },
        ],
      },
      {
        id: 'shabbat-shekalim',
        kind: 'shabbat',
        title: { en: 'Shabbat Shekalim', he: 'שבת שקלים' },
        date: { en: 'Saturday, March 6', he: 'שבת, 6 במרץ' },
        hebrewDate: { en: '27 Adar I', he: 'כ״ז באדר א׳' },
        blurb: {
          en: 'The first of four special Shabbatot before Passover. An added reading recalls the half-shekel that every Israelite gave toward the Tabernacle.',
          he: 'הראשונה מארבע השבתות המיוחדות שלפני פסח. קוראים בה על מחצית השקל שנתן כל אחד מישראל למשכן.',
        },
        links: [
          { url: '/Exodus.30.11-16', title: { en: 'Maftir: Exodus 30:11-16', he: 'מפטיר: שמות ל׳:י״א-ט״ז' } },
          { url: '/II_Kings.12.1-17', title: { en: 'Haftarah: II Kings 12:1-17', he: 'הפטרה: מלכים ב י״ב:א׳-י״ז' } },
          { url: '/Mishnah_Shekalim.1', title: { en: 'Mishnah Shekalim', he: 'משנה שקלים' } },
          { url: '/topics/the-four-parshiot', title: { en: 'The Four Parshiot on Sefaria', he: 'ארבע פרשיות בספריא' } },
        ],
      },
    ],
  },
  {
    title: { en: 'Adar II', he: 'אדר ב׳' },
    year: 5787,
    dates: { en: 'Mar 10 – Apr 7, 2027', he: '10 במרץ – 7 באפריל 2027' },
    holidays: [
      {
        id: 'shabbat-zakhor',
        kind: 'shabbat',
        title: { en: 'Shabbat Zakhor', he: 'שבת זכור' },
        date: { en: 'Saturday, March 20', he: 'שבת, 20 במרץ' },
        hebrewDate: { en: '11 Adar II', he: 'י״א באדר ב׳' },
        blurb: {
          en: 'The Shabbat before Purim, when we read the command to remember Amalek’s attack on the Israelites. Haman is traditionally counted among Amalek’s descendants.',
          he: 'השבת שלפני פורים, שבה קוראים את הציווי לזכור את מעשה עמלק. לפי המסורת, המן הוא מזרעו של עמלק.',
        },
        links: [
          {
            url: '/Deuteronomy.25.17-19',
            title: { en: 'Maftir: Deuteronomy 25:17-19', he: 'מפטיר: דברים כ״ה:י״ז-י״ט' },
          },
          { url: '/I_Samuel.15.2-34', title: { en: 'Haftarah: I Samuel 15:2-34', he: 'הפטרה: שמואל א ט״ו:ב׳-ל״ד' } },
          { url: '/Mishnah_Megillah.3.4', title: { en: 'The four special Shabbatot', he: 'ארבע הפרשיות' } },
          { url: '/topics/the-four-parshiot', title: { en: 'The Four Parshiot on Sefaria', he: 'ארבע פרשיות בספריא' } },
        ],
      },
      {
        id: 'fast-of-esther',
        kind: 'fast',
        title: { en: 'Fast of Esther', he: 'תענית אסתר' },
        date: { en: 'Monday, March 22', he: 'יום שני, 22 במרץ' },
        hebrewDate: { en: '13 Adar II', he: 'י״ג באדר ב׳' },
        blurb: {
          en: 'A minor fast on the day before Purim, from dawn until nightfall, that recalls the fasting of the Jews in the Book of Esther.',
          he: 'צום קל ביום שלפני פורים, מעלות השחר ועד הלילה, לזכר תעניתם של היהודים בימי מגילת אסתר.',
        },
        links: [
          { url: '/Esther.4.15-17', title: { en: 'Esther calls for a fast', he: 'אסתר גוזרת צום' } },
          {
            url: '/Shulchan_Arukh%2C_Orach_Chayim.686',
            title: { en: 'Shulchan Arukh: the laws of the fast', he: 'שולחן ערוך: דיני התענית' },
          },
          { url: '/topics/fast-of-esther', title: { en: 'The Fast of Esther on Sefaria', he: 'תענית אסתר בספריא' } },
        ],
      },
      {
        id: 'purim',
        kind: 'major',
        title: { en: 'Purim', he: 'פורים' },
        date: { en: 'Tuesday, March 23', he: 'יום שלישי, 23 במרץ' },
        hebrewDate: { en: '14 Adar II', he: 'י״ד באדר ב׳' },
        blurb: {
          en: 'Purim commemorates the events of the Book of Esther, in which Queen Esther and Mordekhai overturn a decree of genocide against the Jews of the ancient Persian Empire.',
          he: 'חג לזכר האירועים המסופרים במגילת אסתר, שבה הצליחו אסתר ומרדכי לבטל את הגזירה להשמיד את יהודי האימפריה הפרסית.',
        },
        links: [
          { url: '/Esther', title: { en: 'The Book of Esther', he: 'מגילת אסתר' } },
          { url: '/Exodus.17.8-16', title: { en: 'Torah: Exodus 17:8-16', he: 'תורה: שמות י״ז:ח׳-ט״ז' } },
          {
            url: '/Siddur_Sefard%2C_Purim%2C_Megillah_Reading',
            title: { en: 'Blessings before and after the Megillah', he: 'ברכות המגילה' },
          },
          { url: '/Megillah.7', title: { en: 'Mishloach manot and the Purim feast', he: 'משלוח מנות וסעודת פורים' } },
          {
            url: '/Mishneh_Torah%2C_Scroll_of_Esther_and_Hanukkah.2',
            title: { en: 'Rambam: gifts to the poor outweigh the feast', he: 'רמב״ם: מתנות לאביונים' },
          },
          { url: '/topics/purim', title: { en: 'Purim on Sefaria', he: 'פורים בספריא' } },
        ],
      },
      {
        id: 'shushan-purim',
        kind: 'minor',
        title: { en: 'Shushan Purim', he: 'שושן פורים' },
        date: { en: 'Wednesday, March 24', he: 'יום רביעי, 24 במרץ' },
        hebrewDate: { en: '15 Adar II', he: 'ט״ו באדר ב׳' },
        blurb: {
          en: 'Jerusalem, and other cities that were walled in ancient times, celebrate Purim a day later, as the Jews of Shushan did.',
          he: 'בירושלים ובערים שהיו מוקפות חומה בימי קדם חוגגים את פורים יום מאוחר יותר, כפי שעשו יהודי שושן.',
        },
        links: [
          {
            url: '/Esther.9.18-19',
            title: { en: 'Why Shushan celebrated a day later', he: 'מדוע חגגו בשושן יום אחר כך' },
          },
          { url: '/Mishnah_Megillah.1.1', title: { en: 'Who reads the Megillah when', he: 'מועדי קריאת המגילה' } },
          {
            url: '/Megillah.2b',
            title: { en: 'Talmud: cities walled since Joshua’s day', he: 'תלמוד: כרכים המוקפים חומה' },
          },
        ],
      },
      {
        id: 'shabbat-parah',
        kind: 'shabbat',
        title: { en: 'Shabbat Parah', he: 'שבת פרה' },
        date: { en: 'Saturday, March 27', he: 'שבת, 27 במרץ' },
        hebrewDate: { en: '18 Adar II', he: 'י״ח באדר ב׳' },
        blurb: {
          en: 'An added reading describes the red heifer, whose ashes purified people so that they could take part in the Passover offering.',
          he: 'קוראים בה את פרשת פרה אדומה, שאפרה טיהר את הטמאים כדי שיוכלו להקריב את קורבן הפסח.',
        },
        links: [
          { url: '/Numbers.19.1-22', title: { en: 'Maftir: Numbers 19:1-22', he: 'מפטיר: במדבר י״ט:א׳-כ״ב' } },
          { url: '/Ezekiel.36.16-38', title: { en: 'Haftarah: Ezekiel 36:16-38', he: 'הפטרה: יחזקאל ל״ו:ט״ז-ל״ח' } },
          {
            url: '/Megillah.30a',
            title: { en: 'Talmud: when to read about the red heifer', he: 'תלמוד: מתי קוראים פרשת פרה' },
          },
          { url: '/topics/the-four-parshiot', title: { en: 'The Four Parshiot on Sefaria', he: 'ארבע פרשיות בספריא' } },
        ],
      },
      {
        id: 'shabbat-hachodesh',
        kind: 'shabbat',
        title: { en: 'Shabbat HaChodesh', he: 'שבת החודש' },
        date: { en: 'Saturday, April 3', he: 'שבת, 3 באפריל' },
        hebrewDate: { en: '25 Adar II', he: 'כ״ה באדר ב׳' },
        blurb: {
          en: 'The last of the four special Shabbatot, just before the month of Nisan. We read the first commandment given to the people of Israel: to count the months.',
          he: 'האחרונה מארבע הפרשיות, סמוך לראש חודש ניסן. קוראים בה את המצווה הראשונה שניתנה לעם ישראל: קידוש החודש.',
        },
        links: [
          { url: '/Exodus.12.1-20', title: { en: 'Maftir: Exodus 12:1-20', he: 'מפטיר: שמות י״ב:א׳-כ׳' } },
          {
            url: '/Ezekiel.45.16-46.18',
            title: { en: 'Haftarah: Ezekiel 45:16-46:18', he: 'הפטרה: יחזקאל מ״ה:ט״ז-מ״ו:י״ח' },
          },
          { url: '/topics/shabbat-hachodesh', title: { en: 'Shabbat HaChodesh on Sefaria', he: 'שבת החודש בספריא' } },
        ],
      },
    ],
  },
  {
    title: { en: 'Nisan', he: 'ניסן' },
    year: 5787,
    dates: { en: 'Apr 8 – May 7, 2027', he: '8 באפריל – 7 במאי 2027' },
    holidays: [
      {
        id: 'shabbat-hagadol',
        kind: 'shabbat',
        title: { en: 'Shabbat HaGadol', he: 'שבת הגדול' },
        date: { en: 'Saturday, April 17', he: 'שבת, 17 באפריל' },
        hebrewDate: { en: '10 Nisan', he: 'י׳ בניסן' },
        blurb: {
          en: '“The Great Shabbat,” just before Passover. Many reasons are given for the name, and in many communities the rabbi gives a long sermon about the holiday.',
          he: 'השבת האחרונה לפני פסח. טעמים רבים ניתנו לשמה, ובקהילות רבות נוהג הרב לדרוש בה בענייני החג.',
        },
        links: [
          { url: '/Malachi.3.4-24', title: { en: 'Haftarah: Malachi 3:4-24', he: 'הפטרה: מלאכי ג׳:ד׳-כ״ד' } },
          {
            url: '/Shulchan_Arukh%2C_Orach_Chayim.430',
            title: { en: 'Why it is called “the Great Shabbat”', he: 'מדוע נקראת ״שבת הגדול״' },
          },
          { url: '/topics/shabbat-hagadol', title: { en: 'Shabbat HaGadol on Sefaria', he: 'שבת הגדול בספריא' } },
        ],
      },
      {
        id: 'fast-of-the-firstborn',
        kind: 'fast',
        title: { en: 'Fast of the Firstborn', he: 'תענית בכורות' },
        date: { en: 'Wednesday, April 21', he: 'יום רביעי, 21 באפריל' },
        hebrewDate: { en: '14 Nisan', he: 'י״ד בניסן' },
        blurb: {
          en: 'On the day before Passover, firstborns customarily fast because the firstborns of Israel were spared in Egypt. Many attend a siyum, a celebration of finishing a text, and eat instead.',
          he: 'בערב פסח נוהגים הבכורות לצום, זכר להצלת בכורי ישראל במצרים. רבים משתתפים בסיום מסכת ונפטרים מן הצום.',
        },
        links: [
          { url: '/Exodus.12.29-30', title: { en: 'The plague of the firstborn', he: 'מכת בכורות' } },
          {
            url: '/Shulchan_Arukh%2C_Orach_Chayim.470',
            title: { en: 'Shulchan Arukh: the laws of the fast', he: 'שולחן ערוך: דיני התענית' },
          },
        ],
      },
      {
        id: 'erev-pesach',
        kind: 'minor',
        title: { en: 'Erev Pesach and the First Seder', he: 'ערב פסח וליל הסדר' },
        date: { en: 'Wednesday, April 21', he: 'יום רביעי, 21 באפריל' },
        hebrewDate: { en: '14 Nisan', he: 'י״ד בניסן' },
        blurb: {
          en: 'The house is searched for chametz the night before, and what remains is burned in the morning. At night comes the seder, a ritual dinner that retells the exodus from Egypt.',
          he: 'בלילה שלפני כן בודקים את החמץ, ובבוקר שורפים את הנותר. בערב עורכים את ליל הסדר ומספרים ביציאת מצרים.',
        },
        links: [
          { url: '/Pesach_Haggadah', title: { en: 'The Haggadah', he: 'הגדה של פסח' } },
          {
            url: '/Siddur_Sefard%2C_Nissan%2C_Search_for_Hametz',
            title: { en: 'The search for chametz', he: 'בדיקת חמץ' },
          },
          { url: '/Mishnah_Pesachim.10', title: { en: 'The Mishnah’s seder', he: 'הסדר במשנה' } },
          {
            url: '/Mishneh_Torah%2C_Leavened_and_Unleavened_Bread.7-8',
            title: { en: 'Rambam’s seder', he: 'סדר הפסח של הרמב״ם' },
          },
          { url: '/topics/haggadah', title: { en: 'The Haggadah on Sefaria', he: 'ההגדה בספריא' } },
        ],
      },
      {
        id: 'passover',
        kind: 'major',
        title: { en: 'Passover', he: 'פסח' },
        date: { en: 'Thursday, April 22 – Thursday, April 29', he: 'יום חמישי, 22 באפריל – יום חמישי, 29 באפריל' },
        hebrewDate: { en: '15–22 Nisan', he: 'ט״ו–כ״ב בניסן' },
        blurb: {
          en: 'A springtime festival of freedom that commemorates the Exodus from Egypt. It is observed by avoiding leavened grain and by telling the story of the Exodus at the seder.',
          he: 'חג האביב והחירות, לזכר יציאת מצרים. נמנעים בו מאכילת חמץ, ומספרים ביציאת מצרים בליל הסדר.',
        },
        links: [
          { url: '/Exodus.12.21-51', title: { en: 'Torah: Exodus 12:21-51', he: 'תורה: שמות י״ב:כ״א-נ״א' } },
          { url: '/Joshua.5.2-6.1', title: { en: 'Haftarah: Joshua 5:2-6:1', he: 'הפטרה: יהושע ה׳:ב׳-ו׳:א׳' } },
          {
            url: '/Siddur_Ashkenaz%2C_Festivals%2C_Prayer_for_Dew',
            title: { en: 'Tefillat Tal, the prayer for dew', he: 'תפילת טל' },
          },
          { url: '/Song_of_Songs', title: { en: 'Song of Songs', he: 'שיר השירים' } },
          { url: '/Siddur_Ashkenaz%2C_Festivals%2C_Rosh_Chodesh%2C_Hallel', title: { en: 'Hallel', he: 'הלל' } },
          { url: '/topics/passover', title: { en: 'Passover on Sefaria', he: 'פסח בספריא' } },
        ],
      },
      {
        id: 'sefirat-haomer',
        kind: 'minor',
        title: { en: 'Counting of the Omer', he: 'ספירת העומר' },
        date: { en: 'From Thursday night, April 22, to Shavuot', he: 'מיום חמישי בערב, 22 באפריל, ועד שבועות' },
        hebrewDate: { en: '16 Nisan – 5 Sivan', he: 'ט״ז בניסן – ה׳ בסיוון' },
        blurb: {
          en: 'The 49 days between Passover and Shavuot are counted aloud, one by one. It is traditionally a solemn time, when many avoid celebrations.',
          he: '49 הימים שבין פסח לשבועות נספרים בקול, יום אחר יום. נוהגים בהם מקצת מנהגי אבלות.',
        },
        links: [
          { url: '/Leviticus.23.15-16', title: { en: 'The commandment to count', he: 'מצוות הספירה' } },
          {
            url: '/Siddur_Sefard%2C_Weekday_Maariv%2C_Sefirat_HaOmer',
            title: { en: 'The blessing and the count', he: 'ברכת הספירה' },
          },
          {
            url: '/Pirkei_Avot.1',
            title: { en: 'Pirkei Avot, studied between the holidays', he: 'פרקי אבות, הנלמדים בין החגים' },
          },
          { url: '/topics/sefirat-haomer', title: { en: 'Sefirat HaOmer on Sefaria', he: 'ספירת העומר בספריא' } },
        ],
      },
      {
        id: 'seventh-day-of-passover',
        kind: 'major',
        title: { en: 'Last Days of Passover', he: 'שביעי של פסח' },
        date: { en: 'Wednesday, April 28 – Thursday, April 29', he: 'יום רביעי, 28 באפריל – יום חמישי, 29 באפריל' },
        hebrewDate: { en: '21–22 Nisan', he: 'כ״א–כ״ב בניסן' },
        blurb: {
          en: 'The seventh day recalls the splitting of the Red Sea. In the Diaspora an eighth day is added, with Yizkor and Isaiah’s vision of a world at peace.',
          he: 'ביום השביעי של פסח מציינים את קריעת ים סוף. בתפוצות מוסיפים יום שמיני, ובו אומרים יזכור וקוראים את חזון השלום של ישעיהו.',
        },
        links: [
          { url: '/Exodus.15.1-21', title: { en: 'The Song of the Sea', he: 'שירת הים' } },
          {
            url: '/Megillah.10b',
            title: { en: '“My creations are drowning, and you sing?”', he: '״מעשה ידיי טובעים בים ואתם אומרים שירה?״' },
          },
          {
            url: '/Isaiah.10.32-12.6',
            title: { en: 'Haftarah: Isaiah 10:32-12:6', he: 'הפטרה: ישעיהו י׳:ל״ב-י״ב:ו׳' },
          },
          { url: '/Siddur_Sefard%2C_Holidays%2C_Yizkor', title: { en: 'Yizkor', he: 'יזכור' } },
          {
            url: '/topics/splitting-of-the-red-sea',
            title: { en: 'The splitting of the sea on Sefaria', he: 'קריעת ים סוף בספריא' },
          },
        ],
      },
      {
        id: 'yom-hashoah',
        kind: 'modern',
        title: { en: 'Yom HaShoah', he: 'יום הזיכרון לשואה ולגבורה' },
        date: { en: 'Tuesday, May 4', he: 'יום שלישי, 4 במאי' },
        hebrewDate: { en: '27 Nisan', he: 'כ״ז בניסן' },
        blurb: {
          en: 'Israel’s official day for remembering the six million Jews murdered in the Holocaust and the Jewish resistance.',
          he: 'יום הזיכרון הרשמי במדינת ישראל לשישה מיליון היהודים שנרצחו בשואה ולגבורתם של הלוחמים והמורדים.',
        },
        links: [
          {
            url: '/Psalms.79',
            title: { en: 'Psalm 79: “They have poured out their blood like water”', he: 'תהילים ע״ט: ״שפכו דמם כמים״' },
          },
          {
            url: '/Kinnot_for_Tisha_B%27Av_%28Ashkenaz%29%2C_Kinot_for_Tisha_B%27Av_Day.46',
            title: { en: 'Kinah for the Holocaust', he: 'קינה על השואה' },
          },
          {
            url: '/With_God_in_Hell',
            title: { en: 'Eliezer Berkovits, With God in Hell', he: 'אליעזר ברקוביץ, With God in Hell' },
          },
          { url: '/topics/yom-hashoah', title: { en: 'Yom HaShoah on Sefaria', he: 'יום השואה בספריא' } },
        ],
      },
    ],
  },
  {
    title: { en: 'Iyar', he: 'אייר' },
    year: 5787,
    dates: { en: 'May 8 – Jun 5, 2027', he: '8 במאי – 5 ביוני 2027' },
    holidays: [
      {
        id: 'yom-hazikaron',
        kind: 'modern',
        title: { en: 'Yom HaZikaron', he: 'יום הזיכרון לחללי מערכות ישראל' },
        date: { en: 'Tuesday, May 11', he: 'יום שלישי, 11 במאי' },
        hebrewDate: { en: '4 Iyar', he: 'ד׳ באייר' },
        blurb: {
          en: 'A day of mourning, on the eve of Israel’s Independence Day, for those who died in battle for the State of Israel or as victims of terrorist attacks.',
          he: 'יום אבל לאומי, ערב יום העצמאות, לזכר הנופלים במערכות ישראל ונפגעי פעולות האיבה.',
        },
        links: [
          {
            url: '/II_Samuel.1.17-27',
            title: { en: 'David’s lament: “How the mighty have fallen”', he: 'קינת דוד: ״איך נפלו גיבורים״' },
          },
          {
            url: '/Psalms.144',
            title: { en: 'Psalm 144: “Who trains my hands for battle”', he: 'תהילים קמ״ד: ״המלמד ידיי לקרב״' },
          },
          { url: '/Jeremiah.31.15-17', title: { en: 'Rachel weeps for her children', he: 'רחל מבכה על בניה' } },
          {
            url: '/topics/יום-הזכרון-לחללי-מערכות-ישראל',
            title: { en: 'Yom HaZikaron on Sefaria', he: 'יום הזיכרון בספריא' },
          },
        ],
      },
      {
        id: 'yom-haatzmaut',
        kind: 'modern',
        title: { en: 'Yom HaAtzmaut', he: 'יום העצמאות' },
        date: { en: 'Wednesday, May 12', he: 'יום רביעי, 12 במאי' },
        hebrewDate: { en: '5 Iyar', he: 'ה׳ באייר' },
        blurb: {
          en: 'Israel’s Independence Day, on the Hebrew date when the State of Israel was declared in 1948. Many synagogues mark it with special prayers.',
          he: 'יום הכרזת המדינה בה׳ באייר תש״ח. בבתי כנסת רבים מציינים אותו בתפילות מיוחדות.',
        },
        links: [
          {
            url: '/Siddur_Ashkenaz%2C_Shabbat%2C_Shacharit%2C_Communal_Prayers%2C_Prayer_of_the_State_of_Israel',
            title: { en: 'Prayer for the State of Israel', he: 'תפילה לשלום המדינה' },
          },
          {
            url: '/Psalms.126',
            title: {
              en: 'Psalm 126: “When God returned the exiles of Zion”',
              he: 'תהילים קכ״ו: ״בשוב ה׳ את שיבת ציון״',
            },
          },
          { url: '/Ezekiel.37.1-14', title: { en: 'The valley of dry bones', he: 'חזון העצמות היבשות' } },
          { url: '/Siddur_Ashkenaz%2C_Festivals%2C_Rosh_Chodesh%2C_Hallel', title: { en: 'Hallel', he: 'הלל' } },
          { url: '/topics/yom-haatzmaut', title: { en: 'Yom HaAtzmaut on Sefaria', he: 'יום העצמאות בספריא' } },
        ],
      },
      {
        id: 'pesach-sheni',
        kind: 'minor',
        title: { en: 'Pesach Sheni', he: 'פסח שני' },
        date: { en: 'Friday, May 21', he: 'יום שישי, 21 במאי' },
        hebrewDate: { en: '14 Iyar', he: 'י״ד באייר' },
        blurb: {
          en: 'A second chance, one month later, for people who were impure or far away and could not bring the Passover offering on time.',
          he: 'הזדמנות שנייה, חודש אחרי ערב פסח, למי שהיה טמא או רחוק ולא יכול היה להקריב את קורבן הפסח במועדו.',
        },
        links: [
          { url: '/Numbers.9.6-14', title: { en: '“Why should we be left out?”', he: '״למה ניגרע?״' } },
          { url: '/Mishnah_Pesachim.9.1-3', title: { en: 'The Mishnah on the second Passover', he: 'פסח שני במשנה' } },
          { url: '/Pesachim.93b', title: { en: 'Talmud: who counts as far away', he: 'תלמוד: מהי ״דרך רחוקה״' } },
          { url: '/topics/pesach-sheni', title: { en: 'Pesach Sheni on Sefaria', he: 'פסח שני בספריא' } },
        ],
      },
      {
        id: 'lag-baomer',
        kind: 'minor',
        title: { en: 'Lag BaOmer', he: 'ל״ג בעומר' },
        date: { en: 'Tuesday, May 25', he: 'יום שלישי, 25 במאי' },
        hebrewDate: { en: '18 Iyar', he: 'י״ח באייר' },
        blurb: {
          en: 'The 33rd day of the Omer, a day of celebration in an otherwise solemn period. Many mark it with outdoor parties and bonfires.',
          he: 'היום השלושים ושלושה לעומר, יום של שמחה בתוך ימי הספירה. רבים חוגגים אותו במדורות ובבילוי בחיק הטבע.',
        },
        links: [
          { url: '/Yevamot.62b', title: { en: 'Rabbi Akiva’s 24,000 students', he: 'תלמידיו של רבי עקיבא' } },
          { url: '/Shabbat.33b', title: { en: 'Rabbi Shimon bar Yochai in the cave', he: 'רבי שמעון בר יוחאי במערה' } },
          {
            url: '/Siddur_Sefard%2C_Lag_BaOmer_Songs%2C_Bar_Yochai',
            title: { en: '“Bar Yochai” (song)', he: 'הפיוט ״בר יוחאי״' },
          },
          { url: '/topics/lag-baomer', title: { en: 'Lag BaOmer on Sefaria', he: 'ל״ג בעומר בספריא' } },
        ],
      },
      {
        id: 'yom-yerushalayim',
        kind: 'modern',
        title: { en: 'Yom Yerushalayim', he: 'יום ירושלים' },
        date: { en: 'Friday, June 4', he: 'יום שישי, 4 ביוני' },
        hebrewDate: { en: '28 Iyar', he: 'כ״ח באייר' },
        blurb: {
          en: 'Jerusalem Day marks the establishment of Israeli control over the Old City in 1967 and renewed access to Jewish holy sites.',
          he: 'יום ירושלים מציין את איחוד העיר בשנת 1967 ואת חידוש הגישה למקומות הקדושים.',
        },
        links: [
          {
            url: '/Psalms.122',
            title: { en: 'Psalm 122: “Jerusalem, built up”', he: 'תהילים קכ״ב: ״ירושלים הבנויה״' },
          },
          {
            url: '/Psalms.137',
            title: { en: 'Psalm 137: “If I forget you, O Jerusalem”', he: 'תהילים קל״ז: ״אם אשכחך ירושלים״' },
          },
          {
            url: '/Zechariah.8.3-8',
            title: { en: 'Old and young in Jerusalem’s squares', he: 'זקנים וילדים ברחובות ירושלים' },
          },
          { url: '/topics/yom-yerushalayim', title: { en: 'Yom Yerushalayim on Sefaria', he: 'יום ירושלים בספריא' } },
        ],
      },
    ],
  },
  {
    title: { en: 'Sivan', he: 'סיוון' },
    year: 5787,
    dates: { en: 'Jun 6 – Jul 5, 2027', he: '6 ביוני – 5 ביולי 2027' },
    holidays: [
      {
        id: 'shavuot',
        kind: 'major',
        title: { en: 'Shavuot', he: 'שבועות' },
        date: { en: 'Friday, June 11 – Saturday, June 12', he: 'יום שישי, 11 ביוני – שבת, 12 ביוני' },
        hebrewDate: { en: '6–7 Sivan', he: 'ו׳–ז׳ בסיוון' },
        blurb: {
          en: 'Shavuot celebrates the wheat harvest and the giving of the Torah at Mount Sinai. Many stay up all night learning, read the Book of Ruth, and eat dairy foods.',
          he: 'חג הקציר ומתן תורה. רבים נוהגים ללמוד תורה כל הלילה, לקרוא את מגילת רות ולאכול מאכלי חלב.',
        },
        links: [
          { url: '/Exodus.19.1-20.23', title: { en: 'Torah: Exodus 19:1-20:23', he: 'תורה: שמות י״ט:א׳-כ׳:כ״ג' } },
          { url: '/Ruth', title: { en: 'The Book of Ruth', he: 'מגילת רות' } },
          { url: '/Akdamut_Milin', title: { en: 'Akdamut', he: 'אקדמות מילין' } },
          { url: '/Shabbat.88a', title: { en: '“We will do and we will listen”', he: '״נעשה ונשמע״' } },
          {
            url: '/Mishnah_Bikkurim.3',
            title: { en: 'The first-fruits procession to Jerusalem', he: 'העלאת הביכורים לירושלים' },
          },
          { url: '/topics/shavuot', title: { en: 'Shavuot on Sefaria', he: 'שבועות בספריא' } },
        ],
      },
    ],
  },
  {
    title: { en: 'Tammuz', he: 'תמוז' },
    year: 5787,
    dates: { en: 'Jul 6 – Aug 3, 2027', he: '6 ביולי – 3 באוגוסט 2027' },
    holidays: [
      {
        id: '17-tammuz',
        kind: 'fast',
        title: { en: 'Seventeenth of Tammuz', he: 'שבעה עשר בתמוז' },
        date: { en: 'Thursday, July 22', he: 'יום חמישי, 22 ביולי' },
        hebrewDate: { en: '17 Tammuz', he: 'י״ז בתמוז' },
        blurb: {
          en: 'A minor fast that commemorates the breach of Jerusalem’s walls in 70 CE. It opens three weeks of mourning that end with Tisha B’Av.',
          he: 'צום קל לזכר הבקעת חומות ירושלים בשנת 70 לספירה. ביום זה מתחילים שלושת השבועות, ימי ״בין המצרים״, הנמשכים עד תשעה באב.',
        },
        links: [
          { url: '/Mishnah_Ta%27anit.4.6', title: { en: 'Five calamities of the day', he: 'חמישה דברים שאירעו בו' } },
          { url: '/Taanit.28b', title: { en: 'Talmud: the breach of the walls', he: 'תלמוד: הבקעת החומות' } },
          { url: '/Zechariah.8.19', title: { en: 'When fasts will turn to joy', he: 'הצומות שיהפכו לששון' } },
          {
            url: '/topics/shivah-asar-betammuz',
            title: { en: 'Shivah Asar BeTammuz on Sefaria', he: 'י״ז בתמוז בספריא' },
          },
        ],
      },
    ],
  },
  {
    title: { en: 'Av', he: 'אב' },
    year: 5787,
    dates: { en: 'Aug 4 – Sep 2, 2027', he: '4 באוגוסט – 2 בספטמבר 2027' },
    holidays: [
      {
        id: 'shabbat-chazon',
        kind: 'shabbat',
        title: { en: 'Shabbat Chazon', he: 'שבת חזון' },
        date: { en: 'Saturday, August 7', he: 'שבת, 7 באוגוסט' },
        hebrewDate: { en: '4 Av', he: 'ד׳ באב' },
        blurb: {
          en: 'The “Shabbat of Vision,” before Tisha B’Av. It is named for the opening of its haftarah, Isaiah’s stern vision of Judah and Jerusalem.',
          he: 'השבת שלפני תשעה באב, הנקראת על שם פתיחת ההפטרה: ״חזון ישעיהו״.',
        },
        links: [
          { url: '/Isaiah.1.1-27', title: { en: 'Haftarah: Isaiah 1:1-27', he: 'הפטרה: ישעיהו א׳:א׳-כ״ז' } },
          {
            url: '/Deuteronomy.1.1-3.22',
            title: { en: 'Torah: Deuteronomy 1:1-3:22', he: 'תורה: דברים א׳:א׳-ג׳:כ״ב' },
          },
          { url: '/topics/parashat-devarim', title: { en: 'Parashat Devarim on Sefaria', he: 'פרשת דברים בספריא' } },
        ],
      },
      {
        id: 'tisha-bav',
        kind: 'fast',
        title: { en: 'Tisha B’Av', he: 'תשעה באב' },
        date: { en: 'Thursday, August 12', he: 'יום חמישי, 12 באוגוסט' },
        hebrewDate: { en: '9 Av', he: 'ט׳ באב' },
        blurb: {
          en: 'The saddest day of the Jewish year, a full fast from sundown to nightfall. It commemorates the destruction of the First and Second Temples and other tragedies.',
          he: 'יום האבל על חורבן בית המקדש הראשון והשני ועל אסונות נוספים בתולדות העם. הצום נמשך מערב עד ערב.',
        },
        links: [
          { url: '/Lamentations', title: { en: 'Eikhah (Lamentations)', he: 'מגילת איכה' } },
          { url: '/Kinnot_for_Tisha_B%27Av_%28Ashkenaz%29', title: { en: 'Kinot', he: 'קינות' } },
          { url: '/Gittin.55b-56a', title: { en: 'Kamtza and Bar Kamtza', he: 'קמצא ובר קמצא' } },
          { url: '/Yoma.9b', title: { en: 'Destroyed by baseless hatred', he: 'שנאת חינם' } },
          {
            url: '/Jeremiah.8.13-9.23',
            title: { en: 'Haftarah: Jeremiah 8:13-9:23', he: 'הפטרה: ירמיהו ח׳:י״ג-ט׳:כ״ג' },
          },
          { url: '/topics/tisha-bav', title: { en: 'Tisha B’Av on Sefaria', he: 'תשעה באב בספריא' } },
        ],
      },
      {
        id: 'shabbat-nachamu',
        kind: 'shabbat',
        title: { en: 'Shabbat Nachamu', he: 'שבת נחמו' },
        date: { en: 'Saturday, August 14', he: 'שבת, 14 באוגוסט' },
        hebrewDate: { en: '11 Av', he: 'י״א באב' },
        blurb: {
          en: 'The Shabbat after Tisha B’Av opens seven weeks of consolation with Isaiah’s words, “Comfort, oh comfort My people.”',
          he: 'השבת שאחרי תשעה באב פותחת את שבע שבתות הנחמה בדברי ישעיהו: ״נחמו נחמו עמי״.',
        },
        links: [
          { url: '/Isaiah.40.1-26', title: { en: 'Haftarah: Isaiah 40:1-26', he: 'הפטרה: ישעיהו מ׳:א׳-כ״ו' } },
          {
            url: '/Deuteronomy.3.23-7.11',
            title: { en: 'Torah: Deuteronomy 3:23-7:11', he: 'תורה: דברים ג׳:כ״ג-ז׳:י״א' },
          },
          {
            url: '/topics/parashat-vaetchanan',
            title: { en: 'Parashat Vaetchanan on Sefaria', he: 'פרשת ואתחנן בספריא' },
          },
        ],
      },
      {
        id: 'tu-bav',
        kind: 'minor',
        title: { en: 'Tu B’Av', he: 'ט״ו באב' },
        date: { en: 'Wednesday, August 18', he: 'יום רביעי, 18 באוגוסט' },
        hebrewDate: { en: '15 Av', he: 'ט״ו באב' },
        blurb: {
          en: 'Rabbinic literature calls this one of the happiest days of the year, when women danced in the vineyards. Today many see it as a celebration of love.',
          he: 'חז״ל מתארים אותו כאחד הימים השמחים בשנה, שבו יצאו בנות ירושלים לחולל בכרמים. כיום רבים חוגגים אותו כחג האהבה.',
        },
        links: [
          {
            url: '/Mishnah_Ta%27anit.4.8',
            title: { en: '“No days as joyous as Tu B’Av and Yom Kippur”', he: '״לא היו ימים טובים לישראל״' },
          },
          { url: '/Taanit.30b-31a', title: { en: 'Why Tu B’Av is a festival', he: 'מדוע ט״ו באב הוא יום טוב' } },
          {
            url: '/Judges.21.19-23',
            title: { en: 'The dancing in the vineyards of Shiloh', he: 'המחולות בכרמי שילה' },
          },
          { url: '/topics/tu-bav', title: { en: 'Tu B’Av on Sefaria', he: 'ט״ו באב בספריא' } },
        ],
      },
    ],
  },
  {
    title: { en: 'Elul', he: 'אלול' },
    year: 5787,
    dates: { en: 'Sep 3 – Oct 1, 2027', he: '3 בספטמבר – 1 באוקטובר 2027' },
    holidays: [
      {
        id: 'elul',
        kind: 'minor',
        title: { en: 'The Month of Elul', he: 'חודש אלול' },
        date: { en: 'From Friday, September 3', he: 'מיום שישי, 3 בספטמבר' },
        hebrewDate: { en: '1 Elul', he: 'א׳ באלול' },
        blurb: {
          en: 'A month of preparation for Rosh Hashanah and Yom Kippur. In many communities the shofar is blown each weekday morning.',
          he: 'חודש של הכנה לראש השנה וליום הכיפורים. בקהילות רבות תוקעים בשופר בכל בוקר של יום חול.',
        },
        links: [
          {
            url: '/Shulchan_Arukh%2C_Orach_Chayim.581.1',
            title: { en: 'A time for penitential prayers', he: 'חודש הרחמים והסליחות' },
          },
          {
            url: '/Mishnah_Rosh_Hashanah.1.1',
            title: { en: 'The new year for animal tithes', he: 'ראש השנה למעשר בהמה' },
          },
          { url: '/Psalms.27', title: { en: 'Psalm 27, recited daily', he: 'תהילים כ״ז, ״לדוד ה׳ אורי״' } },
          { url: '/topics/elul', title: { en: 'Elul on Sefaria', he: 'אלול בספריא' } },
        ],
      },
      {
        id: 'selichot',
        kind: 'minor',
        title: { en: 'Selichot Begin', he: 'תחילת הסליחות' },
        date: { en: 'Saturday night, September 25', he: 'מוצאי שבת, 25 בספטמבר' },
        hebrewDate: { en: '24 Elul', he: 'כ״ד באלול' },
        blurb: {
          en: 'Penitential prayers centered on confession and God’s thirteen attributes of mercy. Ashkenazi communities begin this week; Sephardi communities recite them throughout Elul.',
          he: 'תפילות ופיוטים שבמרכזם הווידוי וי״ג מידות הרחמים. קהילות אשכנז מתחילות לאומרם בשבוע זה, וקהילות ספרד לאורך כל חודש אלול.',
        },
        links: [
          { url: '/Exodus.34.4-9', title: { en: 'The thirteen attributes', he: 'שלוש עשרה מידות' } },
          {
            url: '/Rosh_Hashanah.17b',
            title: { en: 'Talmud: God teaches Moses to pray', he: 'תלמוד: סדר תפילה למשה' },
          },
          { url: '/Selichot_Edot_HaMizrach', title: { en: 'Selichot, Edot HaMizrach', he: 'סליחות, עדות המזרח' } },
          { url: '/topics/selichot', title: { en: 'Selichot on Sefaria', he: 'סליחות בספריא' } },
        ],
      },
    ],
  },
  {
    title: { en: 'Tishrei', he: 'תשרי' },
    year: 5788,
    dates: { en: 'Oct 2 – 31, 2027', he: '2–31 באוקטובר 2027' },
    holidays: [
      {
        id: 'rosh-hashanah',
        kind: 'major',
        title: { en: 'Rosh Hashanah', he: 'ראש השנה' },
        date: { en: 'Saturday, October 2 – Sunday, October 3', he: 'שבת, 2 באוקטובר – יום ראשון, 3 באוקטובר' },
        hebrewDate: { en: '1–2 Tishrei', he: 'א׳–ב׳ בתשרי' },
        blurb: {
          en: 'The Jewish New Year, two days spent in prayer for the coming year and marked with festive meals. This year the shofar sounds only on the second day, because the first is Shabbat.',
          he: 'ראש השנה העברית, יומיים של תפילה לשנה הבאה וסעודות חג. השנה תוקעים בשופר רק ביום השני, משום שהיום הראשון חל בשבת.',
        },
        links: [
          { url: '/Machzor_Rosh_Hashanah_Ashkenaz', title: { en: 'Machzor (Ashkenaz)', he: 'מחזור לראש השנה, אשכנז' } },
          { url: '/Genesis.21.1-34', title: { en: 'Torah: Genesis 21:1-34', he: 'תורה: בראשית כ״א:א׳-ל״ד' } },
          { url: '/Rosh_Hashanah.16b', title: { en: 'Three books are opened', he: 'שלושה ספרים נפתחים' } },
          {
            url: '/Mishneh_Torah%2C_Repentance.3.4',
            title: { en: 'Rambam: “Wake up, sleepers!”', he: 'רמב״ם: ״עורו ישנים״' },
          },
          { url: '/Horayot.12a', title: { en: 'Symbolic foods', he: 'סימנים לראש השנה' } },
          { url: '/topics/rosh-hashanah', title: { en: 'Rosh Hashanah on Sefaria', he: 'ראש השנה בספריא' } },
        ],
      },
      {
        id: 'fast-of-gedaliah',
        kind: 'fast',
        title: { en: 'Fast of Gedaliah', he: 'צום גדליה' },
        date: { en: 'Monday, October 4', he: 'יום שני, 4 באוקטובר' },
        hebrewDate: { en: '3 Tishrei', he: 'ג׳ בתשרי' },
        blurb: {
          en: 'A minor fast on the day after Rosh Hashanah. It commemorates the assassination of Gedaliah, a Judean official, which led to further exile.',
          he: 'צום קל ביום שאחרי ראש השנה, לזכר רצח גדליה בן אחיקם, שהוביל לפיזור נוסף של העם בגלות.',
        },
        links: [
          { url: '/Jeremiah.41.1-3', title: { en: 'The murder of Gedaliah', he: 'רצח גדליה בן אחיקם' } },
          { url: '/II_Kings.25.22-26', title: { en: 'The story in Kings', he: 'הסיפור בספר מלכים' } },
          {
            url: '/Rosh_Hashanah.18b',
            title: { en: 'Talmud: one of the fasts of the destruction', he: 'תלמוד: אחד מצומות החורבן' },
          },
          { url: '/topics/fast-of-gedaliah', title: { en: 'The Fast of Gedaliah on Sefaria', he: 'צום גדליה בספריא' } },
        ],
      },
      {
        id: 'shabbat-shuvah',
        kind: 'shabbat',
        title: { en: 'Shabbat Shuvah', he: 'שבת שובה' },
        date: { en: 'Saturday, October 9', he: 'שבת, 9 באוקטובר' },
        hebrewDate: { en: '8 Tishrei', he: 'ח׳ בתשרי' },
        blurb: {
          en: 'The “Shabbat of Return,” between Rosh Hashanah and Yom Kippur, named for the opening of its haftarah: “Return, O Israel.”',
          he: 'השבת שבין ראש השנה ליום הכיפורים, הנקראת על שם פתיחת ההפטרה: ״שובה ישראל״.',
        },
        links: [
          { url: '/Hosea.14.2-10', title: { en: 'Haftarah: Hosea 14:2-10', he: 'הפטרה: הושע י״ד:ב׳-י׳' } },
          { url: '/Deuteronomy.32.1-52', title: { en: 'Torah: Deuteronomy 32:1-52', he: 'תורה: דברים ל״ב:א׳-נ״ב' } },
          {
            url: '/Mishneh_Torah%2C_Repentance.2',
            title: { en: 'Rambam: what is complete repentance?', he: 'רמב״ם: איזוהי תשובה גמורה' },
          },
          {
            url: '/topics/the-ten-days-of-repentance',
            title: { en: 'The Ten Days of Repentance on Sefaria', he: 'עשרת ימי תשובה בספריא' },
          },
        ],
      },
      {
        id: 'yom-kippur',
        kind: 'major',
        title: { en: 'Yom Kippur', he: 'יום כיפור' },
        date: { en: 'Monday, October 11', he: 'יום שני, 11 באוקטובר' },
        hebrewDate: { en: '10 Tishrei', he: 'י׳ בתשרי' },
        blurb: {
          en: 'The Day of Atonement, considered by many the holiest day of the Jewish year. It is a full fast, spent in prayer for a clean slate.',
          he: 'יום הכיפורים, הנחשב בעיני רבים ליום הקדוש ביותר בשנה. יום של צום, תפילה ובקשת סליחה.',
        },
        links: [
          { url: '/Machzor_Yom_Kippur_Ashkenaz', title: { en: 'Machzor (Ashkenaz)', he: 'מחזור ליום כיפור, אשכנז' } },
          { url: '/Machzor_Yom_Kippur_Ashkenaz%2C_Kol_Nidrei', title: { en: 'Kol Nidrei', he: 'כל נדרי' } },
          { url: '/Leviticus.16.1-34', title: { en: 'Torah: Leviticus 16:1-34', he: 'תורה: ויקרא ט״ז:א׳-ל״ד' } },
          { url: '/Jonah', title: { en: 'The Book of Jonah', he: 'ספר יונה' } },
          { url: '/Mishnah_Yoma.8.9', title: { en: 'Between one person and another', he: 'עבירות שבין אדם לחברו' } },
          { url: '/topics/yom-kippur', title: { en: 'Yom Kippur on Sefaria', he: 'יום כיפור בספריא' } },
        ],
      },
      {
        id: 'sukkot',
        kind: 'major',
        title: { en: 'Sukkot', he: 'סוכות' },
        date: { en: 'Saturday, October 16 – Friday, October 22', he: 'שבת, 16 באוקטובר – יום שישי, 22 באוקטובר' },
        hebrewDate: { en: '15–21 Tishrei', he: 'ט״ו–כ״א בתשרי' },
        blurb: {
          en: 'A weeklong harvest festival. People eat, and sometimes sleep, in temporary booths that recall the transience of life and the sheltering presence of God.',
          he: 'חג האסיף, הנמשך שבוע. אוכלים, ויש גם ישנים, בסוכות ארעיות המזכירות את ארעיות החיים ואת השגחת האל.',
        },
        links: [
          {
            url: '/Leviticus.23.39-43',
            title: { en: '“You shall dwell in booths seven days”', he: '״בסוכות תשבו שבעת ימים״' },
          },
          {
            url: '/Siddur_Ashkenaz%2C_Festivals%2C_Sukkot%2C_Blessing_on_Lulav',
            title: { en: 'Blessing on the lulav', he: 'ברכת הלולב' },
          },
          {
            url: '/Siddur_Ashkenaz%2C_Festivals%2C_Sukkot%2C_Prayers_in_the_Sukkah%2C_Ushpizin',
            title: { en: 'Ushpizin', he: 'אושפיזין' },
          },
          { url: '/Sukkah.11b', title: { en: 'Clouds of glory or real huts?', he: 'ענני כבוד או סוכות ממש?' } },
          {
            url: '/Vayikra_Rabbah.30.12',
            title: { en: 'Four species, four kinds of Jews', he: 'ארבעת המינים ועם ישראל' },
          },
          { url: '/topics/sukkot', title: { en: 'Sukkot on Sefaria', he: 'סוכות בספריא' } },
        ],
      },
      {
        id: 'hoshana-rabbah',
        kind: 'minor',
        title: { en: 'Hoshana Rabbah', he: 'הושענא רבה' },
        date: { en: 'Friday, October 22', he: 'יום שישי, 22 באוקטובר' },
        hebrewDate: { en: '21 Tishrei', he: 'כ״א בתשרי' },
        blurb: {
          en: 'The seventh day of Sukkot, marked by seven processions around the synagogue, extended hoshanot prayers, and the striking of willow branches.',
          he: 'היום השביעי של סוכות. מקיפים בו את הבימה שבע פעמים, מרבים באמירת הושענות וחובטים ערבות.',
        },
        links: [
          {
            url: '/Siddur_Ashkenaz%2C_Festivals%2C_Sukkot%2C_Hosha%27anot%2C_Hosha%27ana_Rabba',
            title: { en: 'Hoshanot for the day', he: 'הושענות להושענא רבה' },
          },
          { url: '/Mishnah_Sukkah.4.5', title: { en: 'Circling the altar with willows', he: 'הקפת המזבח בערבות' } },
          { url: '/Sukkah.44a', title: { en: 'The willow: a custom of the prophets', he: 'ערבה: מנהג נביאים' } },
          { url: '/topics/hoshana-rabbah', title: { en: 'Hoshana Rabbah on Sefaria', he: 'הושענא רבה בספריא' } },
        ],
      },
      {
        id: 'shemini-atzeret',
        kind: 'major',
        title: { en: 'Shemini Atzeret', he: 'שמיני עצרת' },
        date: { en: 'Saturday, October 23', he: 'שבת, 23 באוקטובר' },
        hebrewDate: { en: '22 Tishrei', he: 'כ״ב בתשרי' },
        blurb: {
          en: 'A holiday of its own, right after Sukkot. It marks the end of the harvest and the start of the rainy season, with prayers for rain in Israel.',
          he: 'חג בפני עצמו, מיד אחרי סוכות. הוא מציין את סוף האסיף ואת תחילת עונת הגשמים, ומתפללים בו על הגשם.',
        },
        links: [
          { url: '/Ecclesiastes', title: { en: 'Kohelet (Ecclesiastes)', he: 'מגילת קהלת' } },
          {
            url: '/Siddur_Ashkenaz%2C_Festivals%2C_Prayer_for_Rain',
            title: { en: 'Tefillat Geshem, the prayer for rain', he: 'תפילת גשם' },
          },
          {
            url: '/Rashi_on_Leviticus.23.36',
            title: { en: 'Rashi: “Your parting is hard for Me”', he: 'רש״י: ״קשה עליי פרידתכם״' },
          },
          {
            url: '/Sukkah.55b',
            title: { en: 'Seventy bulls for the nations, one for Israel', he: 'שבעים פרים כנגד שבעים אומות' },
          },
          { url: '/topics/shemini-atzeret', title: { en: 'Shemini Atzeret on Sefaria', he: 'שמיני עצרת בספריא' } },
        ],
      },
      {
        id: 'simchat-torah',
        kind: 'major',
        title: { en: 'Simchat Torah', he: 'שמחת תורה' },
        date: { en: 'Sunday, October 24', he: 'יום ראשון, 24 באוקטובר' },
        hebrewDate: { en: '23 Tishrei', he: 'כ״ג בתשרי' },
        blurb: {
          en: 'A joyous festival for completing the year’s Torah readings and starting again. People sing and dance with Torah scrolls, in synagogues and even in the streets.',
          he: 'חג שמח לציון סיום מחזור הקריאה בתורה והתחלתו מחדש. שרים ורוקדים עם ספרי התורה בבתי הכנסת ואף ברחובות.',
        },
        links: [
          {
            url: '/Deuteronomy.33.1-34.12',
            title: { en: 'Torah: Deuteronomy 33:1-34:12', he: 'תורה: דברים ל״ג:א׳-ל״ד:י״ב' },
          },
          { url: '/Genesis.1.1-2.3', title: { en: 'Back to the beginning: Genesis 1', he: 'מתחילים מחדש: בראשית א׳' } },
          { url: '/Siddur_Sefard%2C_Simchat_Torah%2C_Hakafot', title: { en: 'Hakafot', he: 'הקפות' } },
          {
            url: '/Rashi_on_Genesis.1.1',
            title: { en: 'Rashi: why the Torah begins with creation', he: 'רש״י: מדוע פתחה התורה בבראשית' },
          },
          { url: '/topics/simchat-torah', title: { en: 'Simchat Torah on Sefaria', he: 'שמחת תורה בספריא' } },
        ],
      },
    ],
  },
  {
    title: { en: 'Cheshvan', he: 'חשוון' },
    year: 5788,
    dates: { en: 'Nov 1 – 30, 2027', he: '1–30 בנובמבר 2027' },
    holidays: [
      {
        id: 'sigd',
        kind: 'minor',
        title: { en: 'Sigd', he: 'סיגד' },
        date: { en: 'Monday, November 29', he: 'יום שני, 29 בנובמבר' },
        hebrewDate: { en: '29 Cheshvan', he: 'כ״ט בחשוון' },
        blurb: {
          en: 'A holiday of the Ethiopian Jewish community, fifty days after Yom Kippur. In Ethiopia, communities climbed a hilltop for prayer and public readings; today many gather in Jerusalem.',
          he: 'חג של קהילת ביתא ישראל, חמישים יום אחרי יום כיפור. באתיופיה עלו הקהילות לראש הר לתפילה ולקריאה בספרי הקודש, וכיום מתאספים רבים בירושלים.',
        },
        links: [
          { url: '/Nehemiah.8.1-3', title: { en: 'Renewing the covenant', he: 'חידוש הברית' } },
          {
            url: '/From_Sinai_to_Ethiopia%2C_Shulhan_haOrit%3B_The_Halakhah_of_Ethiopian_Jewry%2C_Then_and_Now%2C_4_Holidays_and_Festivals.23.11-16',
            title: { en: 'The meanings of Sigd', he: 'משמעויות חג הסיגד' },
          },
          { url: '/Exodus.20.1-13', title: { en: 'The covenant at Sinai', he: 'הברית בסיני' } },
          { url: '/topics/sigd', title: { en: 'Sigd on Sefaria', he: 'חג הסיגד בספריא' } },
        ],
      },
    ],
  },
  {
    title: { en: 'Kislev', he: 'כסלו' },
    year: 5788,
    dates: { en: 'Dec 1 – 30, 2027', he: '1–30 בדצמבר 2027' },
    holidays: [
      {
        id: 'chanukah',
        kind: 'major',
        title: { en: 'Chanukah', he: 'חנוכה' },
        date: {
          en: 'Friday night, December 24, 2027 – Saturday, January 1, 2028',
          he: 'יום שישי בערב, 24 בדצמבר 2027 – שבת, 1 בינואר 2028',
        },
        hebrewDate: { en: '25 Kislev – 2 Tevet', he: 'כ״ה בכסלו – ב׳ בטבת' },
        blurb: {
          en: 'The eight-day “Festival of Lights” commemorates the Jewish victory over the Seleucid Greeks in 164 BCE. Lighting candles each night recalls the miracle of the oil in the Temple.',
          he: 'חג האורים, הנמשך שמונה ימים, לזכר ניצחון היהודים על היוונים בשנת 164 לפנה״ס. מדליקים נרות בכל ערב זכר לנס פך השמן.',
        },
        links: [
          {
            url: '/Siddur_Ashkenaz%2C_Festivals%2C_Chanukah%2C_Service_for_Lighting_Chanukah_Candles',
            title: { en: 'Candle-lighting blessings and Maoz Tzur', he: 'ברכות הדלקת הנרות ומעוז צור' },
          },
          { url: '/Shabbat.21b', title: { en: '“What is Chanukah?”', he: '״מאי חנוכה?״' } },
          { url: '/The_Book_of_Maccabees_I', title: { en: 'I Maccabees', he: 'ספר מקבים א׳' } },
          {
            url: '/Mishneh_Torah%2C_Scroll_of_Esther_and_Hanukkah.3-4',
            title: { en: 'Rambam: the laws of Chanukah', he: 'רמב״ם: הלכות חנוכה' },
          },
          { url: '/Siddur_Ashkenaz%2C_Festivals%2C_Rosh_Chodesh%2C_Hallel', title: { en: 'Hallel', he: 'הלל' } },
          { url: '/topics/chanukkah', title: { en: 'Chanukah on Sefaria', he: 'חנוכה בספריא' } },
        ],
      },
    ],
  },
];

export default JEWISH_CALENDAR;
