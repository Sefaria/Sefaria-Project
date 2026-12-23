# Tosefta duplicates (Vilna vs Lieberman)

## Pair discovery (measured)

Matching: all indexes titled `Tosefta <X> (Lieberman)` (category `Lieberman Edition`) matched to a `Vilna Edition` index by normalising the title (lowercase, strip non-letters, "Ta'anit"->"Taanit"). **33 Lieberman indexes, 33 matches, 0 unmatched.** Only Lieberman-edition Tosefta tractates exist as the second edition: 33 of Vilna's tractates (Zeraim 11 incl. Maasrot..Bikkurim; Moed 11; Nashim 7; Nezikin 3) have a twin; Kodashim, Tahorot, Avodah Zarah, Eduyot, Horayot, Makkot, Sanhedrin, Shevuot and the three Kelim have none. Edge case: Vilna title is `Tosefta Ta'anit`, Lieberman is `Tosefta Taanit (Lieberman)`. Lieberman indexes have schema `Chapter/Halakhah`, Vilna `Chapter/Tosefta`; both depth 2.
Versions: Vilna He = "Tosefta B'rachot"-style versions (one Hebrew); Lieberman He = "The Tosefta according to codex Vienna. Third Augmented Edition, JTS 2001".

## Links between the pairs (measured) - THE PLAN'S PREMISE DOES NOT HOLD LOCALLY

Method: for every Vilna segment queried `expandedRefs0/1` and kept links whose other end is the Lieberman twin (also cross-checked from the Lieberman side for all 33 tractates).

- Total Vilna segments 2,631; Lieberman 3,566.
- **Links between a pair: 159 in total over 33 pairs; 9 pairs have none at all.** Per pair 0-18 links.
- Types seen: `type=related, generated_by="masoret hatoseta", auto=True` (about 147) plus about 12 manual links (`type=""`, `generated_by=None`, `auto=False`). **No break-comparison / alignment-script link type exists in this DB.**
- Coverage: 142 of 2,631 Vilna segments (5.4%) and 145 of 3,566 Lieberman segments (4.1%) have at least one link. Per pair covered share is 0-17%; most are < 10%.
- Shape (connected components of the link graph): overwhelmingly 1:1, a few 1:many, many:1, many:many. No range refs (0 range links).
- These links are NOT a segment mapping. The Masoret HaTosefta links are parallel-passage cross references and often point to a different place (e.g. Berakhot Lieb 1:4 <-> Vilna 5:2; Lieb 3:26 <-> Vilna 5:15 and 5:22; Lieb 5:2 <-> Vilna 1:6), so mapping order is not preserved (inversions found in e.g. Ta'anit); median text similarity of linked components is 0.12-0.73 (poor). Only the ~12 manual links (e.g. Berakhot Lieb 1:10<->V 1:12, 1:11<->1:13, 3:10<->3:14, 6:8<->6:13, 6:9<->6:14) are real alignments.
- Measured at local DB only. If production has the break-comparison links (generated_by something else), this local copy does not contain them; check prod before relying on this.

Per pair table (segment counts, link counts/coverage from the measurement above; similarity from the text comparison below):

| Vilna title           | Lieberman title                   | segs V | segs L | links | covered V | covered L | whole-text sim % | chapters V/L | L segs w/ >=90% match in V |
| --------------------- | --------------------------------- | ------ | ------ | ----- | --------- | --------- | ---------------- | ------------ | -------------------------- |
| Tosefta Bava Batra    | Tosefta Bava Batra (Lieberman)    | 73     | 174    | 2     | 2         | 2         | 95.0             | 11/11        | 16/174                     |
| Tosefta Bava Kamma    | Tosefta Bava Kamma (Lieberman)    | 100    | 218    | 13    | 11        | 12        | 95.1             | 11/11        | 18/218                     |
| Tosefta Bava Metzia   | Tosefta Bava Metzia (Lieberman)   | 118    | 285    | 3     | 3         | 3         | 94.9             | 11/11        | 25/285                     |
| Tosefta Beitzah       | Tosefta Beitzah (Lieberman)       | 54     | 74     | 0     | 0         | 0         | 92.9             | 4/4          | 20/74                      |
| Tosefta Berakhot      | Tosefta Berakhot (Lieberman)      | 151    | 140    | 10    | 10        | 9         | 85.5             | 7/6          | 44/140                     |
| Tosefta Bikkurim      | Tosefta Bikkurim (Lieberman)      | 22     | 23     | 1     | 1         | 1         | 93.8             | 2/2          | 8/23                       |
| Tosefta Chagigah      | Tosefta Chagigah (Lieberman)      | 31     | 57     | 0     | 0         | 0         | 94.7             | 3/3          | 11/57                      |
| Tosefta Challah       | Tosefta Challah (Lieberman)       | 22     | 24     | 0     | 0         | 0         | 94.0             | 2/2          | 8/24                       |
| Tosefta Demai         | Tosefta Demai (Lieberman)         | 151    | 180    | 10    | 10        | 9         | 92.7             | 8/8          | 61/180                     |
| Tosefta Eruvin        | Tosefta Eruvin (Lieberman)        | 117    | 159    | 15    | 13        | 14        | 94.4             | 8/8          | 52/159                     |
| Tosefta Gittin        | Tosefta Gittin (Lieberman)        | 89     | 83     | 3     | 3         | 3         | 92.7             | 7/7          | 20/83                      |
| Tosefta Ketubot       | Tosefta Ketubot (Lieberman)       | 125    | 100    | 7     | 7         | 6         | 93.9             | 12/12        | 32/100                     |
| Tosefta Kiddushin     | Tosefta Kiddushin (Lieberman)     | 58     | 73     | 4     | 3         | 4         | 91.7             | 5/5          | 13/73                      |
| Tosefta Kilayim       | Tosefta Kilayim (Lieberman)       | 70     | 92     | 2     | 2         | 1         | 94.9             | 5/5          | 25/92                      |
| Tosefta Maaser Sheni  | Tosefta Maaser Sheni (Lieberman)  | 89     | 100    | 9     | 9         | 9         | 93.0             | 5/5          | 27/100                     |
| Tosefta Maasrot       | Tosefta Maasrot (Lieberman)       | 54     | 49     | 0     | 0         | 0         | 94.4             | 3/3          | 18/49                      |
| Tosefta Megillah      | Tosefta Megillah (Lieberman)      | 46     | 80     | 0     | 0         | 0         | 92.8             | 3/3          | 11/80                      |
| Tosefta Moed Katan    | Tosefta Moed Katan (Lieberman)    | 17     | 29     | 0     | 0         | 0         | 94.5             | 2/2          | 6/29                       |
| Tosefta Nazir         | Tosefta Nazir (Lieberman)         | 50     | 61     | 6     | 5         | 6         | 92.8             | 6/6          | 7/61                       |
| Tosefta Nedarim       | Tosefta Nedarim (Lieberman)       | 59     | 53     | 1     | 1         | 1         | 93.9             | 7/7          | 13/53                      |
| Tosefta Orlah         | Tosefta Orlah (Lieberman)         | 8      | 8      | 0     | 0         | 0         | 94.4             | 1/1          | 8/8                        |
| Tosefta Peah          | Tosefta Peah (Lieberman)          | 80     | 71     | 6     | 6         | 5         | 92.8             | 4/4          | 46/71                      |
| Tosefta Pesachim      | Tosefta Pesachim (Lieberman)      | 110    | 167    | 10    | 10        | 10        | 94.1             | 10/10        | 42/167                     |
| Tosefta Rosh Hashanah | Tosefta Rosh Hashanah (Lieberman) | 31     | 36     | 0     | 0         | 0         | 92.3             | 2/2          | 19/36                      |
| Tosefta Shabbat       | Tosefta Shabbat (Lieberman)       | 233    | 349    | 9     | 9         | 9         | 93.3             | 18/17        | 9/349                      |
| Tosefta Shekalim      | Tosefta Shekalim (Lieberman)      | 43     | 57     | 1     | 1         | 1         | 95.9             | 3/3          | 25/57                      |
| Tosefta Sheviit       | Tosefta Sheviit (Lieberman)       | 120    | 157    | 8     | 7         | 8         | 94.2             | 8/8          | 40/157                     |
| Tosefta Sotah         | Tosefta Sotah (Lieberman)         | 101    | 193    | 2     | 2         | 2         | 91.7             | 15/15        | 15/193                     |
| Tosefta Sukkah        | Tosefta Sukkah (Lieberman)        | 42     | 68     | 0     | 0         | 0         | 93.2             | 4/4          | 13/68                      |
| Tosefta Ta'anit       | Tosefta Taanit (Lieberman)        | 35     | 44     | 3     | 2         | 3         | 91.7             | 3/3          | 13/44                      |
| Tosefta Terumot       | Tosefta Terumot (Lieberman)       | 168    | 172    | 15    | 10        | 13        | 94.4             | 10/10        | 83/172                     |
| Tosefta Yevamot       | Tosefta Yevamot (Lieberman)       | 103    | 114    | 18    | 14        | 13        | 94.1             | 14/14        | 20/114                     |
| Tosefta Yoma          | Tosefta Yoma (Lieberman)          | 61     | 76     | 1     | 1         | 1         | 92.4             | 4/4          | 22/76                      |

## Are the texts near-identical? (measured on Hebrew, HTML + nikud + punctuation stripped)

- Whole-tractate character similarity (rapidfuzz ratio) between the two Hebrew versions: min 85.5, max 95.9, mean 93.4%. So they are the same work with roughly 5-7% textual variance (different manuscript base: Vilna printed vs Vienna codex), not the same text.
- Chapter counts equal in 31/33; differ in **Berakhot (Vilna 7, Lieberman 6; whole sim 85.5)** and **Shabbat (18 vs 17)**, i.e. chapter boundaries also shift there, so same-chapter pairing breaks (Shabbat per-chapter median 43.9).
- Segment level: only about 22% of Lieberman segments (790/3,566) have a Vilna segment with >=90% similarity in the same chapter, and about 30% of Vilna segments (791/2,614). The other segments are splits/merges or divergent wording. So one side's segments are **not** expressible as plain concatenations/splits of the other's: boundaries differ and 5-7% of the characters differ, so exact concatenation (text equality) holds essentially never.

## Other candidate pairs (searched)

Titles with a parenthesised suffix: 50 indexes (33 Lieberman + 17 others). Of the 17, these 11 share a base title with a sibling (also checked by primary Hebrew title, which finds the same 9 groups). None is a "same text, two divisions" case by evidence collected; most are different editions/translations/abridgements/different works with the same name:

| A                                                                                                                                                                                                                                                                                   | B                             | segments A / B (best version) | links between (measured where possible)                                                 |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------- | ----------------------------- | --------------------------------------------------------------------------------------- |
| Ruth Rabbah                                                                                                                                                                                                                                                                         | Ruth Rabbah (Lerner)          | 88 / 212                      | not measured (A is complex schema) - plausible same-work, different division (inferred) |
| The Book of Maccabees I                                                                                                                                                                                                                                                             | ... (Kahana Translation)      | 954 / 923                     | 0 links between                                                                         |
| Ein Yaakov                                                                                                                                                                                                                                                                          | Ein Yaakov (Glick Edition)    | 3192 / 2013                   | not measured (complex schema)                                                           |
| Teshuvot HaGeonim                                                                                                                                                                                                                                                                   | (Harkavy) / (Shaarei Teshuva) | 119 / 738 / 706               | 0                                                                                       |
| Duties of the Heart                                                                                                                                                                                                                                                                 | (abridged)                    | 2328 / 240                    | not measured; abridgement (inferred)                                                    |
| Sefer HaYashar                                                                                                                                                                                                                                                                      | (midrash)                     | 311 / 308                     | not measured; different works (musar vs midrash) (inferred)                             |
| Aderet Eliyahu                                                                                                                                                                                                                                                                      | (Rabbi Yosef Chaim)           | 3540 / 1282                   | not measured; different works (inferred)                                                |
| Gan Naul                                                                                                                                                                                                                                                                            | (Abulafia)                    | 1464 / 171                    | not measured; different works (inferred)                                                |
| Darkhei Moshe                                                                                                                                                                                                                                                                       | (Amiel)                       | 1828 / 6488                   | not measured; different works (inferred)                                                |
| "Densely linked by an auto mapping type" scan: a global distinct(type, generated_by) over the 5.07M-doc links collection could not complete (mongod saturated), so this part is **not measured**. The only linking evidence found is above. Consider running it once on a quiet DB. |

## Verdict

- **Not mergeable mechanically from the links alone**: the links that exist between the pairs are sparse (159 links, about 5% coverage, 9 pairs zero), are mostly cross-reference-type `masoret hatoseta` links rather than boundary mappings, and are not order-preserving. About **95% of segments on each side have no link** and would need another source of mapping.
- A different route is plausible: monotone text alignment (whole-text similarity 92-96% for 31 pairs). That would give a mapping for most segments automatically, but it must be validated; 2 tractates (Berakhot, Shabbat) have a different chapter count and need chapter-level handling, and 5-7% textual variance means segments cannot be treated as exact concatenations (inferred - alignment itself was not built or validated).
- Fraction needing manual work if links are the only source: about 95% (measured). With text alignment: unknown, my estimate (inferred) is that most segments would align automatically but chapter-shifted tractates and low-similarity segments (about 4-5% of segments sit in chapters at < 90% similarity) need review.
