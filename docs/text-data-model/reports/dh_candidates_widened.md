# Dibbur hamatchil candidates, widened (owner rulings of 2026-11-26)

Generated 2026-11-26 11:55 by `scripts/relational_text_model/report_dh_widened.py` from the loaded database. Rule and code: `text_model/migration/dh_candidates.py`; buckets as in [`dh_candidate_indexes.md`](dh_candidate_indexes.md).

## Is a commentary: from the index

An index counts as a commentary when its `dependence` is Commentary (any case), or its `base_text_titles` is not empty (not for Targum), or a category path element names commentary (contains "commentar", starts with "Rishonim on" / "Acharonim on", or is "Mefarshim"). Every bucket-B index already qualifies (0 bucket-B indexes would not).

### Bucket C indexes that move to B (8)

| Index                                               | Why it is a commentary                 | Strings | Bold-start | Dash form |
| --------------------------------------------------- | -------------------------------------- | ------: | ---------: | --------: |
| David Zvi Hoffmann on Exodus                        | category                               |   1,506 |      1,224 |        40 |
| Lechem Shamayim, Introduction to Mishnah Commentary | category                               |      10 |          7 |         0 |
| Midrash Lekach Tov                                  | base_text_titles                       |   7,856 |      5,878 |         0 |
| Midrash Lekach Tov on Ecclesiastes                  | base_text_titles                       |     225 |        190 |         0 |
| Midrash Lekach Tov on Esther                        | base_text_titles                       |     294 |        222 |         0 |
| Midrash Lekach Tov on Lamentations                  | base_text_titles                       |     166 |        158 |         0 |
| Midrash Lekach Tov on Song of Songs                 | base_text_titles                       |     326 |        324 |         0 |
| Reshimot Shiurim on Sanhedrin                       | dependence, base_text_titles, category |   2,785 |      2,657 |         1 |

### Bucket C indexes that stay in C

| Reason                                              | Indexes |
| --------------------------------------------------- | ------: |
| not a commentary, bold-start a minority             |     270 |
| commentary, but bold-start is a minority (< 50%)    |     137 |
| majority bold-start, not a commentary by index data |     130 |

The majority-bold ones that stay (no commentary signal in dependence, base texts or category; mostly Chasidut, Responsa, Musar and reference works whose bold opening is a heading or a quoted verse). Some carry "on Torah" in their title (Chasidut homilies: Mareh Yechezkel on Torah, Beit Yaakov on Torah, Chiddushei HaRim on Torah) and Midrash Lekach Tov on Ruth (no base_text_titles, unlike its siblings): the title is not used as evidence; these need an owner ruling if they should count.

| Index                                                  | Dependence | Categories                                  | Strings | Bold-start |
| ------------------------------------------------------ | ---------- | ------------------------------------------- | ------: | ---------: |
| Shenei Luchot HaBerit                                  | none       | Musar/Acharonim                             |  14,640 |     10,600 |
| Seder HaDorot                                          | none       | Reference/Encyclopedic Works                |  12,016 |     11,527 |
| Shem MiShmuel                                          | none       | Chasidut/Other Chasidut Works               |  11,294 |     11,245 |
| Responsa Chatam Sofer                                  | none       | Responsa/Acharonim                          |  11,215 |     10,853 |
| Toldot Yaakov Yosef                                    | none       | Chasidut/Early Works                        |   9,834 |      8,926 |
| Sefer HeArukh                                          | none       | Reference/Dictionary                        |   8,377 |      8,375 |
| Responsa Rav Pealim                                    | none       | Responsa/Acharonim                          |   6,427 |      6,300 |
| Ohr Zarua                                              | none       | Halakhah/Rishonim                           |   6,100 |      5,700 |
| Reshit Chokhmah                                        | none       | Kabbalah/Other Kabbalah Works               |   5,216 |      4,945 |
| Be'er Mayim Chaim                                      | none       | Chasidut/Other Chasidut Works               |   4,537 |      4,521 |
| Agra DeKala                                            | none       | Chasidut/Other Chasidut Works               |   4,489 |      3,034 |
| Leshon Chakhamim                                       | none       | Liturgy/Other Liturgy Works                 |   4,445 |      3,411 |
| Responsa Benei Banim                                   | none       | Responsa/Modern                             |   4,243 |      3,082 |
| Midrash Tannaim on Deuteronomy                         | none       | Midrash/Halakhah                            |   3,984 |      2,184 |
| Mei HaShiloach                                         | none       | Chasidut/Izhbitz                            |   3,563 |      2,637 |
| Arvei Nachal                                           | none       | Chasidut/Other Chasidut Works               |   3,398 |      3,394 |
| Ben Porat Yosef                                        | none       | Chasidut/Early Works                        |   3,223 |      2,077 |
| Bat Ayin                                               | none       | Chasidut/Other Chasidut Works               |   2,916 |      2,793 |
| Responsa Maharashdam                                   | none       | Responsa/Acharonim                          |   2,782 |      2,698 |
| Tzofnat Paneach                                        | none       | Chasidut/Early Works                        |   2,733 |      2,680 |
| Shem HaGedolim, Maarekhet Sefarim                      | none       | Reference/Encyclopedic Works/Shem HaGedolim |   2,489 |      2,220 |
| Ta'amei HaMinhagim                                     | none       | Halakhah/Acharonim                          |   2,485 |      2,466 |
| Shaleach Teshalach                                     | none       | Halakhah/Modern                             |   2,459 |      1,271 |
| Beit Aharon                                            | none       | Chasidut/Other Chasidut Works               |   2,398 |      2,263 |
| Ohr Yisrael                                            | none       | Musar/Acharonim                             |   2,318 |      1,826 |
| Bnei Yissaschar                                        | none       | Chasidut/Other Chasidut Works               |   2,128 |      1,996 |
| Teshuvot HaRosh                                        | none       | Responsa/Rishonim                           |   2,112 |      1,108 |
| Be'er Yitzchak                                         | none       | Responsa/Acharonim                          |   2,088 |      1,989 |
| Yismach Moshe                                          | none       | Chasidut/Other Chasidut Works               |   2,015 |      2,011 |
| Gevurot Hashem                                         | none       | Jewish Thought/Acharonim/Maharal            |   1,992 |      1,878 |
| Peri Tzadik                                            | none       | Chasidut/R' Tzadok HaKohen                  |   1,932 |      1,847 |
| Ohr HaTzafun                                           | none       | Musar/Modern                                |   1,894 |      1,619 |
| Mareh Yechezkel on Torah                               | none       | Chasidut/Other Chasidut Works               |   1,724 |      1,694 |
| Terumat HaDeshen                                       | none       | Responsa/Rishonim                           |   1,592 |      1,575 |
| Teshuvot HaRivash                                      | none       | Responsa/Rishonim                           |   1,591 |      1,572 |
| Ketonet Pasim                                          | none       | Chasidut/Early Works                        |   1,587 |      1,517 |
| Teshuvot HaRadbaz Volume 1                             | none       | Responsa/Acharonim/Radbaz                   |   1,366 |      1,352 |
| Imrei Binah                                            | none       | Jewish Thought/Acharonim                    |   1,360 |      1,350 |
| Halakhot Ketanot                                       | none       | Responsa/Acharonim                          |   1,304 |        669 |
| Sod Yesharim                                           | none       | Chasidut/Izhbitz                            |   1,296 |      1,258 |
| Beit Yaakov on Torah                                   | none       | Chasidut/Izhbitz                            |   1,294 |        653 |
| Zera Kodesh                                            | none       | Chasidut/Other Chasidut Works               |   1,267 |      1,205 |
| Machzor Rosh Hashanah Edot HaMizrach                   | none       | Liturgy/High Holidays                       |   1,248 |        827 |
| Sefer HaBachur                                         | none       | Reference/Grammar                           |   1,204 |        805 |
| Chayyim VaChesed                                       | none       | Chasidut/Other Chasidut Works               |   1,166 |      1,127 |
| Teshuvot Rabbi Akiva Eiger Tinyana                     | none       | Responsa/Acharonim                          |   1,107 |        914 |
| Ahavat David                                           | none       | Musar/Acharonim                             |   1,077 |      1,051 |
| Olat Reiyah                                            | none       | Jewish Thought/Modern/Rav Kook              |   1,047 |        922 |
| Od Yosef Chai; Halakhot                                | none       | Halakhah/Acharonim                          |   1,024 |        991 |
| Parashat Derakhim                                      | none       | Jewish Thought/Acharonim                    |   1,021 |        942 |
| Machzor Yom Kippur Edot HaMizrach                      | none       | Liturgy/High Holidays                       |     982 |        694 |
| Maor VaShemesh                                         | none       | Chasidut/Other Chasidut Works               |     925 |        911 |
| Degel Machaneh Ephraim                                 | none       | Chasidut/Other Chasidut Works               |     887 |        849 |
| Yesod VeShoresh HaAvodah                               | none       | Musar/Acharonim                             |     886 |        629 |
| Avodat Yisrael                                         | none       | Chasidut/Other Chasidut Works               |     760 |        564 |
| Sifrei Zuta                                            | none       | Midrash/Halakhah                            |     726 |        672 |
| Sha'ar HaHakdamot                                      | none       | Kabbalah/Arizal and Chaim Vital             |     722 |        691 |
| Ohev Yisrael                                           | none       | Chasidut/Other Chasidut Works               |     719 |        644 |
| Kerakh shel Romi                                       | none       | Responsa/Acharonim                          |     710 |        647 |
| Teshuvot Maharil                                       | none       | Responsa/Rishonim                           |     710 |        504 |
| Admat Kodesh                                           | none       | Responsa/Acharonim                          |     697 |        695 |
| Teshuvot HaRadbaz Volume 4                             | none       | Responsa/Acharonim/Radbaz                   |     690 |        678 |
| Teshuvot HaRadbaz Volume 3                             | none       | Responsa/Acharonim/Radbaz                   |     668 |        612 |
| Teshuvot haRashba Meyuchas LehaRamban                  | none       | Responsa/Rishonim/Rashba                    |     653 |        553 |
| Ohr LaShamayim                                         | none       | Chasidut/Other Chasidut Works               |     644 |        637 |
| Derekh Hashem                                          | none       | Jewish Thought/Acharonim                    |     636 |        483 |
| Teshuvot HaRadbaz Volume 5                             | none       | Responsa/Acharonim/Radbaz                   |     600 |        593 |
| Teshuvot HaRadbaz Volume 2                             | none       | Responsa/Acharonim/Radbaz                   |     591 |        583 |
| Teshuvot HaRambam                                      | none       | Responsa/Rishonim/Rambam                    |     571 |        516 |
| Teshuvot HaRadbaz Volume 6                             | none       | Responsa/Acharonim/Radbaz                   |     562 |        560 |
| Divrei Emet                                            | none       | Chasidut/Other Chasidut Works               |     561 |        282 |
| Ohr HaMeir                                             | none       | Chasidut/Other Chasidut Works               |     552 |        307 |
| Be'er HaGolah                                          | none       | Jewish Thought/Acharonim/Maharal            |     536 |        518 |
| Maharach Or Zarua Responsa                             | none       | Responsa/Rishonim                           |     534 |        431 |
| Teshuvot Rabbi Akiva Eiger HaChadashot                 | none       | Responsa/Acharonim                          |     496 |        410 |
| Sheiltot d'Rav Achai Gaon                              | none       | Halakhah/Rishonim                           |     483 |        440 |
| Torat HaAdam                                           | none       | Halakhah/Rishonim                           |     481 |        391 |
| Ohr Zarua LaTzadik                                     | none       | Chasidut/R' Tzadok HaKohen                  |     480 |        456 |
| Midrash Pinchas                                        | none       | Chasidut/Other Chasidut Works               |     473 |        451 |
| Orot HaKodesh                                          | none       | Jewish Thought/Modern/Rav Kook              |     461 |        429 |
| Em HaBanim Semecha                                     | none       | Jewish Thought/Modern                       |     456 |        398 |
| Cheshbon HaNefesh                                      | none       | Musar/Acharonim                             |     451 |        345 |
| Sha'arei Ephraim                                       | none       | Halakhah/Acharonim                          |     440 |        439 |
| Sha'ar Ruach HaKodesh                                  | none       | Kabbalah/Arizal and Chaim Vital             |     430 |        416 |
| Sefer HaParnas                                         | none       | Halakhah/Rishonim                           |     428 |        428 |
| Mekhilta DeRabbi Shimon Ben Yochai                     | none       | Midrash/Halakhah                            |     413 |        392 |
| Kad HaKemach                                           | none       | Musar/Rishonim                              |     403 |        390 |
| The Improvement of the Moral Qualities                 | none       | Musar/Rishonim                              |     390 |        197 |
| Ptil Tekhelet                                          | none       | Halakhah/Acharonim                          |     343 |        335 |
| Takanat HaShavin                                       | none       | Chasidut/R' Tzadok HaKohen                  |     340 |        339 |
| Dover Tzedek                                           | none       | Chasidut/R' Tzadok HaKohen                  |     337 |        306 |
| Sha'ar HaMitzvot                                       | none       | Kabbalah/Arizal and Chaim Vital             |     328 |        327 |
| Shulchan Shel Arba                                     | none       | Halakhah/Rishonim                           |     321 |        171 |
| Tiferet Yosef                                          | none       | Chasidut/Izhbitz                            |     321 |        219 |
| Klein Dictionary                                       | none       | Reference/Dictionary                        |     308 |        189 |
| Chiddushei HaRim on Torah                              | none       | Chasidut/Other Chasidut Works               |     300 |        276 |
| Shomer Emunim                                          | none       | Kabbalah/Other Kabbalah Works               |     287 |        155 |
| Teshuvot Maharik                                       | none       | Responsa/Rishonim                           |     287 |        246 |
| Maggid Devarav leYaakov                                | none       | Chasidut/Early Works                        |     284 |        233 |
| Megalleh Amukkot on Parashat VaEtchanan                | none       | Kabbalah/Other Kabbalah Works               |     280 |        275 |
| Derashat Shabbat HaGadol                               | none       | Jewish Thought/Acharonim/Maharal            |     271 |        271 |
| Irin Kadishin                                          | none       | Chasidut/Other Chasidut Works               |     267 |        207 |
| Midrash Yelamdenu, Selections from Yalkut Talmud Torah | none       | Midrash/Aggadah                             |     260 |        187 |
| Derush al HaTorah                                      | none       | Jewish Thought/Acharonim/Maharal            |     257 |        257 |
| Sha'agat Aryeh HaChadashot                             | none       | Responsa/Acharonim                          |     257 |        255 |
| Sefer HaHiggayon                                       | none       | Jewish Thought/Acharonim                    |     250 |        232 |
| Kometz HaMinchah                                       | none       | Chasidut/R' Tzadok HaKohen                  |     215 |        213 |
| Machshavot Charutz                                     | none       | Chasidut/R' Tzadok HaKohen                  |     213 |        204 |
| A Dictionary of the Talmud                             | none       | Reference/Dictionary                        |     191 |        165 |
| Yisrael Kedoshim                                       | none       | Chasidut/R' Tzadok HaKohen                  |     189 |        188 |
| Issur VeHeter LeRashi                                  | none       | Halakhah/Rishonim                           |     176 |         92 |
| Sichat Malakhei HaSharet                               | none       | Chasidut/R' Tzadok HaKohen                  |     176 |        166 |
| Likkutei Maamarim                                      | none       | Chasidut/R' Tzadok HaKohen                  |     171 |        167 |
| Resisei Layla                                          | none       | Chasidut/R' Tzadok HaKohen                  |     161 |        148 |
| Responsa Maharam of Padua                              | none       | Responsa/Acharonim                          |     140 |        139 |
| Midrash Lekach Tov on Ruth                             | none       | Midrash/Aggadah/Midrash Lekach Tov          |     132 |        126 |
| Ner Mitzvah                                            | none       | Jewish Thought/Acharonim/Maharal            |     130 |         87 |
| Irin Kadishin Tinyana                                  | none       | Chasidut/Other Chasidut Works               |     125 |        117 |
| Irin Kadishin Tlita'a                                  | none       | Chasidut/Other Chasidut Works               |     115 |        110 |
| Imrei Shefer                                           | none       | Chasidut/Other Chasidut Works               |     107 |         81 |
| Yakar MiPaz                                            | none       | Chasidut/Other Chasidut Works               |      78 |         70 |
| Divrei Soferim                                         | none       | Chasidut/R' Tzadok HaKohen                  |      67 |         62 |
| Ma'amar Torat HaBayit                                  | none       | Musar/Acharonim                             |      66 |         65 |
| Chazeh Hatenufa                                        | none       | Responsa/Acharonim                          |      64 |         64 |
| Poked Akarim                                           | none       | Chasidut/R' Tzadok HaKohen                  |      61 |         58 |
| Dina DeGarmei                                          | none       | Halakhah/Rishonim                           |      41 |         22 |
| Divrei Chalomot                                        | none       | Chasidut/R' Tzadok HaKohen                  |      36 |         30 |
| Et HaOchel                                             | none       | Chasidut/R' Tzadok HaKohen                  |      19 |         16 |
| Sichat Shedim                                          | none       | Chasidut/R' Tzadok HaKohen                  |      16 |         15 |
| Kitzur Sefer Haredim of Rabbi Elazar Azcari            | none       | Halakhah/Sifrei Mitzvot                     |      15 |         13 |

## Result after the reload

- Widened candidate indexes (bucket B, unflagged commentaries): 1,775, 615,700 strings in scope.
- Bucket D (dash form split, `DASH_DH_SPLIT`): 88 indexes, 170,801 dash-form strings in scope.
- Strings split with a dibbur hamatchil: 1,342,889 (flagged nodes 859,133, other nodes 483,756); before the widening 802,978, all in flagged nodes. Strings kept as raw HTML: 1,838.

## What stops fitting

An edition has one (close, separator) pair, chosen by majority over all its candidate strings, bold and dash forms
competing. Measured on this load:

- **Bold widening alone** (before the dash rule, same database): splits went from 802,978 to 1,269,043 (+466,120 in
  the widened indexes). 55 strings under flagged nodes stopped splitting: the pair of one edition, "Alshich on Five
  Megillot, Warsaw, 1862" [he], moved from (`''`, ` `) to (`. `, `''`) once its unflagged works joined the count.
- **Dash rule**: 161,966 dash-form strings are split (counter `dash_dh_splits`), but bold-start strings that were split
  before now are not, because the edition's pair became the dash pair: 1,342,889 split in all, of which 1,180,923 bold
  form against 1,269,043 with the bold widening only, so **88,120 bold-form splits are lost**. Almost all of it is one
  edition: "Vilna Edition" [he] (784 works; 137,872 dash-form candidate strings, mostly Rashi on the Talmud, against
  42,069 strings of its best bold pair, e.g. other Vilna commentaries); the others are "eu5 text" (29), "Ibn Ezra on
  Lamentations -- Wikisource" (3) and "On Your Way" (1). Those strings stay unsplit with their bold as an ordinary
  style, so their rendering is unchanged; only the split is lost.
- Keeping both would need a second, form-specific pair on EDITION (for example `dash_dibbur_hamatchil_separator`),
  which the owner's "no per-edition setting" ruling excludes for now: **needs a ruling**. `DASH_DH_SPLIT = False`
  restores the bold-widening result exactly.
