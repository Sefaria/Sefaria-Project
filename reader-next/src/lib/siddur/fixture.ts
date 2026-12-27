import type { SiddurBooks } from "./books";

/** The siddurim as Django offers them (sefaria/helper/siddur.py SIDDUR_BOOKS), for tests and stories. */
export const SIDDUR_BOOKS: SiddurBooks = {
  nusachim: [
    {
      key: "ashkenaz",
      names: { en: "Ashkenaz", he: "אשכנז" },
      books: [
        { id: "ashkenaz-koren", title: "The Koren Shalem Siddur; Ashkenaz", nickname: { en: "Koren", he: "קורן" } },
        { id: "ashkenaz-metsuda", title: "Siddur Ashkenaz", nickname: { en: "Metsuda", he: "מצודה" } },
      ],
    },
    {
      key: "sefard",
      names: { en: "Sefard", he: "ספרד" },
      books: [
        { id: "sefard-standard", title: "Siddur Sefard", nickname: { en: "Standard", he: "רגיל" } },
        { id: "sefard-weekday-linear", title: "Weekday Siddur Sefard Linear", nickname: { en: "Weekday Linear", he: "לינארי לימות החול" } },
        { id: "sefard-shabbat-linear", title: "Shabbat Siddur Sefard Linear", nickname: { en: "Shabbat Linear", he: "לינארי לשבת" } },
      ],
    },
    {
      key: "edot",
      names: { en: "Edot HaMizrach", he: "עדות המזרח" },
      books: [{ id: "edot-hamizrach", title: "Siddur Edot HaMizrach", nickname: { en: "", he: "" }, versions: { en: "Sefaria Community Translation" } }],
    },
    {
      key: "chabad",
      names: { en: "Chabad", he: 'חב"ד' },
      books: [{ id: "chabad-weekday", title: "Weekday Siddur Chabad", nickname: { en: "", he: "" } }],
    },
  ],
};
