# Edition overrides

Generated 2026-11-26 08:09:51 by the `texts` loader (editions unit). Every value a book holds that differs from its edition's value (EDITION_WORK override columns; NULL = inherit the edition's). `''` is an explicit "no value" (the book has none although the edition has one). Full list: [`edition_overrides.csv`](edition_overrides.csv) (edition key, work, field, edition value, work value).

3,875 overrides on 192 editions.

| Field                     | Overrides | of which explicit no value |
| ------------------------- | --------: | -------------------------: |
| `title_he`                |     1,302 |                        187 |
| `origin_url`              |       533 |                          3 |
| `license`                 |       506 |                         63 |
| `is_digitized_by_sefaria` |       454 |                          0 |
| `purchase_image_url`      |       397 |                          3 |
| `description`             |       205 |                         19 |
| `purchase_url`            |       166 |                          5 |
| `description_he`          |       164 |                         26 |
| `short_title`             |        83 |                         13 |
| `origin_url_he`           |        62 |                          0 |
| `short_title_he`          |         3 |                          0 |

Editions with the most overrides:

| Edition                                                                            | Overrides |
| ---------------------------------------------------------------------------------- | --------: |
| he / Vilna Edition                                                                 |       956 |
| en / Sefaria Community Translation                                                 |       593 |
| en / William Davidson Edition - English                                            |       221 |
| de / Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de]     |       192 |
| he / Friedberg Edition                                                             |       168 |
| he / William Davidson Edition - Hebrew                                             |       130 |
| fr / Le Talmud de Jérusalem, traduit par Moise Schwab, 1878-1890 [fr]              |       116 |
| he / William Davidson Edition - Aramaic                                            |        97 |
| he / Midrash Rabbah, Vilna, 1878                                                   |        73 |
| en / Yalkut, Sifsei Chachomim Chumash, Metsudah Publications, 2009                 |        68 |
| en / Maimonides' Mishneh Torah, edited by Philip Birnbaum, New York, 1967          |        65 |
| he / Mishnah, ed. Romm, Vilna 1913                                                 |        63 |
| he / Mishnah based on the Kaufmann manuscript, edited by Dan Be'eri                |        63 |
| he / William Davidson Edition - Vocalized Aramaic                                  |        51 |
| pt / Publicado em 5784, Saymon Pires da Silva [pt] / family=Halakhah/Mishneh Torah |        47 |
| en / The Koren Jerusalem Bible                                                     |        45 |
| yi / Yehoyesh's Yiddish Tanakh Translation [yi]                                    |        41 |
| eo / La Malnova Testamento, L.L.Zamenhof [eo]                                      |        39 |
| he / Wikisource Talmud Bavli                                                       |        30 |
| en / Eliyahu Munk, HaChut Hameshulash                                              |        25 |
| he / Petach Einayim, Jerusalem 1959                                                |        25 |
| de / Talmud Bavli. German. Lazarus Goldschmidt. 1929 [de]                          |        25 |
| he / Mishnat Eretz Yisrael, Seder Moed, Jerusalem, 2008-2012                       |        25 |
| en / Bartenura on Mishnah, trans. by Rabbi Robert Alpert, 2020                     |        23 |
| he / Talmud Bavli, Vilna 1883 ed.                                                  |        20 |

## Owner-approved value changes

Values deliberately changed by a named rule in `text_model/migration/editions.py` (owner ruling of 2026-11-26).

| Work                 | Version                                                                   | Field         | Old                                                    | New                                                          | Rule                             |
| -------------------- | ------------------------------------------------------------------------- | ------------- | ------------------------------------------------------ | ------------------------------------------------------------ | -------------------------------- |
| Mishnah Maaser Sheni | Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] | versionSource | https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI | https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung | `german_mishnah_translation_url` |
| Mishnah Berakhot     | Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] | versionSource | https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI | https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung | `german_mishnah_translation_url` |
| Mishnah Bikkurim     | Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] | versionSource | https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI | https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung | `german_mishnah_translation_url` |
| Mishnah Challah      | Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] | versionSource | https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI | https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung | `german_mishnah_translation_url` |
| Mishnah Demai        | Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] | versionSource | https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI | https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung | `german_mishnah_translation_url` |
| Mishnah Kilayim      | Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] | versionSource | https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI | https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung | `german_mishnah_translation_url` |
| Mishnah Maasrot      | Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] | versionSource | https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI | https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung | `german_mishnah_translation_url` |
| Mishnah Orlah        | Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] | versionSource | https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI | https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung | `german_mishnah_translation_url` |
| Mishnah Peah         | Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] | versionSource | https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI | https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung | `german_mishnah_translation_url` |
| Mishnah Sheviit      | Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] | versionSource | https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI | https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung | `german_mishnah_translation_url` |
| Mishnah Terumot      | Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] | versionSource | https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI | https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung | `german_mishnah_translation_url` |
