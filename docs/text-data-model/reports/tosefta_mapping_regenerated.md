# Tosefta: regenerated Lieberman -> Vilna segment mapping

Script: `scripts/relational_text_model/tosefta_mapping.py` (read-only: only reads Version docs from Mongo; no saves, no links).
Outputs: `tosefta_mapping_regenerated.csv` (3,566 rows, one per Lieberman segment) and `tosefta_mapping_chapters.csv` (216 rows, the chapter correspondence found for each Lieberman chapter).

## Method

1. **Pairs** are enumerated from the library: the 33 non-commentary indexes in category `Tosefta / Lieberman Edition` ("Tosefta X (Lieberman)"), each matched to the `Tosefta / Vilna Edition` index of the same name after stripping punctuation ("Taanit" vs "Ta'anit" is the only title that differs). All 33 matched.
2. **Text**: the primary Hebrew version of each index (`isPrimary`, read from `Version.chapter`). Lieberman side is always "The Tosefta according to to codex Vienna. Third Augmented Edition, JTS 2001". The "Vilna" side is _not_ one source: about half of the tractates have "Tosefta <name> - Machon Mamre" as primary Hebrew version and the rest have a version titled just "Tosefta <name>" (or similar, e.g. Berakhot "Tosefta B'rachot"); the full list is at the end. This matters for interpreting the quality numbers.
3. **Normalisation** (both sides, before diffing and scoring): HTML tags and entities, nikud and cantillation, punctuation (all non letter/digit chars, maqaf), the two marker characters, whitespace collapsed; plus Lieberman's inline Erfurt chapter marks ("פ ג בכי ע", 19 occurrences) are removed. Left in, these marks pulled the start of the mapped Vilna range one segment too early. Empty segments are kept as rows (status `empty_segment`) but there were none.
4. **Chapter correspondence is data driven** (replaces the hard-coded Shabbat case): for every Lieberman chapter, character 6-gram containment is computed against every Vilna chapter (share of the Lieberman chapter's n-grams found in the Vilna chapter, and vice versa). The best Vilna chapter is taken, and the window is extended contiguously to neighbours that pass either threshold (>=0.15 of the Lieberman chapter, or >=0.30 of the Vilna chapter). No overlap above 0.10 means "no corresponding chapter" (status `unmapped`, never happened). One chapter <-> several chapters, and chapters whose halves belong to two chapters, are handled by the same rule. Result: in 32 of 33 tractates the numbering is identical (Lieberman n = Vilna n). Only Shabbat differs: L2 = V2-3, L3..L17 = V4..V18 (18 Vilna chapters vs 17), exactly what the owner hard-coded, found automatically.
5. **Alignment**: `CompareBreaks(lieberman_segments, vilna_window_segments).create_mapping()`, unchanged apart from the raw-string regex and a 5s diff timeout (owner used the 1s default). Vilna segments of the whole window are flattened, indexes are converted back to `chapter:segment`, and a range spanning chapters is written `Tosefta Shabbat 17:30-18:2`.
6. **Scores** per row (character diff on normalised text, equal runs shorter than 4 chars ignored; unrelated random segment pairs score about 0.03 mean / 0.14 at the 95th percentile on L-coverage):
   - `quality_score` = 2 * matched / (len(L) + len(mapped V text)) (the ratio asked for). **It is misleading on its own**: Vilna segments are often much longer than Lieberman's, and 1,838 of the 3,025 one-to-one rows point at a Vilna segment that is also the target of other Lieberman segments, so a perfectly right mapping scores about 0.3-0.5.
   - `l_coverage` = share of the Lieberman text found in the mapped Vilna text.
   - `group_score` = ratio for a _group_ (consecutive rows whose Vilna spans overlap; their Lieberman texts concatenated vs the union of their Vilna spans). This is the fair alignment-quality number.
   - `flag=low_support` when l_coverage < 0.25.

## Headline numbers (3,566 Lieberman segments, 33 tractates)

- One-to-one 84.8% (3,025), one-to-range 15.2% (541; 454 two-segment, 72 three, 15 four or five), unmapped 0.0% (see caveat below), empty 0.
- Group score: >=0.9 70.5%, 0.7-0.9 28.5%, 0.5-0.7 0.8%, <0.5 0.2% of rows. Mean 0.91.
- L-coverage: >=0.9 61.3%, 0.7-0.9 31.9%, 0.5-0.7 5.1%, <0.5 1.8% (63 rows). Mean 0.89.
- Row ratio (`quality_score`, strict): >=0.9 22.1%, 0.7-0.9 22.3%, 0.5-0.7 20.9%, <0.5 34.7%. Mean 0.62. Dominated by the segmentation difference, not by wrong mappings (see spot checks).
- Monotone-order violations: none in any chapter. Vilna segments covered by no mapping: 0 of 2,631 non-empty segments. **Caveat**: both are structural, because `CompareBreaks` assigns every Lieberman segment to at least one Vilna segment and ranges tile the text. They do not show that every Vilna segment has a counterpart; the honest "no counterpart" signal is `low_support` (11 rows) and low `l_coverage` (63 rows below 0.5).
- Cross-check with the hand-made `conditions.csv` (Erfurt chapter offsets): for 3,561 of 3,566 rows the Erfurt chapter of the Lieberman segment equals the Erfurt chapter of the start of the mapped Vilna span (99.9%). The 5 disagreements (Berakhot 5:25, Gittin 3:3 and 3:10, Moed Katan 1:8, Taanit 2:12) are rows that sit exactly on a boundary row of conditions.csv. What conditions.csv encodes is where the Erfurt manuscript's own chapter breaks fall inside the printed chapters (mid-chapter shifts, columns `vilna<=`/`lieberman<=` are halakha numbers); it does **not** show that chapter numbers differ between the two editions apart from Shabbat, which agrees with the empirical finding.

Per tractate ("rows to review (A)" = group_score < 0.7 or l_coverage < 0.5; chapter counts are non-empty chapters):

| Tractate      | L / V chapters | L segs | 1:1 | range | unmapped | mean group score | mean L-coverage | rows to review (A) |
| ------------- | -------------- | ------ | --- | ----- | -------- | ---------------- | --------------- | ------------------ |
| Bava Batra    | 11 / 11        | 174    | 94% | 6%    | 0%       | 0.94             | 0.91            | 1                  |
| Bava Kamma    | 11 / 11        | 218    | 93% | 7%    | 0%       | 0.94             | 0.89            | 4                  |
| Bava Metzia   | 11 / 11        | 285    | 93% | 7%    | 0%       | 0.94             | 0.88            | 9                  |
| Beitzah       | 4 / 4          | 74     | 85% | 15%   | 0%       | 0.89             | 0.87            | 0                  |
| Berakhot      | 6 / 6          | 140    | 76% | 24%   | 0%       | 0.81             | 0.83            | 22                 |
| Bikkurim      | 2 / 2          | 23     | 78% | 22%   | 0%       | 0.92             | 0.92            | 0                  |
| Chagigah      | 3 / 3          | 57     | 93% | 7%    | 0%       | 0.94             | 0.92            | 0                  |
| Challah       | 2 / 2          | 24     | 79% | 21%   | 0%       | 0.93             | 0.93            | 0                  |
| Demai         | 8 / 8          | 180    | 85% | 15%   | 0%       | 0.90             | 0.89            | 6                  |
| Eruvin        | 8 / 8          | 159    | 87% | 13%   | 0%       | 0.93             | 0.90            | 2                  |
| Gittin        | 7 / 7          | 83     | 70% | 30%   | 0%       | 0.90             | 0.88            | 0                  |
| Ketubot       | 12 / 12        | 100    | 62% | 38%   | 0%       | 0.92             | 0.92            | 0                  |
| Kiddushin     | 5 / 5          | 73     | 78% | 22%   | 0%       | 0.90             | 0.87            | 2                  |
| Kilayim       | 5 / 5          | 92     | 84% | 16%   | 0%       | 0.94             | 0.92            | 0                  |
| Maaser Sheni  | 5 / 5          | 100    | 80% | 20%   | 0%       | 0.90             | 0.87            | 3                  |
| Maasrot       | 3 / 3          | 49     | 69% | 31%   | 0%       | 0.92             | 0.91            | 0                  |
| Megillah      | 3 / 3          | 80     | 89% | 11%   | 0%       | 0.91             | 0.88            | 3                  |
| Moed Katan    | 2 / 2          | 29     | 86% | 14%   | 0%       | 0.93             | 0.90            | 0                  |
| Nazir         | 6 / 6          | 61     | 74% | 26%   | 0%       | 0.90             | 0.89            | 1                  |
| Nedarim       | 7 / 7          | 53     | 64% | 36%   | 0%       | 0.92             | 0.89            | 1                  |
| Orlah         | 1 / 1          | 8      | 88% | 12%   | 0%       | 0.93             | 0.92            | 0                  |
| Peah          | 4 / 4          | 71     | 83% | 17%   | 0%       | 0.91             | 0.91            | 1                  |
| Pesachim      | 10 / 10        | 167    | 89% | 11%   | 0%       | 0.92             | 0.91            | 2                  |
| Rosh Hashanah | 2 / 2          | 36     | 94% | 6%    | 0%       | 0.91             | 0.92            | 0                  |
| Shabbat       | 17 / 18        | 349    | 90% | 10%   | 0%       | 0.91             | 0.88            | 9                  |
| Shekalim      | 3 / 3          | 57     | 88% | 12%   | 0%       | 0.95             | 0.95            | 0                  |
| Sheviit       | 8 / 8          | 157    | 83% | 17%   | 0%       | 0.93             | 0.91            | 3                  |
| Sotah         | 15 / 15        | 193    | 89% | 11%   | 0%       | 0.90             | 0.85            | 12                 |
| Sukkah        | 4 / 4          | 68     | 88% | 12%   | 0%       | 0.91             | 0.87            | 2                  |
| Taanit        | 3 / 3          | 44     | 86% | 14%   | 0%       | 0.89             | 0.85            | 3                  |
| Terumot       | 10 / 10        | 172    | 80% | 20%   | 0%       | 0.92             | 0.91            | 2                  |
| Yevamot       | 14 / 14        | 114    | 75% | 25%   | 0%       | 0.92             | 0.88            | 3                  |
| Yoma          | 4 / 4          | 76     | 87% | 13%   | 0%       | 0.91             | 0.89            | 2                  |
| **All**       |                | 3566   | 85% | 15%   | 0%       | 0.91             | 0.89            | 93                 |

Chapters whose alignment "clearly failed" (no corresponding Vilna chapter, monotone violation, mean group score < 0.7, or mean L-coverage < 0.5): **none of 216**. Weakest chapters (mean group score / mean L-coverage): Berakhot 1 (0.71/0.77), Demai 7 (0.76/0.81), Berakhot 6 (0.77/0.76), Berakhot 3 (0.81/0.84), Berakhot 5 (0.83/0.85), Kiddushin 3 (0.85/0.85), Sotah 4 (0.86/0.71, 5 of 19 rows below 0.5), Yevamot 1 (0.87/0.73). Likely reasons: Berakhot's Vilna text is a different source with different wording and 151 vs 140 segments, so the diff drifts by one segment (verified: L 1:8 should map to V 1:11 but maps to 1:10); Sotah, Bava Metzia, Bava Kamma, Shabbat have a handful of Lieberman segments (aggadic additions, colophons "סליק פירקא", "דבר אחר" glosses) that have no Vilna counterpart and so are attached to a neighbour.

## Spot checks (read both texts)

Judged by reading the normalised Hebrew of the Lieberman segment and the mapped Vilna segment(s). "Right" = same passage.

| Lieberman ref     | mapped to         | row ratio / L-cov | verdict                                                                                                                   |
| ----------------- | ----------------- | ----------------- | ------------------------------------------------------------------------------------------------------------------------- |
| Shabbat 2:15      | Shabbat 3:3       | 0.58 / 0.97       | Right. This is the one-chapter <-> two-chapters case (L2 = V2-3); text near-identical.                                    |
| Shabbat 17:20     | Shabbat 18:12     | 0.89 / 0.87       | Right (after Erfurt-mark stripping; before it the range was 18:11-12, one segment too wide).                              |
| Eruvin 4:4        | Eruvin 4:3        | 0.66 / 0.96       | Right.                                                                                                                    |
| Yoma 2:9          | Yoma 2:9          | 0.38 / 1.00       | Right (V segment is longer: also contains the next halakha, hence the low row ratio).                                     |
| Terumot 5:3       | Terumot 5:4       | 0.90 / 0.90       | Right; note the offset differs from the segment number, so numbering cannot be assumed.                                   |
| Ketubot 12:4      | Ketubot 12:9-10   | 0.94 / 0.94       | Right (12:9 is the passage, 12:10 is its continuation).                                                                   |
| Pesachim 3:5      | Pesachim 3:5      | 0.96 / 0.95       | Right.                                                                                                                    |
| Orlah 1:3         | Orlah 1:3         | 0.96 / 0.96       | Right.                                                                                                                    |
| Megillah 2:12     | Megillah 2:7      | 0.81 / 0.78       | Right.                                                                                                                    |
| Gittin 3:6        | Gittin 3:12       | 0.54 / 0.74       | Right (V 3:12 is the same text plus the next halakha).                                                                    |
| Nazir 2:4         | Nazir 2:2         | 0.56 / 0.86       | Right (V segment longer).                                                                                                 |
| Sotah 14:2        | Sotah 14:1        | 0.10 / 1.00       | Right: the Lieberman text appears verbatim inside the long V 14:1. Shows why the row ratio is not a correctness measure.  |
| Yevamot 1:4       | Yevamot 1:1       | 0.07 / 0.26       | Right (the phrase "צרת צרתה" exists only in V 1:1); text differs substantially, so low score is real wording difference.  |
| Taanit 1:9        | Ta'anit 1:9       | 0.04 / 0.16       | Right segment, but the Vilna wording is heavily abbreviated; low-support flag is a false alarm here.                      |
| Berakhot 6:14     | Berakhot 6:18-19  | 0.29 / 0.51       | Partly right: the passage is V 6:19; 6:18 is extra. Over-wide range.                                                      |
| Berakhot 1:8      | Berakhot 1:10     | 0.22 / 0.25       | **Wrong**: the passage ("אלו ברכות ששוחין") is V 1:11 (found by text search); 1:10 is a neighbour with a similar opening. |
| Sukkah 3:4        | Sukkah 3:3        | 0.00 / 0.12       | Plausible: same discussion ("מים מפכים"), different wording; low-support correctly flagged.                               |
| Nedarim 2:6       | Nedarim 2:6       | 0.02 / 0.05       | Topic-adjacent only (milah); no textual match, flagged.                                                                   |
| Kiddushin 5:18    | Kiddushin 5:14    | 0.00 / 0.00       | No Vilna counterpart (phrase absent from the whole Vilna tractate); mapping to 5:14 is arbitrary; correctly flagged.      |
| Sotah 15:15       | Sotah 15:5        | 0.01 / 0.04       | No counterpart: it is the closing verse/colophon ("סליקא מסכת סוטה"); correctly flagged.                                  |
| Maaser Sheni 5:30 | Maaser Sheni 5:14 | 0.01 / 0.04       | No counterpart (colophon passage); correctly flagged.                                                                     |
| Bava Kamma 10:37  | Bava Kamma 10:15  | 0.01 / 0.06       | No counterpart found; arbitrary neighbour; correctly flagged.                                                             |

Of the 22 rows above: 14 right, 2 partly right or plausible (Berakhot 6:14, Sukkah 3:4), 1 wrong by one segment (Berakhot 1:8), 5 are "no counterpart / only topical", all but one of which carry `low_support` or a score under 0.1. Every low-score row that was _right_ has the pattern "Vilna segment much longer" (l_coverage high) or heavy wording differences. Sampling was chosen to include the low end deliberately, so these proportions do not estimate the error rate over all rows; the error rate over all rows is better estimated by the group scores (1.0% of rows below 0.7).

## Comparison with the existing same-tractate links

A query for links in `links` whose two refs are one "Tosefta X" ref and one "Tosefta X (Lieberman)" ref over the 33 pairs returns 159 links (the 156 mentioned; the small difference is probably counting): 150 `generated_by: "masoret hatoseta"`, `type: "related"`; 9 with no generator and empty type. The 150 Masoret HaTosefta links are cross-references from a Lieberman passage to a _different_ place in the other edition (e.g. Bava Batra (Lieberman) 10:12 <-> Bava Batra 2:5; Bava Kamma (Lieberman) 1:1 <-> Bava Kamma 3:1 and 5:2) and none of them overlaps the mapped Vilna span, so they are a different relation (parallels) and cannot be used to derive or validate the edition mapping. The 9 untyped links (Berakhot x5, Peah, Pesachim, Sheviit, Yoma) look hand-made edition-equivalence links: all 9 overlap the Vilna span this script produced. That is a tiny independent sample, but it is 9/9.

## Recommendation

Not good enough to merge each pair into one work automatically **without any review**; good enough as a high-quality first draft with targeted human review, for all pairs except Berakhot, which needs a proper review of the whole tractate.

- Safe to auto-accept: rows with `group_score >= 0.8`, `l_coverage >= 0.7` and `n_vilna_segments <= 2` (3,142 rows, 88.1%). Group-level alignment is >=0.7 for 99% of rows.
- Review set A (group_score < 0.7 or l_coverage < 0.5): **93 rows** over 33 pairs, of which 22 in Berakhot, 12 in Sotah, 9 each in Bava Metzia and Shabbat. These contain the wrong and the no-counterpart rows seen in the spot check.
- Review set B (A plus group_score < 0.8, l_coverage < 0.7, or a range of 3+ segments): **424 rows (11.9%)**; this is the set to review if the merged work will be authoritative.
- The 15.2% range rows are mostly correct many-to-one or one-to-many correspondences (the editions segment differently), so merging into one work with two editions should keep **ranges** (the target data model must allow a Lieberman segment to span several Vilna segments and vice versa), not force one-to-one.
- Berakhot (Vilna version "Tosefta B'rachot", different recension, 22 flagged rows, group mean 0.81): treat as not automatically mappable.
- Shabbat needs the one-chapter-to-two-chapters rule (found automatically here). No other pair differs in chapter number.

## What was verified and what was inferred

Verified directly: pair enumeration and versionTitles; chapter correspondence (empirical, from text); counts; the Erfurt cross-check; the 22 spot-check readings and two text searches (Berakhot 1:8, Yevamot 1:4, Sotah 14, Kiddushin 5:18, Bava Kamma 10:37, Sukkah 3:4); null-baseline for the score; link comparison. Inferred: that the 9 untyped links are hand-made equivalence links; that the "no counterpart" rows are editorial differences rather than text missing from the Sefaria Vilna version; the reading of conditions.csv columns (taken from `erfurt_diif` in zuckermandel.py, where `add` is added to the chapter number of the given edition to get the Erfurt chapter; note that code compares `masechet` to `ind` which in the snapshot read would be "Tosefta X" while the CSV holds "X", so I applied it with the bare name). Not done: no human judgement of the 3,500 unreviewed rows; reverse (Vilna -> Lieberman) direction not computed.

## Primary Hebrew version used on the Vilna side

| Tractate      | Vilna index           | versionTitle                          |
| ------------- | --------------------- | ------------------------------------- |
| Bava Batra    | Tosefta Bava Batra    | Tosefta Bava Batra - Machon Mamre     |
| Bava Kamma    | Tosefta Bava Kamma    | Tosefta Bava Kamma - Machon Mamre     |
| Bava Metzia   | Tosefta Bava Metzia   | Tosefta Bava Metziah - Machon Mamre   |
| Beitzah       | Tosefta Beitzah       | Tosefta - Machon Mamre                |
| Berakhot      | Tosefta Berakhot      | Tosefta B'rachot                      |
| Bikkurim      | Tosefta Bikkurim      | Tosefta Bikkurim                      |
| Chagigah      | Tosefta Chagigah      | Tosefta Chagigah - Machon Mamre       |
| Challah       | Tosefta Challah       | Tosefta Challah                       |
| Demai         | Tosefta Demai         | Tosefta Dem'ai                        |
| Eruvin        | Tosefta Eruvin        | Tosefta Eruvin                        |
| Gittin        | Tosefta Gittin        | Tosefta Gittin - Machon Mamre         |
| Ketubot       | Tosefta Ketubot       | Tosefta Ketuvot -- Machon Mamre       |
| Kiddushin     | Tosefta Kiddushin     | Tosefta Kidushin - Machon Mamre       |
| Kilayim       | Tosefta Kilayim       | Tosefta Kilayim                       |
| Maaser Sheni  | Tosefta Maaser Sheni  | Tosefta Maaser Sheini                 |
| Maasrot       | Tosefta Maasrot       | Tosefta Maasrot                       |
| Megillah      | Tosefta Megillah      | Tosefta Megillah - Machon Mamre       |
| Moed Katan    | Tosefta Moed Katan    | Tosefta Moed Katan - Machon Mamre     |
| Nazir         | Tosefta Nazir         | Tosefta Nazir - Machon Mamre          |
| Nedarim       | Tosefta Nedarim       | Tosefta Nedarim - Machon Mamre        |
| Orlah         | Tosefta Orlah         | Tosefta Orlah                         |
| Peah          | Tosefta Peah          | Tosefta Pei'ah - Machon Mamre         |
| Pesachim      | Tosefta Pesachim      | Tosefta Pesachim                      |
| Rosh Hashanah | Tosefta Rosh Hashanah | Tosefta Rosh Hashanah -- Machon Mamre |
| Shabbat       | Tosefta Shabbat       | Tosefta Shabbat                       |
| Shekalim      | Tosefta Shekalim      | Tosefta Shekalim                      |
| Sheviit       | Tosefta Sheviit       | Tosefta Shvi'it                       |
| Sotah         | Tosefta Sotah         | Tosefta Sota - Machon Mamre           |
| Sukkah        | Tosefta Sukkah        | Tosefta Sukkah                        |
| Taanit        | Tosefta Ta'anit       | Tosefta Ta'anit -- Machon Mamre       |
| Terumot       | Tosefta Terumot       | Tosefta Terumot                       |
| Yevamot       | Tosefta Yevamot       | Tosefta Yevamot -- Machon Mamre       |
| Yoma          | Tosefta Yoma          | Tosefta Yoma                          |
