# Edition identity report

Source: Mongo `sefaria.texts` (11,727 version docs, `chapter` excluded via projection, read-only). Dump at scratchpad `versions.jsonl`; scripts `analyze.py`. Run date 2026-11-22.

## 1. Re-derived baseline

- version docs: 11727; distinct versionTitle: 2151; distinct (versionTitle, language): 2191
- versionTitles used by >1 index: **369** (matches 369)
- of those with identical (versionSource, license, versionNotes, language): **161** (matches 161)
- versionTitles spanning more than one language: 21. Because language is part of the edition key, the analysis below groups by (versionTitle, language): **375** multi-work groups covering 9911 version docs. Duplicated (title, versionTitle, language) triples: 0.

## 2. Which fields are edition-level vs per-work

"Varying" = number of the 375 multi-work (versionTitle, language) groups in which the raw value is not identical across works.

| field                     | decision             | groups varying | evidence                                                                             |
| ------------------------- | -------------------- | -------------- | ------------------------------------------------------------------------------------ |
| versionSource             | EDITION              | 122            | publisher/source of the edition; variation is mostly URL form or generic site names  |
| license                   | EDITION              | 105            | edition property; differences mostly "unknown" placeholder                           |
| versionNotes              | EDITION              | 100            | edition blurb; but some are per-work notes (inferred)                                |
| versionNotesInHebrew      | EDITION              | 34             | Hebrew twin of versionNotes                                                          |
| versionTitleInHebrew      | EDITION              | 73             | Hebrew name of the edition                                                           |
| shortVersionTitle         | EDITION              | 15             | edition short name                                                                   |
| shortVersionTitleInHebrew | EDITION              | 3              | only 3 docs                                                                          |
| purchaseInformationURL    | EDITION              | 23             | edition-level in principle, but Koren points per-volume URLs (class d)               |
| purchaseInformationImage  | EDITION              | 35             | same as URL                                                                          |
| digitizedBySefaria        | EDITION              | 36             | edition-level flag, set on only part of the works                                    |
| heversionSource           | EDITION              | 2              | 63 docs only                                                                         |
| actualLanguage            | EDITION              | 1              | language of the edition text; differing value = different edition                    |
| direction                 | EDITION              | 0              | derived from language                                                                |
| languageFamilyName        | EDITION              | 1              | derived from language                                                                |
| status                    | PER-WORK             | 90             | editorial lock on that one text                                                      |
| priority                  | PER-WORK             | 86             | ordering of versions within one book (differs per book by design)                    |
| isPrimary                 | PER-WORK             | 14             | is this the primary version OF THAT BOOK                                             |
| isSource                  | PER-WORK             | 12             | is this the source-language version of that book (Mishnah Yomit: 63 true / 64 false) |
| hasManuallyWrappedRefs    | PER-WORK             | 1              | processing flag on 39 docs                                                           |
| method                    | PER-WORK             | 2              | 8 docs, import method                                                                |
| title                     | PER-WORK (the index) | -              | key to the book                                                                      |
| chapter                   | PER-WORK (the text)  | -              | excluded                                                                             |

Decision rule: a field is per-work if it is a property of the book-version link (which version is primary/source/locked, its priority) rather than a property of the printed/online edition.

## 3. Classification method

For every multi-work (versionTitle, language) group and every edition-level field whose raw values differ:

- (a) after normalization (HTML-unescape, NFKC, casefold, collapse whitespace, strip; for URLs also drop scheme, `www.`, trailing slash; null/missing/empty/false equal) all values are equal
- (b) exactly one real value remains plus blanks (`null`, missing, `""`, and for license the placeholder `"unknown"`, for digitizedBySefaria `false`)
- (c) several values that merge into one cluster at Levenshtein distance <= max(2, 10% of length) and similarity >= 0.88
- else, in this order: versionNotes(+Hebrew) with different texts = (d, inferred: notes are work-specific); purchase/heversion URLs on the same host = (d); actualLanguage/direction differing = (e); dominant-plus-outliers (top cluster >=90% of non-blank values and <=max(3, 10%) other works) = (c, sub-type c-outlier: the minority values are unrelated junk such as j, a url, a sefaria.org placeholder or a different site; reported inside class c but flagged in the reason column); then versionSource with several hosts and no dominant value = (e), same host = (d); other URLs on different hosts = (f); everything else (license, Hebrew title, short title, digitized flag) = (f). License synonyms PD/Public Domain are normalized as equal.

The (d)/(e)/(f) assignments for notes, license and Hebrew title are heuristics, not measured truth; the CSV `reason` column states why each row got its class.

## 4. Totals (rows = group x field with differing raw values)

| field                     | a      | b       | c      | d      | e      | f      | total   |
| ------------------------- | ------ | ------- | ------ | ------ | ------ | ------ | ------- |
| versionSource             | 16     | 3       | 30     | 41     | 32     | 0      | 122     |
| license                   | 7      | 80      | 4      | 0      | 0      | 14     | 105     |
| versionNotes              | 65     | 23      | 4      | 8      | 0      | 0      | 100     |
| versionNotesInHebrew      | 3      | 26      | 2      | 3      | 0      | 0      | 34      |
| versionTitleInHebrew      | 3      | 48      | 12     | 0      | 0      | 10     | 73      |
| shortVersionTitle         | 0      | 13      | 2      | 0      | 0      | 0      | 15      |
| shortVersionTitleInHebrew | 0      | 3       | 0      | 0      | 0      | 0      | 3       |
| purchaseInformationURL    | 0      | 11      | 2      | 7      | 0      | 3      | 23      |
| purchaseInformationImage  | 0      | 10      | 2      | 19     | 0      | 4      | 35      |
| digitizedBySefaria        | 2      | 34      | 0      | 0      | 0      | 0      | 36      |
| heversionSource           | 0      | 2       | 0      | 0      | 0      | 0      | 2       |
| actualLanguage            | 0      | 0       | 0      | 0      | 1      | 0      | 1       |
| direction                 | 0      | 0       | 0      | 0      | 0      | 0      | 0       |
| languageFamilyName        | 0      | 0       | 0      | 0      | 1      | 0      | 1       |
| **ALL**                   | **96** | **253** | **58** | **78** | **34** | **31** | **550** |

Per group, worst class over all fields (a group counts once; ordering e > f > d > c > b > a):

| class                           | groups |
| ------------------------------- | ------ |
| e different editions, same name | 33     |
| f unclear                       | 24     |
| d per-work (legit)              | 50     |
| c dominant + near-duplicate     | 34     |
| b dominant + missing/blank      | 68     |
| a trivial formatting            | 25     |
| no difference at all            | 141    |

Groups where every differing field is only (a)/(b)/(c), i.e. fully auto-mergeable: **127**; plus 141 already identical = **268** of 375.

Of the 58 class (c) rows, 29 are c-outlier (unrelated minority values) and 29 are true near-duplicates/typos.

## 5. Estimated EDITION rows

- distinct (versionTitle, language) keys over the whole collection: **2191** (single-work keys 1816 + multi-work keys 375)
- groups containing a class (e) conflict (split candidates): 33
- extra edition rows if every (e) cluster is split (each distinct host/actualLanguage): +78 -> **2269**
- extra if only clusters with >=2 works are split (singleton outliers folded into the main edition): +11 -> **2202**
- reverse merges (section 6) would subtract up to 46 (exact-normalization collisions only) -> roughly **2156 to 2223**

Note: many (e) groups are generic site labels ("Wikisource", "Daat", "VBM Torah", "Wikitext", "Sefaria Community Translation") where the versionTitle is not a real edition name at all; splitting by host is a stop-gap and these probably deserve a human decision (they sort first in the CSV). Estimate is inferred from the heuristic, not measured.

## 6. Reverse problem: versionTitles that differ only trivially

- (versionTitle, language) keys that collide after normalization (NFKC, casefold, unescape, punctuation/whitespace collapsed): **39** keys, absorbing 46 extra raw titles.
- pairs of different normalized titles within edit distance <=2 (len>=8, same language; candidates for human review, NOT auto): **42**

Top collision examples (raw variants with number of works):

- he: `Vilna Edition` (784) | `Vilna edition` (30) | `Vilna Edition ` (1)
- he: `On Your Way` (279) | `On Your Way ` (2)
- he: `Torat Emet 363` (150) | `Torat Emet 363 ` (1)
- he: `Torat Emet` (4) | `Torat-Emet` (124)
- en: `Bartenura on Mishnah, trans. by Rabbi Robert Alpert, 2020` (1) | `Bartenura on Mishnah, trans. by Rabbi Robert Alpert, 2020` (56)
- en: `[fr]` (52) | `[fr[` (1)
- he: `Mechon Mamre` (2) | `Mechon-Mamre` (39)
- he: `Sefaria Vocalized Edition` (3) | `Sefaria vocalized edition` (26)
- he: `Wikisource` (22) | `wikisource` (1)
- he: `Shulhan Arukh, Hoshen ha-Mishpat, Lemberg, 1898` (8) | `Shulhan Arukh, Hoshen ha-Mishpat; Lemberg, 1898` (7)
- he: `Ashlei Ravrevei: Shulchan Aruch Yoreh Deah, Lemberg, 1888` (14) | `Ashlei Ravrevei, Shulchan Aruch Yoreh Deah, Lemberg, 1888` (1)
- he: `Midrash Rabbah with Etz Yosef, Warsaw, 1867` (5) | `Midrash Rabbah, with Etz Yosef, Warsaw, 1867` (5)
- he: `On Your Way -- new` (2) | `On Your Way - new` (2) | `On Your Way New` (2) | `On Your Way new` (1)
- en: `google translate` (1) | `Google Translate` (4) | `Google translate ` (1) | `Google translate` (1)
- en: `Contemporary halakhic problems, by J. David Bleich, 1977-2005` (4) | `Contemporary halakhic problems; by J. David Bleich, 1977-2005` (2)

Top near-duplicate (edit distance <=2) examples:

- he: `On Your Way` (281) ~ `OnYourWay` (1)
- he: `Torat Emet` (128) ~ `ToratEmet` (138)
- en: `YU Torah miTzion Beit Midrash` (40) ~ `YU Torah miTzion Beit Midras` (2)
- en: `Eighteen Treatises from the Mishna` (13) ~ `Eighteen Treatises from the Mishnah` (2)
- he: `Maginei Eretz: Shulchan Aruch Orach Chaim, Lemberg, 1893` (14) ~ `Maginei Eretz: Shulchan Aruch Orach Chayim, Lemberg, 1893` (1)
- en: `Rabbi Mark Greenspan` (12) ~ `Rabbi Mark B Greenspan` (1)
- en: `Sefaria Community Translation [pt]` (4) ~ `Sefaria Community Translation [es]` (4)
- en: `Sefaria Community Translation [pt]` (4) ~ `Sefaria Community Translation [fr]` (4)
- en: `Sefaria Community Translation [es]` (4) ~ `Sefaria Community Translation [fr]` (4)
- en: `Sefaria Community Translation [pt]` (4) ~ `Sefaria Community Translation [fi]` (3)
- en: `Sefaria Community Translation [fi]` (3) ~ `Sefaria Community Translation [es]` (4)
- en: `Sefaria Community Translation [fi]` (3) ~ `Sefaria Community Translation [fr]` (4)
- en: `Sifra by Rabbi Shraga Silverstein` (2) ~ `Sifrei by Rabbi Shraga Silverstein` (2)
- he: `Malbim on Joel--Wikisource` (2) ~ `Malbim on Job -- Wikisource` (2)
- en: `Tosafot Yom Tov Introduction to the Mishnah, trans. Moshe Hollender ` (1) ~ `Tosafot Yom Tov Introduction to the Mishnah, trans. Moshe Holender ` (1)

## 7. Examples per class (5 each, largest groups first)

### Class (a) trivial formatting

- **Friedberg Edition** [he] field `versionNotes`, 1435 works: {"<missing>": 1434, "<empty>": 1} (proposed: ``)
- **Friedberg Edition** [he] field `versionSource`, 1435 works: {"https://fjms.genizah.org/": 437, "https://fjms.genizah.org": 998} (proposed: `https://fjms.genizah.org`)
- **Sefaria Community Translation** [en] field `versionNotes`, 1374 works: {"<missing>": 1366, "<empty>": 8} (proposed: ``)
- **Sefaria Community Translation** [en] field `versionSource`, 1374 works: {"https://www.sefaria.org": 1373, "http://sefaria.org": 1} (proposed: `https://www.sefaria.org`)
- **Mishnah, ed. Romm, Vilna 1913** [he] field `versionNotes`, 311 works: {"<missing>": 310, "<empty>": 1} (proposed: ``)

### Class (b) dominant + missing/blank

- **Friedberg Edition** [he] field `license`, 1435 works: {"Public Domain": 1386, "unknown": 49} (proposed: `Public Domain`)
- **Friedberg Edition** [he] field `versionTitleInHebrew`, 1435 works: {"<missing>": 119, "מהדורת פרידברג": 1316} (proposed: `מהדורת פרידברג`)
- **Sefaria Community Translation** [en] field `license`, 1374 works: {"CC0": 1328, "unknown": 2, "<missing>": 44} (proposed: `CC0`)
- **Vilna Edition** [he] field `digitizedBySefaria`, 784 works: {"<missing>": 615, "True": 169} (proposed: `True`)
- **Mishnah, ed. Romm, Vilna 1913** [he] field `heversionSource`, 311 works: {"http://primo.nli.org.il/primo_library/libweb/action/dlDisplay.do?vid=NLI&docId=NNL_ALEPH00174173": 62, "<missing>": 249} (proposed: `http://primo.nli.org.il/primo_library/libweb/action/dlDisplay.do?vid=NLI&docId=N…[96 chars]`)

### Class (c) dominant + near-duplicate

- **Sefaria Community Translation** [en] field `versionTitleInHebrew`, 1374 works: {"תרגום קהילת ספריא": 537, "תרגום קהילת ספאריה": 6, "<missing>": 831} (proposed: `תרגום קהילת ספריא`)
- **Vilna Edition** [he] field `license`, 784 works: {"Public Domain": 734, "CC-BY-SA": 2, "unknown": 46, "<missing>": 2} (proposed: `Public Domain`)
- **Vilna Edition** [he] field `versionSource`, 784 works: {"https://www.nli.org.il/he/books/NNL_ALEPH001300957": 562, "https://he.wikisource.org/wiki/%D7%AA%D7%9C%D7%9E%D7%95%D7%93_%D7%91%D7%91%D7%9C%D7%99": 3, "http://he.wikisource.org/wiki/%D7%AA%D7%9C%D7%9E%D7%95%D7%93_%D7%91%D7%91%D7%9C%D7%99": 2, "https://www.nli.org.il/he/books/NNL_ALEPH002182132": 1, "https://he.wikisource.org/wiki/תלמוד_בבלי": 8, …[537 chars] (proposed: `https://www.nli.org.il/he/books/NNL_ALEPH001300957`)
- **On Your Way** [he] field `versionSource`, 279 works: {"http://tora.ws": 1, "http://mobile.tora.ws/": 277, "http://mobile.tora.ws": 1} (proposed: `http://mobile.tora.ws/`)
- **ToratEmet** [he] field `versionSource`, 138 works: {"http://www.toratemetfreeware.com/online/d_root__035_mshnh_torh_lhrmbm.html": 135, "http://www.toratemetfreeware.com/online/f_01313.html": 3} (proposed: `http://www.toratemetfreeware.com/online/d_root__035_mshnh_torh_lhrmbm.html`)

### Class (d) per-work (legit)

- **Vilna Edition** [he] field `versionNotes`, 784 works: {"<missing>": 724, "Rashi's commentary on Makkot ends of daf 24a. The remainder is written by Rabbeinu Gershom.": 2, "Although printed in the Vilna edition without attribution, The commentary on Tamid has been identified as having been written by Rabbi Baruch bar Rabbi Yitzchak (the author of the Sefer ha-Terumah).": 1, "Rashi's commentary on Bava …[804 chars] (proposed: ``)
- **Vilna Edition** [he] field `versionNotesInHebrew`, 784 works: {"<missing>": 733, "פירוש רש\"י על מכות מסתיים בדף כד ע\"א. שאר הפירוש נכתב על ידי רבנו גרשום.": 2, "במהדורת וילנא נדפס פירוש זה ללא ייחוס. משוער כי מחבר הפירוש הינו רבינו ברוך בן יצחק (מחבר ספר התרומה).": 1, "פירוש רש\"י על בבא בתרא מסתיימ בדף כ\"ט. משם ועד סוף המסכת פירש נכדו רשב\"ם": 2, "\n<!--\nשים לב: התבנית הזאת דורשת התאמה לקובץ index של הספ…[521 chars] (proposed: ``)
- **Wikisource Mishneh Torah** [he] field `versionSource`, 88 works: {"http://he.wikisource.org/wiki/%D7%A8%D7%9E%D7%91%22%D7%9D_%D7%94%D7%9C%D7%9B%D7%95%D7%AA_%D7%9E%D7%92%D7%99%D7%9C%D7%94_%D7%95%D7%97%D7%A0%D7%95%D7%9B%D7%94_%D7%93": 1, "http://he.wikisource.org/wiki/%D7%A8%D7%9E%D7%91%22%D7%9D_%D7%94%D7%9C%D7%9B%D7%95%D7%AA_%D7%A9%D7%91%D7%AA_%D7%90": 3, "http://he.wikisource.org/wiki/%D7%A8%D7%9E%D7%91%22%D7%9D…[2250 chars] (proposed: ``)
- **William Davidson Edition - English** [en] field `purchaseInformationImage`, 77 works: {"https://storage.googleapis.com/sefaria-physical-editions/4fc4b6d5b144eb3915d250d743eaf2e8.png": 1, "https://storage.googleapis.com/sefaria-physical-editions/43fcfa67d367a7ce4468ca956ecd954f.png": 1, "https://storage.googleapis.com/sefaria-physical-editions/ed7bc7fa1b4f0c41c93323bf717843e2.png": 1, "https://storage.googleapis.com/sefaria-physical-…[3717 chars] (proposed: ``)
- **William Davidson Edition - English** [en] field `purchaseInformationURL`, 77 works: {"https://korenpub.com/collections/the-noe-edition-koren-talmud-bavli-1/products/copy-of-vol-1-berakhot-1": 1, "https://korenpub.com/collections/the-noe-edition-koren-talmud-bavli-1/products/vol-2-shabbat-1": 1, "https://korenpub.com/collections/the-noe-edition-koren-talmud-bavli-1/products/vol-4-eiruvin-1": 1, "https://korenpub.com/collections/the…[3123 chars] (proposed: ``)

### Class (e) different editions, same name

- **Publicado em 5784, Saymon Pires da Silva [pt]** [en] field `versionSource`, 140 works: {"Mishneh Torah, Transmission of the Oral Law": 1, "Mishneh Torah, Positive Mitzvot": 1, "Chavruta Chats Traduções": 106, "Mishneh Torah, Negative Mitzvot": 1, "Mishneh Torah, Overview of Mishneh Torah Contents : Chapter 14": 1, "Mishneh Torah, Foundations of the Torah : Chapter 10": 1, "Mishneh Torah, Human Dispositions : Chapter 7": 1, "Mishneh T…[1518 chars] (proposed: `Chavruta Chats Traduções`)
- **Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de]** [en] field `versionSource`, 128 works: {"https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI": 76, "https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung": 51, "https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung/": 1} (proposed: `https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI`)
- **[fr]** [en] field `versionSource`, 52 works: {"j": 1, "v": 4, "http://.": 1, "fr": 38, "r": 1, "f": 5, "vfr": 1, "sefaria": 1} (proposed: `fr`)
- **William Davidson Edition - Hebrew** [he] field `versionSource`, 40 works: {"https://korenpub.co.il/collections/koren-talmud-bavli-1": 25, "https://www.korenpub.com/koren_en_usd/koren/talmud/the-koren-talmud-bavli.html": 13, "https://korenpub.co.il/products/vol-8-shekalim": 1, "'https://korenpub.com/collections/the-noe-edition-koren-talmud-bavli-1'": 1} (proposed: `https://korenpub.co.il/collections/koren-talmud-bavli-1`)
- **William Davidson Edition - Aramaic** [he] field `versionSource`, 37 works: {"https://www.korenpub.com/koren_en_usd/koren/talmud/koren-talmud-bavli-no/mskt-brkvt.html": 1, "https://www.korenpub.com/koren_en_usd/koren/talmud/koren-talmud-bavli-no/mskt-wbt-hlq-a.html": 1, "https://www.korenpub.com/koren_en_usd/koren/talmud/koren-talmud-bavli-no/mskt-eirvbin-hlq-a.html": 1, "https://www.korenpub.com/koren_en_usd/koren/talmud/…[477 chars] (proposed: `https://korenpub.co.il/collections/the-noe-edition-koren-talmud-bavli-1`)

### Class (f) unclear

- **Vilna Edition** [he] field `versionTitleInHebrew`, 784 works: {"מהדורת וילנא": 290, "דפוס ווילנא": 4, "דפוס וילנא": 4, "<missing>": 371, "מהדורת ווילנא": 5, " ווילנא, האלמנה והאחים ראם, תר\"מ-תרמ\"ו ": 1, "משניות דפוס ראם, ווילנא תרס\"ח": 63, "דפוס האלמנה והאחים ראם": 10, "דפוס וילנא ראם": 36} (proposed: `מהדורת וילנא`)
- **Talmud Bavli, Vilna 1883 ed.** [he] field `versionTitleInHebrew`, 64 works: {"תלמוד בבלי, מהדורת וילנא, 1883": 53, "תלמוד בבלי, וילנא תרמ\"ג": 9, "ווילנא, האלמנה והאחים ראם, תר\"מ-תרמ\"ו ": 2} (proposed: `תלמוד בבלי, מהדורת וילנא, 1883`)
- **Midrash Rabbah, Vilna, 1878** [he] field `versionTitleInHebrew`, 54 works: {"ווילנא, האלמנה והאחים ראם, תרל\"ח": 34, "מדרש רבה, וילנא, תרל\"ח": 10, "<missing>": 10} (proposed: `ווילנא, האלמנה והאחים ראם, תרל"ח`)
- **Yehoyesh's Yiddish Tanakh Translation [yi]** [he] field `license`, 39 works: {"CC0": 13, "Public Domain": 26} (proposed: `Public Domain`)
- **Senlake edition 2019 based on Ben Yehoyada, Jerusalem, 1897** [he] field `license`, 34 works: {"CC0": 9, "Public Domain": 25} (proposed: `Public Domain`)

## 8. Files

- `edition_identity_review.csv`: one row per (versionTitle, language, field) with differing raw values, sorted e, f, c, d, b, a then n_works desc. Extra columns dominant_share and reason appended.
