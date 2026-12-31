# Edition identity: decisions

Source: Mongo `sefaria.texts` metadata (11,772 version docs, `chapter` never read) and `index` (titles, categories,
`collective_title`), read-only, 2026-11-25. Loader input: [`edition_identity_decisions.csv`](edition_identity_decisions.csv)
(one row per version doc). Proof: `scripts/relational_text_model/verify_edition_decisions.py` (result in section 7).
The CSV was produced by a generator kept outside the repo (scratchpad `ed/decide.py`); every rule it applies is stated in
section 2, so the CSV can be re-derived and audited from this page.

Owner's rule, as corrected: no **meaningful** value may be lost (a different source, a named collection, a different
license, a real note, a per-work URL). Pure noise may be normalised, but what is normalised is listed (section 7), and a
blank is never evidence that two versions belong to one edition and is never filled from a sibling.

## 1. Totals

|                                                                                                     | count                                                                                        |
| --------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| version docs in Mongo                                                                               | 11,772                                                                                       |
| orphan versions (no index; `decision = not_migrated`, see [orphan_versions.md](orphan_versions.md)) | 2                                                                                            |
| versions migrated                                                                                   | 11,770                                                                                       |
| (versionTitle, actualLanguage) groups (the current proposal's editions)                             | 2,191                                                                                        |
| of which single-work                                                                                | 1,817                                                                                        |
| of which multi-work                                                                                 | 374 (9,953 versions)                                                                         |
| multi-work groups kept as one edition                                                               | 304 (258 named publications, 46 generic titles whose works turned out to be one publication) |
| multi-work groups split                                                                             | 70, into 1,763 editions                                                                      |
| **editions after the decisions**                                                                    | **3,884** (2,191 + 1,693)                                                                    |
| of the increase, Sefaria Community Translation (7 groups, 1,397 works, one edition per work)        | +1,390                                                                                       |
| editions if Sefaria Community Translation stayed one per language                                   | 2,494                                                                                        |
| multi-work editions after the decisions                                                             | 394                                                                                          |

Key: the edition is grouped by (versionTitle, **actualLanguage**), because `EDITION.language` is `actualLanguage`. This
differs from the earlier report (which grouped by the he/en bucket) in exactly one group: "Sefaria Community
Translation [fr]" has 3 versions in `fr` and 1 in `en`.

Per basis (multi-work groups only):

| basis                                                                            | groups | split | editions | versions | rule                                          |
| -------------------------------------------------------------------------------- | ------ | ----- | -------- | -------- | --------------------------------------------- |
| named_publication                                                                | 258    | 0     | 258      | 5,336    | one edition                                   |
| place_year_title                                                                 | 50     | 20    | 75       | 1,760    | by work family, joined by shared specific URL |
| platform_site                                                                    | 20     | 16    | 104      | 685      | by work family, joined by shared specific URL |
| credit_line                                                                      | 19     | 9     | 114      | 360      | by work family, joined by shared specific URL |
| platform_crowd (Sefaria Community Translation, all languages)                    | 7      | 7     | 1,397    | 1,397    | per work                                      |
| platform_release (Torat Emet 357/363/370)                                        | 3      | 2     | 11       | 233      | by work family                                |
| platform_project (Sefaria Edition, Sefaria Vocalized Edition)                    | 2      | 2     | 16       | 58       | by work family                                |
| language_only_title (`[fr]`, `German [de]`, `Español `...)                       | 5      | 5     | 63       | 63       | per work                                      |
| placeholder_title (`pending`, `1`, `unknown`, `Public Domain`, `Rashi`, `rashi`) | 6      | 6     | 18       | 18       | per work                                      |
| machine_translation (Google Translate)                                           | 1      | 1     | 4        | 4        | per work                                      |
| publisher_only (Kehot Publication Society)                                       | 1      | 1     | 4        | 8        | by work family                                |
| genre_title (Mikraot Gedolot)                                                    | 1      | 1     | 2        | 29       | by work family                                |
| url_as_title                                                                     | 1      | 0     | 1        | 2        | by work family (one family)                   |

## 2. Rules applied (auditable)

**R1. Default: a named publication is one edition.** A (versionTitle, actualLanguage) group whose title names a
specific print, translation, publisher-plus-title or digital edition (for example "Friedberg Edition", "Mishnah, ed.
Romm, Vilna 1913", "William Davidson Edition - English", "Mischnajot mit deutscher Übersetzung...") is one edition,
whatever its formatting differences, number of works or number of commentary families. Differences in metadata become
per-work overrides (section 4), not splits.

**R2. Generic titles are never evidence.** A group is a split candidate when its title carries no edition identity:

- blank or whitespace title (none occur in multi-work groups today);
- a bare language tag or language name: `[fr]`, `German [de]`, `En Français `, `Español `, `Português `;
- a placeholder: `pending`, `1`, `unknown`, `test`, `Public Domain` (a license), `Rashi` / `rashi` (the work's own name);
- a bare place and year, matched by `^(Warsaw|Jerusalem|Vilna|Piotrków|Piotrkow|Munkatch|Lemberg|Frankfurt am Main|Tel Aviv|Zholkva|Shtettin|Kvutsat Yavne)[,;]? YYYY(-YYYY)?.?$`, or a bare place edition (`Vilna Edition`, `Vilna edition`, `Vilna Ed`, `Venice Edition`);
- a platform, site or tool label: Sefaria Community Translation (all language variants), Google Translate, Wikisource /
  wikisource / Wikitext / Wikisource Edition, Daat, Mechon Mamre / Mechon-Mamre, Torat Emet / ToratEmet / Torat-Emet,
  Torat Emet 357 / 363 / 370, On Your Way and its 6 spelling variants, OYW, VBM Torah, YU Torah miTzion Beit Midrash /
  Midras, Matan, rabenubook, Sefaria Edition, Sefaria Vocalized Edition, Mikraot Gedolot (a genre), Kehot Publication
  Society (a publisher alone), a URL used as the title;
- a credit line (a person or publisher with no publication name) applied to several works: Rabbi Mike Feuer, Jerusalem
  Anthology (en, he); Publicado em 5784, Saymon Pires da Silva [pt] (and "... 2 [pt]"); Rabbi Mark Greenspan (and
  "Rabbi Mark B Greenspan"); Ami Silver, 2020; Natan Waingortin; Rabbi David Schwartz, 2019; Trans. Betzalel Avraham
  Feinstein, 2026; Maggid Books, 2024; Maggid Books and the Orthodox Union, 2009-2019; Koren Publishers, Jerusalem,
  2013; English Edition; Koren Publishers Jerusalem, 2017 and 2019; Hebrew Edition; Koren Publishers Jerusalem, 2017;
  Mossad Harav Kook, Jerusalem 1963; Herzog-Tevunot, 2022; Translation by Rabbi Robert Alpert, 2023; Tanslation by
  Rabbi Ephraim Piekarski.

The list is explicit (title strings in the generator); a title not on it and not matching the two patterns is R1.

**R3. How a split candidate splits.**

- Crowd, machine-translation, placeholder and language-only titles: **one edition per work** (the label says nothing
  about the publication, and the contributors differ per work).
- All other split candidates: **one edition per work family**, where the family is the index's `collective_title`
  (e.g. "Bartenura", "Kessef Mishneh"), else the corpus for base texts (Tanakh, Mishnah, Tosefta, Talmud/Bavli,
  Talmud/Yerushalmi, Halakhah/Mishneh Torah, Halakhah/Shulchan Arukh, Halakhah/Tur), else the full category path (e.g.
  `Jewish Thought/Modern/Rav Kook`).
- In both cases, works (or families) that share the **same specific source URL** are joined: the same catalogue record
  or the same page is evidence of one physical publication. "Specific" means a URL with a path, compared after
  normalisation (NLI links reduced to their `NNL_ALEPH` id; scheme, `www.`, mobile host, trailing slash and
  percent-encoding ignored). Site roots and five known generic pages never join anything: `nli.org.il/he/books/NNL01`
  (truncated, used by 21 unrelated titles), `toratemetfreeware.com/index.html?downloads`, `sefaria.org/texts`, the
  Wikisource category page of Malbim, and the Wikisource Talmud Bavli page. A blank source never joins anything.
- If the joins leave a single cluster the group is kept whole (`decision = merged`), e.g. "Piotrków, 1898-1900" (308
  works, 13 commentary families, one NLI record) and "Vilna Edition" (784 works, one NLI record
  `NNL_ALEPH001300957` in four spellings, plus 13 Wikisource works of families that also occur under that record).

**R4. Keys.** `edition_group_key` is `<actualLanguage>|<versionTitle>` for a whole group, and for a split part
`<actualLanguage>|<versionTitle>|work=<index title>` (per-work) or `|family=<f1>+<f2>...` (family clusters, families
sorted). Deterministic, stable as works are added to a family. **The versionTitle of every version is unchanged**:
split editions keep the same `title`, so the legacy API returns exactly the same `versionTitle`.

**R5. Near-duplicate titles are not merged.** 54 pairs of titles that are equal after normalisation (case,
whitespace, punctuation, HTML escapes, NFKC; e.g. `Vilna Edition` / `Vilna Edition `, `Torat Emet` / `Torat-Emet`) and
35 pairs within edit distance 2 with the same numbers and `[xx]` tags (e.g. `Eighteen Treatises from the Mishna` /
`...Mishnah`, `On Your Way` / `OnYourWay`) stay separate editions; the CSV column `title_variants` lists each title's
variants. The two Goldschmidt titles ("Talmud Bavli. German. Lazarus Goldschmidt. 1929 [de]", 61 Mishnah tractates;
"Talmud Bavli. German trans. by Lazarus Goldschmidt, 1929 [de]", 37 Bavli tractates) are the same publication under two
strings and also stay separate. Reason: merging different strings changes what the API returns as `versionTitle` unless
a per-work title column is added, and URLs and `ven=` links address versions by that string. The original strings stay
recoverable trivially because nothing is merged; unifying them later is an editorial rename through the existing
version-title rename cascade, followed by the mechanical edition merge described in R6.

**R6. When unsure, split.** Both mistakes lose nothing at migration, because overrides keep every value. They differ
afterwards. A wrong split costs duplicate EDITION rows; fixing it is mechanical (repoint the EDITION_WORK rows to one
edition, turn the differing edition values into overrides) and needs no information the database does not hold. A wrong
merge invites edition-level edits ("change the license of this edition") that silently apply to unrelated works; once
that happens, splitting cannot recover the earlier per-work values. So the reversible choice is the split.

## 3. The owner's five points

**1. Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] (128 works).** The 128 works are not
duplicates and not non-Mishnah works: 63 are the Mishnah tractates themselves (62 `Mishnah X` plus `Pirkei Avot`, the
German translation) and 65 are `German Commentary on Mishnah X` indexes (63 tractates plus `German Commentary,
Introduction` and `German Commentary, Introduction to Seder Nezikin`), i.e. the "Erklärung" of the same publication,
which Sefaria stores as a separate commentary index set. Every one of the 128 versions has the identical note naming the
six Orders' translators (Samter, Baneth, Petuchowski/Schlesinger, Hoffmann, Cohn, Auerbach). The two URLs are two
references to the same print: all 65 commentary versions and 11 translation versions cite the NLI catalogue record
`NNL_ALEPH002378149` of the Berlin print; 52 translation versions cite talmud.de's page about "die deutsche
Mischna-Übersetzung" (one with a trailing slash), a web presentation of that translation. **Decision: one edition**;
`origin_url` = the NLI record (76 of 128), 52 per-work URL overrides; license "Public Domain" (95) with 33 per-work
"unknown" (all on talmud.de tractates; needs the license override column, section 5).

**2. Tel Aviv, 1936 (4 works).** Not one book: `Justice in the Jewish State according to the Torah` (Rav Amiel,
category Jewish Thought/Modern/Rav Amiel, NLI record `NNL_ALEPH002033470`) and three Philo works in Hebrew translation
(`Against Flaccus`, `Every Good Man is Free`, `Hypothetica`; category Second Temple/Philo; Ben Yehuda Project pages
16471 and 16472, two of them on the same page). **Decision: split into 2 editions**: `he|Tel Aviv, 1936|family=Second
Temple/Philo` (3) and `he|Tel Aviv, 1936|family=Jewish Thought/Modern/Rav Amiel` (1). The same rule splits 19 more
bare place-year groups (e.g. "Warsaw, 1881": Mishneh LaMelech, 82 works on NLI `NNL_ALEPH001763900`, vs one Chiddushei
HaRim on a different record) and keeps 30 whole because their works share one record or one family.

**3. Torat Emet family and where the URL lives.** The family confirms the observation: "Torat Emet 363" (150 works),
"Torat Emet 370" (7) and "Torat-Emet" (124) share one general URL (the download page or the site root); "Torat Emet 357"
has the general URL on 75 works and one Wikisource page; "ToratEmet" has two specific pages (Mishneh Torah root, 135
works; a Mishnah page, 3); "Torat Emet" (4 works) and every single-work "X -- Torat Emet" title has its own page. Across
**all** 374 multi-work groups (URLs compared after normalising scheme, `www.`, slash, percent-encoding and case):

| source URL shape                           | groups | works |
| ------------------------------------------ | ------ | ----- |
| one URL for every work                     | 274    | 7,181 |
| one URL on a majority, per-work exceptions | 57     | 2,588 |
| every work its own URL                     | 39     | 144   |
| several URLs, none a majority              | 4      | 40    |

**Rule:** the URL is stored where it is true. `EDITION.origin_url` holds a URL only when more than half of the
edition's works share it (a single-work edition: its own URL); otherwise it is NULL. `EDITION_WORK.origin_url` holds
the URL of every work whose URL differs from the edition's (all of them when there is no majority). Under the final
grouping that is 518 per-work URL overrides plus 3 explicit "no URL" out of 11,770 rows, in 66 editions. Moving the URL
entirely to EDITION_WORK was rejected: in 274 of 374 groups (7,181 works) the URL really is the edition's, and the
edition is where an editor would correct it once. The same majority rule is applied to every edition-level field.

**4. A blank is not a common denominator.** Implemented three ways: (a) grouping never uses a blank, missing or
placeholder value as evidence: blank and generic titles are split (R2, R3) and only a shared specific URL joins works;
(b) a blank value never becomes agreement: an edition holds a value only when a majority of its works have it; (c) a
blank is never filled from the edition: a work with no value under an edition that has one gets an explicit "no value"
override (`''`, section 5). If the owner chose to fill blanks instead, these works would visibly change: source URL 3,
purchase URL 5, purchase image 3, notes 19, Hebrew notes 26, license 11, Hebrew title 187, short title 13 (Hebrew short
title, Hebrew source: 0). For the boolean `digitizedBySefaria` there is no "no value", so 62 missing values under an
edition marked true/false become false (counted in section 7).

**5. Rav Kook public files.** Kept as **one edition** (a named collection; all three works are Rav Kook's, category
Jewish Thought/Modern/Rav Kook). "Yehoshua Kahan collection" is preserved exactly as the per-work `origin_url` override
of `Shemonah Kevatzim` (the edition's URL is sefaria.org, shared by the other two after normalising
`http://www.sefaria.org/` and `http://sefaria.org`); the license ("unknown" on 2, "Public Domain" on `Middot HaRa'ayah`)
keeps the minority value as a license override. Generally no minority or outlier value is dropped as an entry error:
every value whose normalised form differs from the edition's is an override (section 7 proves it).

## 4. Storage rule for edition-level fields

For each field of each edition: the edition value is the value (compared after the noise normalisation below) shared by
more than half of its works, stored in its most common spelling; NULL otherwise. Each work: NULL override (inherit) when
its normalised value equals the edition's; its exact value when it differs; `''` when it has no value and the edition
has one. Per-work fields (`status` -> `is_locked`, `priority`, `isPrimary`, `isSource`, `method`,
`hasManuallyWrappedRefs`) keep their own EDITION_WORK columns. `versionTitle`, `actualLanguage` and `direction` are
constant within every edition (checked), and legacy `language` equals `direction` everywhere.

Noise normalisation (what may be lost): HTML unescaping, NFKC, whitespace collapse and strip, case; for URL fields also
scheme, `www.`, trailing slash and percent-encoding; missing, null, empty and whitespace-only are one "no value". The
API reality behind treating missing and "" as equal: `Ref.version_list()` (`sefaria/model/text.py`) and
`text_request_adapter.py` render every field as `getattr(version, field, "")`, so missing and `""` are identical to
clients; an explicit null renders as `null`; the legacy `TextFamily` (`legacy_text.py`) renders missing `license` as
`"unknown"` and missing `digitizedBySefaria` as `false`. Only `Version.contents()` (used for history diffs in
`tracker.py`) shows the raw difference.

## 5. Schema gaps for lossless overrides

`edition_work` has override columns only for `origin_url`, `purchase_url`, `purchase_image_url`, `description`,
`description_he`. These edition-level fields vary inside some edition and have no override column (works needing an
override / editions affected, under the final grouping):

| Mongo field               | edition column          | works needing override              | editions                          | proposed `edition_work` column         |
| ------------------------- | ----------------------- | ----------------------------------- | --------------------------------- | -------------------------------------- |
| versionTitleInHebrew      | title_he                | 761 (574 values, 187 explicit none) | 67                                | `title_he text NULL`                   |
| license                   | license                 | 450 (439 values, 11 explicit none)  | 89                                | `license text NULL`                    |
| digitizedBySefaria        | is_digitized_by_sefaria | 199 (+62 missing set to false)      | 30                                | `is_digitized_by_sefaria boolean NULL` |
| shortVersionTitle         | short_title             | 83 (70 values, 13 explicit none)    | 15                                | `short_title text NULL`                |
| heversionSource           | origin_url_he           | 62                                  | 1 (Mishnah, ed. Romm, Vilna 1913) | `origin_url_he text NULL`              |
| shortVersionTitleInHebrew | short_title_he          | 3                                   | 3                                 | `short_title_he text NULL`             |

All six follow the existing convention: NULL = inherit the edition's value. Plus:

- **Explicit "no value"**: no new column. In every text override column, `''` means "this work has no value although
  the edition has one" and NULL means inherit. The schema already allows it (nullable text); the loader and the ORM
  must treat `''` as "no value" when rendering (render `""`, which is what the legacy API shows for missing). Needed
  today by 267 text overrides. Booleans need no third state: false is used (62 works, listed in section 7).
- **`languageFamilyName`** is currently "not migrated (derived from language)", but 4 versions are not derivable:
  `Perek Shirah <Espanol [es]>` and `Midrash Tanchuma <Spanish [es]>` store `english`, `Kuntres Mattan Torah <...Spanish
Edition, 2023 [es]>` stores `esperanto`, `Genesis <Judeo-Italian Pentateuch... [itk]>` stores `italic` (derivation
  gives `hebrew`). All 4 are single-work editions, so `edition.language_family_name text NULL` (NULL = derived) is
  enough. If the owner considers these data errors, deriving them is a 4-row normalisation.
- **`status: null`** (35 versions) loads as `is_locked = false` (API `""` instead of `null`); listed as normalised.
- **Edition key.** Split editions share a title, so `edition_title_language_key UNIQUE (title, language)` must be
  dropped (schema-reference section 8, open decision 1 already describes this). Replace it with
  `edition.edition_key text NOT NULL UNIQUE` holding `edition_group_key` from the CSV. The rule that really must hold,
  one version per (work, versionTitle, direction), is checked by the verification (it holds in Mongo) and needs the
  trigger over EDITION_WORK joined to EDITION that schema-reference section 8 mentions.

## 6. Judgment calls I am least sure of (27)

| #   | group                                                 | decision                                                   | for                                                                 | against                                                                                                                                      |
| --- | ----------------------------------------------------- | ---------------------------------------------------------- | ------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Sefaria Community Translation (7 groups, 1,397 works) | per work                                                   | crowd label; contributors, dates, Hebrew titles differ per work     | 1,390 extra editions for one Sefaria program; one edition per language would also be defensible                                              |
| 2   | Rabbi Mike Feuer, Jerusalem Anthology [en] (137)      | 32 family editions                                         | credit line across Tanakh, Talmud, Midrash, commentaries            | "Jerusalem Anthology" may be one named project                                                                                               |
| 3   | Publicado em 5784, Saymon Pires da Silva [pt] (140)   | 45 family editions                                         | translator credit; 35 distinct source texts                         | same translator, same site (Chavruta Chats, 106 works)                                                                                       |
| 4   | Vilna Edition [he] (784)                              | one                                                        | one NLI record for 771 works; 13 Wikisource works join via families | Hebrew titles name the Mishnayot print of 1908 (63 works, "משניות דפוס ראם, ווילנא תרס"ח") vs the Shas; possibly two prints under one record |
| 5   | Torat Emet 363 (150)                                  | 3 editions (Mishneh Torah, Kessef Mishneh, Shulchan Arukh) | release label; generic download URL is not evidence                 | one software release, arguably one digital edition                                                                                           |
| 6   | Torat Emet 357 (76)                                   | 7 family editions                                          | same                                                                | same                                                                                                                                         |
| 7   | ToratEmet (138)                                       | 2 editions joined by page URL                              | 135 share the Mishneh Torah page                                    | page URLs on a site root are weak evidence                                                                                                   |
| 8   | On Your Way (280)                                     | 17 family editions                                         | site label                                                          | one app library; spelling variants already separate                                                                                          |
| 9   | Friedberg Edition (1,435, 50 families)                | one                                                        | named digital edition, one site                                     | 49 licenses "unknown" vs "Public Domain" become overrides                                                                                    |
| 10  | Mischnajot... [de] (128)                              | one                                                        | point 1                                                             | talmud.de may be a separate digitisation                                                                                                     |
| 11  | Rav Kook public files (3)                             | one                                                        | named collection, one author                                        | 3 different books, different sources                                                                                                         |
| 12  | Sefaria Responsa Anthology (28)                       | one                                                        | named Sefaria anthology                                             | 7 families, licenses CC-BY 23 / unknown 4 / CC0 1                                                                                            |
| 13  | Sefaria Vocalized Edition (55)                        | 14 family editions                                         | project label over unrelated books                                  | one Sefaria vocalisation project                                                                                                             |
| 14  | Mikraot Gedolot (29)                                  | 2 (Targum Jonathan 21, Aramaic Targum 8)                   | genre name                                                          | probably one digitisation                                                                                                                    |
| 15  | Goldschmidt, two titles                               | kept separate                                              | R5                                                                  | same publication, disjoint works (Mishnah vs Bavli)                                                                                          |
| 16  | German [de] (4 Bavli tractates)                       | per work                                                   | language-only title                                                 | identical free-text source "own translation (based on...)" suggests one translator                                                           |
| 17  | Kehot Publication Society (8)                         | 4 family editions                                          | publisher alone                                                     | Chabad corpus, same publisher                                                                                                                |
| 18  | English Edition; Koren Publishers Jerusalem, 2017 (4) | 2 (Siddur, Mahzor)                                         | publisher line                                                      | may be one Sacks liturgy series                                                                                                              |
| 19  | Jerusalem, 1910 (3)                                   | 2, joined by a shared NLI record                           | URL evidence                                                        | joins a Halakhah and a Tanakh work                                                                                                           |
| 20  | Warsaw, 1890 (8)                                      | 2, Be'er Sheva joined with a responsa work by URL          | URL evidence                                                        | could be one or three books                                                                                                                  |
| 21  | Rabbi Mark Greenspan (12)                             | 12 editions                                                | credit line, 12 different Haggadah commentaries                     | one translator's Haggadah project                                                                                                            |
| 22  | YU Torah miTzion Beit Midrash (40)                    | 29 family editions                                         | site label                                                          | one site                                                                                                                                     |
| 23  | Wikisource Mikraot Gedolot [he] (6)                   | one                                                        | named corpus on Wikisource                                          | 5 families on he and en Wikisource                                                                                                           |
| 24  | Yehoyesh's Yiddish Tanakh [yi] (39)                   | one                                                        | named translation                                                   | licenses CC0 13 / Public Domain 26, one source host differs                                                                                  |
| 25  | URL as title (korenpub Noé, 2 works)                  | one                                                        | same publication named by URL                                       | a URL in the title field is a misentry                                                                                                       |
| 26  | digitizedBySefaria missing -> false (62)              | normalised                                                 | only boolean without "no value"                                     | visible in `version_list` (`""` -> `false`)                                                                                                  |
| 27  | source URL spelling normalised (516 works)            | normalised                                                 | owner listed it as noise                                            | visible: e.g. `http://sefaria.org` becomes `http://sefaria.org/`                                                                             |

## 7. Verification

`./venv/bin/python scripts/relational_text_model/verify_edition_decisions.py` (read-only; 0.8 s). It checks that every
Mongo version appears exactly once, that orphans are marked and only orphans, that title/versionTitle/language match
Mongo, that identity fields are constant per edition and no work appears twice in an edition; then, for every version
and every edition-level field, it derives the edition value and the override from the CSV with the rule of section 4,
recombines them, **asserts** that the result equals the Mongo value after noise normalisation, and counts what differs
byte-wise. Result (2026-11-25): **OK, 0 meaningful values lost.**

| field                     | column                  | override col? | value overrides | explicit none | editions w/ overrides | exact  | normalised | API-visible changes |
| ------------------------- | ----------------------- | ------------- | --------------- | ------------- | --------------------- | ------ | ---------- | ------------------- |
| versionSource             | origin_url              | yes           | 518             | 3             | 66                    | 11,248 | 522        | 516                 |
| heversionSource           | origin_url_he           | NO            | 62              | 0             | 1                     | 11,770 | 0          | 0                   |
| purchaseInformationURL    | purchase_url            | yes           | 161             | 5             | 22                    | 11,770 | 0          | 0                   |
| purchaseInformationImage  | purchase_image_url      | yes           | 394             | 3             | 34                    | 11,769 | 1          | 0                   |
| versionNotes              | description             | yes           | 186             | 19            | 22                    | 10,311 | 1,459      | 0                   |
| versionNotesInHebrew      | description_he          | yes           | 138             | 26            | 21                    | 11,766 | 4          | 0                   |
| license                   | license                 | NO            | 439             | 11            | 89                    | 11,770 | 0          | 0                   |
| versionTitleInHebrew      | title_he                | NO            | 574             | 187           | 67                    | 11,673 | 97         | 1                   |
| shortVersionTitle         | short_title             | NO            | 70              | 13            | 15                    | 11,769 | 1          | 0                   |
| shortVersionTitleInHebrew | short_title_he          | NO            | 3               | 0             | 3                     | 11,770 | 0          | 0                   |
| digitizedBySefaria        | is_digitized_by_sefaria | NO            | 199             | 62            | 30                    | 11,708 | 62         | 62                  |

What was normalised away (the complete list, by field and kind):

| field                    | kind                                                | count | example                                                                          |
| ------------------------ | --------------------------------------------------- | ----- | -------------------------------------------------------------------------------- |
| versionSource            | URL form (scheme, www, slash, percent-encoding)     | 491   | Bartenura on Mishnah Avodah Zarah: `http://sefaria.org` -> `http://sefaria.org/` |
| versionSource            | whitespace                                          | 19    | Deuteronomy (Bernfeld [de]): `.../tlmd/tanach/` -> `.../tlmd/tanach/  `          |
| versionSource            | empty string -> missing                             | 6     | Pesach Haggadah <Chicago, 1879>                                                  |
| versionSource            | null -> missing (API `null` -> `""`)                | 5     | Nedarim <Talmud Bavli. German trans. by Lazarus Goldschmidt, 1929 [de]>          |
| versionSource            | case                                                | 1     | Tosafot on Bava Kamma: `http://Tosfos.com/` -> `http://tosfos.com/`              |
| purchaseInformationImage | empty -> missing                                    | 1     | Mishnat Eretz Yisrael on Mishnah Taanit                                          |
| versionNotes             | empty -> missing                                    | 1,459 | Gittin (Goldschmidt [de])                                                        |
| versionNotesInHebrew     | empty -> missing                                    | 4     | Bartenura on Mishnah Bikkurim (Alpert 2020)                                      |
| versionTitleInHebrew     | empty -> missing                                    | 96    | Genesis (Hirsch [de])                                                            |
| versionTitleInHebrew     | whitespace                                          | 1     | Yad Ephraim on Shulchan Arukh, Orach Chayim: leading space                       |
| shortVersionTitle        | empty -> missing                                    | 1     | Avot DeRabbi Natan (Kasher 2019)                                                 |
| digitizedBySefaria       | missing -> false                                    | 62    | Mishnah Arakhin (Mischnajot [de])                                                |
| status (per-work)        | null -> missing                                     | 35    | `is_locked = false`                                                              |
| languageFamilyName       | not derivable; needs `edition.language_family_name` | 4     | section 5                                                                        |

The script exits non-zero on any lost meaningful value or coverage error, so it can gate the loader.
