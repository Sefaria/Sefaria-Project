# Inline markup in `texts`: census, decomposition design, round-trip, footnotes, dibbur hamatchil, marked_up_text_chunks

Read-only analysis (Mongo `sefaria` @ localhost, 2026-11-22). Nothing in Mongo or the repo was modified.
Scripts in `scripts/` next to this file: `census.py`, `mk.py` (the prototype), `roundtrip.py`, `fn_dh.py`, `anchors.py`, `dhcoll.py`, `mutc.py`, `mutc2.py`. Raw results: `census.json`, `roundtrip.json`, `fn_dh.json`, `anchors.json`, `dhcoll.json`, `mutc.json`, `mutc2.json`, `sample_strata.json`.

Labels. **[full]** = all 11,723 `texts` docs / 5,170,625 string leaves scanned one doc at a time with a regex tokenizer. **[sample]** = round trip: 1,150 of 11,727 versions, 43 strata (top category x he/en/other, about 2.2*sqrt(stratum size), min 6 per stratum), at most 3,000 random strings per version = 438,217 strings (427,674 non-empty, 217,287 containing `<`). The stratified sample over-represents small categories, so these are per-sample rates, not corpus-weighted. **[inferred]** = reasoning, not measured. Language = `actualLanguage` (fallback `language`) bucketed he / en / other.

---

## 1. Census [full]

Strings: 5,170,625 leaves, 5,088,029 non-empty; 2,686,012 (52.8%) contain a tag. he 3,836,533 non-empty / 2,152,360 with tags; en 878,410 / 419,054; other 373,086 / 114,598.

### 1.1 Tag families (occurrences / segments)

| Tag      | occurrences | segments  | he occ    | en occ    | other occ |
| -------- | ----------- | --------- | --------- | --------- | --------- |
| `b`      | 4,069,952   | 2,173,839 | 2,997,141 | 1,033,912 | 38,899    |
| `i`      | 1,948,787   | 517,597   | 651,060   | 1,103,772 | 193,955   |
| `small`  | 906,942     | 293,282   | 674,597   | 65,884    | 166,461   |
| `br`     | 598,508     | 242,480   | 345,341   | 246,548   | 6,619     |
| `sup`    | 545,903     | 252,742   | 141,213   | 266,591   | 138,099   |
| `span`   | 146,215     | 53,421    | 15,133    | 61,756    | 69,326    |
| `big`    | 131,563     | 103,943   | 130,092   | 1,470     | 1         |
| `strong` | 40,582      | 39,374    | 29,798    | 10,783    | 1         |
| `a`      | 39,124      | 17,416    | 7,783     | 31,341    | 0         |
| `em`     | 16,968      | 3,322     | 512       | 16,408    | 48        |
| `img`    | 2,704       | 1,710     | 1,299     | 111       | 1,294     |
| `u`      | 2,012       | 1,270     | 1,265     | 747       | 0         |
| `sub`    | 395         | 102       | 0         | 303       | 92        |

These 13 are exactly the whitelist `ALLOWED_TAGS_IN_ABSTRACT_TEXT_RECORD` in `sefaria/constants/model.py`. A further 129 "tags" are prose in angle brackets (`<the ...>`, `<as ...>`, `<variant ...>`, `<folio>`, `<xref>`, `<italic>`, `<ftnote>`): data errors, counted as malformed.

### 1.2 Attributes and classes

| Construct                                             | Count                                                                                                                                                                                                                                                                                   | Notes                                                                                                                                                                                                           |
| ----------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `sup class="footnote-marker"`                         | 535,472 (en 261,996; he 137,203; other 136,273)                                                                                                                                                                                                                                         | label text, see section 4                                                                                                                                                                                       |
| `i class="footnote"`                                  | 535,821 (en 263,134; he 137,327; other 135,360)                                                                                                                                                                                                                                         | body = note text, may contain markup                                                                                                                                                                            |
| `sup class="endFootnote"`                             | 1,920 (en)                                                                                                                                                                                                                                                                              | older form, no `i.footnote` partner                                                                                                                                                                             |
| `i class="instruction"`                               | 5,275 en + 2,789 he                                                                                                                                                                                                                                                                     | has content (a range): 840 of 840 sampled                                                                                                                                                                       |
| `i data-commentator`                                  | 487,702 he + 4,763 en                                                                                                                                                                                                                                                                   | **always empty** (17,857 of 17,857 sampled): a point anchor. Attribute sets: (`data-commentator`,`data-order`) 78%; + `data-label` 14%; (`data-commentator`,`data-label`) 8%. `data-label` values `⚬`, א, ב ... |
| `i data-overlay` + `data-value`                       | 11,133 he                                                                                                                                                                                                                                                                               | empty point, page break. Values `Vilna Pages` 9,789; `Venice Columns` 1,042; `Venice Pages` 281; `Venice Lines` 21                                                                                              |
| `a class="refLink" href data-ref`                     | 31,314 en + 1,451 he; plus about 6k he `a` with `href data-ref` and no class                                                                                                                                                                                                            | range. `data-scroll-link` 1,295 he; `dir` 167 en; `data-ven`/`data-vhe` allowed by whitelist                                                                                                                    |
| `span class`                                          | `poetry indentAll` 25.8k, `font1` 11.8k, `it-text` 4k, `poetry indentAllDouble` 3.8k, `mediumGrey` 3.3k, `grey` 0.8k, `rtl` 252, `underline` 81; he MAM: `mam-spi-samekh` 1,982, `mam-spi-pe` 1,570, `mam-kq-q/-k/-kq` about 1,050 each, `mam-kq-trivial` 130, `mam-implicit-maqaf` 109 | range styles                                                                                                                                                                                                    |
| `span dir`                                            | 69,325 other (68.9k rtl), 5,012 en, 2,475 he                                                                                                                                                                                                                                            | direction islands                                                                                                                                                                                               |
| `span style=`                                         | 4                                                                                                                                                                                                                                                                                       | not in whitelist; curly-quoted junk                                                                                                                                                                             |
| `img src [alt] [class="image-in-text"]`               | 2,704                                                                                                                                                                                                                                                                                   | `src` mostly distinct                                                                                                                                                                                           |
| `br`                                                  | 598,508                                                                                                                                                                                                                                                                                 | void; `<br>` 598.4k, `<br/>` 49                                                                                                                                                                                 |
| tables, `p`, `div`, `ul/li`, `hr`, headings, comments | 0                                                                                                                                                                                                                                                                                       | never occur                                                                                                                                                                                                     |

### 1.3 Nesting

Max depth per tagged segment: 0 (only `br`/`img`) 43,688; 1: 2,446,541; 2: 180,988; 3: 14,085; 4: 643; 5: 55; 6: 11; 8: 1.
Frequent parent>child pairs (occurrences): `i>i` 231k (italics inside a footnote `i`), `b>i` 62k, `i>b` 46k, `i>span` 46k, `small>i` 43k, `small>br` 36k, `i>br` 36k, `i>a` 29.7k, `small>small` 22k, `a>i` 19.8k, `big>strong` 18k, `small>b` 17.8k, `i>em` 11.8k, `b>br` 11.7k, `b>big` 11k, `b>small` 8.9k, `b>sup` 8.3k, `strong>big` 8.1k.

### 1.4 Entities, raw `&` and `<`

| Item                                        | en                  | he                  | other         |
| ------------------------------------------- | ------------------- | ------------------- | ------------- |
| `&amp;` occ / segs                          | 2,077 / 838         | 231 / 159           | 3,568 / 3,255 |
| `&lt;` / `&gt;` occ                         | 9,467 / 9,527       | 6,641 / 7,083       | 143 / 143     |
| `&nbsp;`                                    | 0                   | 22,041 (3,640 segs) | 0             |
| `&thinsp;`                                  | 0                   | 2,791 (2,094 segs)  | 0             |
| `&lrm;`                                     | 21,686 (1,023 segs) | 0                   | 0             |
| `&#x003E;`                                  | 0                   | 0                   | 1             |
| segments with raw `&` not part of an entity | 753                 | 92                  | 3             |
| stray `<` in text (occ)                     | 58                  | 56                  | 15            |
| stray `>` in text (occ)                     | 60                  | 70                  | 272           |
| uppercase tag-name occurrences              | 231                 | 281                 | 1             |

Attribute quoting: double quotes except single-quoted 1,009 (other, footnote `sup`/`i`) + 37 he; unquoted 19 (`span`, `i`).

### 1.5 Malformed HTML: 2,014 segments = 0.040% of non-empty (en 539, he 960, other 515)

| Kind                                                     | en segs | he segs | other segs | total segs (occurrences) |
| -------------------------------------------------------- | ------- | ------- | ---------- | ------------------------ |
| unclosed tag at end of string                            | 204     | 429     | 58         | 691 (797)                |
| misnested close (`<b><i></b></i>`)                       | 198     | 206     | 2          | 406 (428)                |
| stray close, no opener (`</i>`)                          | 330     | 532     | 458        | 1,320 (2,045)            |
| stray `<` in text                                        | 57      | 52      | 13         | 122                      |
| stray `>` in text (valid HTML; not counted as malformed) | 58      | 58      | 115        | 231                      |

Examples: Ibn Ezra on Genesis (`...of him</i>.</i> as in ...`, a stray closer); Rashba on Shabbat (`</b>` closing an unopened bold); Tamid (`<big><strong>..</big></strong>`).

---

## 2. Proposed classification into STYLES / NOTES / ANCHORS (+ other)

Common rule: every span lives in the offset space of **one string**: a segment string or a note-body string. A note body is a STRING of its own and can have its own STYLES/ANCHORS. Offsets are characters of the plain text. Each span also needs `seq` (document order) and `depth` (nesting level), because equal ranges and empty spans are otherwise ambiguous.

**STYLES** (range, no identity): `b`, `i`, `small`, `big`, `strong`, `em`, `u`, `sub`, `sup` without a footnote class, `span` (classes `poetry indentAll`, `indentAllDouble`, `font1`, `it-text`, `mediumGrey`, `grey`, `underline`, `mam-*`, `rtl`), `span dir=`, `i class="instruction"`.
Columns: `string_id`, `start`, `end`, `seq`, `depth`, `tag` (enum; keep `strong` vs `b` and `em` vs `i` distinct since they render differently), `css_class` (null), `dir` (null), `attrs_raw` (null; section 3), `unclosed` bool.

**NOTES** (footnotes: a point plus a body string): `sup.footnote-marker` + `i.footnote` pair (535k) and legacy `sup.endFootnote` (1,920, marker only).
Columns: `string_id`, `offset`, `seq`, `marker_label` (text: `1`, `a`, `*`, `א)`, `(3)`, `iv,2`), `body_string_id` (a STRING with its own styles/anchors), `kind` (footnote | endFootnote), `attrs_raw` (null).
The label must be stored: it equals the in-segment ordinal in only 14% of en and 7% of he notes (numbering runs across the chapter), and 26% of he labels are not digits.

**ANCHORS** (a point or range that something hangs on; has identity and a target):

| anchor kind                                                                                                                                                            | source                                       | shape                                                                                                                 | payload                                 |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- | --------------------------------------- |
| `commentator`                                                                                                                                                          | `i data-commentator data-order [data-label]` | point                                                                                                                 | commentator title, order, label         |
| `overlay`                                                                                                                                                              | `i data-overlay data-value`                  | point                                                                                                                 | overlay name, value (page/column id)    |
| `citation`                                                                                                                                                             | `a class="refLink" href data-ref [...]`      | range                                                                                                                 | target ref, href, ven/vhe, scroll flag  |
| `linker-citation` / `named-entity` / `category`                                                                                                                        | `marked_up_text_chunks` spans                | range                                                                                                                 | ref, topic slug, category path, deleted |
| `dh`                                                                                                                                                                   | dibbur hamatchil                             | range                                                                                                                 | `sep`, `bold` flag (section 5)          |
| Columns: `string_id`, `start`, `end` (= start for a point), `seq`, `depth`, `kind` (enum), `target_ref` (null), `topic_slug` (null), `payload` jsonb, `source` (inline | linker                                       | dh), `attrs_raw` (null). Indexes: (`kind`,`target_ref`), (`topic_slug`) for reverse lookups, (`string_id`) for reads. |

**Fits none of the three**:

- `br` (598k, void point): row with `tag='br'`, `start=end`, in STYLES (or a generic point table). A `\n` in the plain text is not equivalent (`<br>` vs `<br/>` vs literal newlines already in the data).
- `img` (2,704): point row `tag='img'` with `src`, `alt`, `class` in `payload`/`attrs_raw`.
- tables, lists, `p`, `div`, comments: absent; the raw-HTML fallback absorbs any newcomer.
- stray/pseudo constructs (`<the ...>`, stray closers, misnest; about 1,700 to 2,000 strings): raw fallback.

[inferred] One physical `SPAN` table with `kind` = style | note | anchor | point is simpler than three: three tables cost a UNION per read. The classification is a lossless relabelling of the generic spans produced by `mk.py`.

---

## 3. Prototype and measured round trip [sample]

`scripts/mk.py`: `decompose(html) -> (plain, spans, overrides)`, `recompose(plain, spans, overrides, mode)`.

- Regex tokenizer (handles `>` inside quoted attributes), tree build; stray/misnested closers raise `Malformed` (fallback); tags unclosed at end of string kept with `u=1`.
- Text runs are entity-decoded. Canonical re-encoding is only `& < >` to `&amp; &lt; &gt;`; a run whose original form differs is stored as an **override** `[start,end,raw_run]`.
- Footnote pair (`sup.footnote-marker` immediately followed by `i.footnote`, canonical attributes) becomes one point span with `marker` and a recursively decomposed `body`. Marker and body leave the segment's plain text.
- `mode='norm'`: tag name + attribute pairs, double quotes, lowercase, `<br>`, canonical escapes, no overrides. `mode='full'`: additionally `r` (original attribute string incl. the `/` of self-closing forms), `n` (original name case), overrides.

Results: 438,217 strings, 427,674 non-empty, 217,287 with `<`, 26,359 with at least one footnote span. Plain strings are trivially exact.

|                                          | he                | en               | other            | all                   |
| ---------------------------------------- | ----------------- | ---------------- | ---------------- | --------------------- |
| non-empty                                | 291,488           | 84,719           | 51,467           | 427,674               |
| exact, **norm** mode                     | 290,606 (99.70%)  | 84,687 (99.96%)  | 51,285 (99.65%)  | 426,578 (**99.744%**) |
| exact, **full** mode                     | 291,478 (99.997%) | 84,702 (99.980%) | 51,453 (99.973%) | 427,633 (**99.990%**) |
| exact full, without unclosed-tag support | 291,470           | 84,685           | 51,445           | 427,600 (99.983%)     |
| `Malformed` (fallback)                   | 10                | 16               | 13               | 39                    |
| decomposed but recompose differs         | 0                 | 1                | 1                | 2                     |

**Fallback share (raw HTML needed) = 41 / 427,674 = 0.0096% of non-empty strings (0.019% of tagged ones) in the sample.** Census bound (all data): 2,014 malformed segments = 0.040%, but that includes stray `<` (handled by overrides) and unclosed-at-end (handled by `u=1`); the real fallback (stray closer or misnest) is about 1,700 segments, about 0.033% of 5.09M.

Norm-mode failures by cause (sample counts) and fix:

| Cause                                                                           | Count                | Fix                                                                        |
| ------------------------------------------------------------------------------- | -------------------- | -------------------------------------------------------------------------- |
| `&nbsp;` in text (he)                                                           | 584 segs             | override (or add `nbsp` to the canonical set): store a little more         |
| other named entities decoded to a char (`&thinsp;`, `&lrm;`)                    | 315                  | override (U+200E may also occur literally, so raw form must be remembered) |
| raw `&`, stray `<`, raw `>` in text                                             | 25 he, 3 other, 2 en | override                                                                   |
| single-quoted attributes (`class='footnote'`)                                   | 163 (other)          | `attrs_raw`                                                                |
| uppercase tag names                                                             | 13 (en)              | `n`                                                                        |
| self-closing non-void (`<b/>`), unquoted/odd attributes                         | 8 (he)               | `attrs_raw`                                                                |
| unclosed at end                                                                 | 33                   | `unclosed` flag                                                            |
| `</i >` closer with whitespace (Chullin); `</small bless you:` malformed closer | 2                    | not derivable: raw fallback (or store closer text)                         |
| stray/misnested closers                                                         | 39                   | **raw fallback**                                                           |

So about 0.26% of strings need an extra stored value (`attrs_raw`, override, flag) and about 0.01% need raw HTML. Spans per tagged string: 569,324 / 217,287 = 2.6 (mostly `b`, `br`).
Caveat: tested against the stored string, not bleach-sanitised API output [inferred: stored = served for `default` format; `text_only`/`strip_only_footnotes` formats are post-processing on the recomposed string].

---

## 4. Footnotes [full]

|                                        | en                | he                | other             | total             |
| -------------------------------------- | ----------------- | ----------------- | ----------------- | ----------------- |
| segments with a footnote               | 97,778            | 86,498            | 65,561            | 249,837           |
| footnotes (`i.footnote`)               | 262,275           | 137,283           | 133,445           | 533,003           |
| 1 / 2 / 3+ per segment                 | 52% / 17% / 31%   | 70% / 18% / 12%   | 56% / 25% / 19%   | max 40+ / 49 / 57 |
| clean adjacent pair `sup`+`i.footnote` | 260,580           | 137,120           | 132,674           | 530,374 (99.5%)   |
| `i.footnote` without preceding marker  | 1,695             | 163               | 771               | 2,629             |
| marker without following `i.footnote`  | 551               | 25                | 1,676             | 2,252             |
| marker, whitespace, `i.footnote`       | 1                 | 15                | 0                 | 16                |
| segment unparseable (malformed)        | 170               | 23                | 423               | 616               |
| note body contains markup              | 123,970 (47%)     | 17,893 (13%)      | 15,902 (12%)      | 157,765           |
| empty body                             | 64                | 13                | 0                 | 77                |
| footnote nested inside a footnote body | 319               | 8                 | 42                | 369 (0.07%)       |
| body length median / p90 / max (chars) | 70 / 343 / 15,194 | 73 / 527 / 34,992 | 53 / 188 / 32,037 |                   |

Attribute forms: canonical `class="footnote-marker"` / `class="footnote"` except single-quoted (1,009 pairs in other), about 40 curly/straight-quote class values, `footnoe`, `footnote footnote`, `FOOTNOTE`, `footnotes` (a handful each).
Marker label vs in-segment ordinal: equal 14% en / 7% he / 5% other; digits but different 78% / 67% / 92% (numbering continues across segments); non-digit 7% / 26% / 4% (`a b c`, `*` 1,825 en + 7,108 he, `∞`, `❖`, `△`, `☉`, Hebrew letters, `א)`, `(1)`, roman numerals, `iv,2`, `הגה"ה`).
Body markup (occurrences): en `i` 101k, `a.refLink` 21k, `br` 10.7k, `b` 7.7k, `span` 5k, `em` 2.4k; he `b` 11k, `br` 6.5k, `i` 1.2k, `small` 459; other `span` 14.5k (dir=rtl), `i` 2.4k, `small` 426. Notes mostly sit at top level of the segment (251,948 of 262,275 en); the rest inside `b` (7.2k), `span.poetry` (1.3k), `small` (750).
Design consequence: a note body is a first-class STRING with its own STYLES and refLink ANCHORS (21k in en). Nested notes (369) can be allowed by recursion (the prototype recurses) or sent to raw fallback. `normalization.py` `fn-marker` treats `sup class="endFootnote|itag"` as footnote-like markers too.

---

## 5. Dibbur hamatchil

### 5.1 How `dibur_hamatchils` is built (code)

- `sefaria/helper/linker_index_converter.py`, class at line 225. `add_all_dibur_hamatchils()` does `db.dibur_hamatchils.delete_many({})`, then for each index walks the **primary he version** (`VersionSet({"title","language":"he"})[0]`) and for each segment calls `get_dh(text, node.diburHamatchilRegexes)`.
- `get_dh` applies the regexes **cumulatively** (group 1 of each match feeds the next); default list `["^<b>(.+?)</b>", "^(.+?)[\\-–]"]`; the result is stripped, NFKD-normalised, cantillation and vowels removed, `[.,:;\-–]` deleted, then cut to the **first 5 words**. Doc = `{dibur_hamatchil, container_refs, ref}`.
- `rebuild_index_dibur_hamatchils(index)` rebuilds one index (linker editor; celery `rebuild_dibur_hamatchils`, `helper/linker_editor.py:433`, `helper/linker/tasks.py:1160`). Consumer: `model/linker/referenceable_book_node.py:487` (collection `dibur_hamatchils`) to resolve "Rashi on X, d"h ..." references.
- Schema config: `diburHamatchilRegexes` and `isSegmentLevelDiburHamatchil` on nodes (`schema.py:1198/1233/1627`).
- Size: **1,068,507 docs** across 2,807 indexes (top: Etz Yosef on Bereishit Rabbah 9,374; Rashi on Shabbat 8,729; Rashi on Chullin 7,509). It is a **derived search key**: normalised, unvocalised, at most 5 words (20k sample: 1 word 5,105; 2: 3,817; 3: 3,219; 4: 2,316; 5: 5,543), so it cannot rebuild the bold run.
- Config census [full]: 2,997 indexes, 3,063 nodes with `diburHamatchilRegexes`, 3,032 nodes `isSegmentLevelDiburHamatchil`. Regex lists: `["^<b>(.+?)</b>"]` 1,811 nodes; `["^<b>(.+?)</b>","^(.+?)[\\-–]"]` 1,098; `["^(.*?)\\."]` 80; `["^(.+?)[\\-–]","^(?:(?:מתני'|גמ')\s?)?(.+)$"]` 37; `["^(.+?)[\\-–]","\\.(.+?)$", ...]` 36; `["^(.+?)[\\-–]"]` 1. So 95% of nodes (2,909 of 3,063) start from `<b>...</b>`; the rest use an unbolded `DH - text` or `DH.` form.

### 5.2 Measured shape of commentary segments [full]

Commentary = Index `dependence == "Commentary"` or `"Commentary"` in categories: 6,875 versions, 2,582,858 non-empty segments (he 2,314,984; en 225,253; other 42,621).

|                                                                                                             | he                | en             | other          |
| ----------------------------------------------------------------------------------------------------------- | ----------------- | -------------- | -------------- |
| segments starting `<b>` at char 0                                                                           | 1,439,155 (62.2%) | 78,486 (34.8%) | 33,209 (77.9%) |
| whitespace then `<b>`                                                                                       | 31,959            | 137            | 0              |
| `<b>` never closed                                                                                          | 0                 | 0              | 0              |
| bold run contains nested tags                                                                               | 7,555             | 8,795          | 265            |
| whole segment is the bold run                                                                               | 12,417            | 1,285          | 1              |
| a further `<b>` later in the segment                                                                        | 126,797           | 7,685          | 72             |
| bold run length (words) median / p90 / p99                                                                  | 3 / 7 / 18        | 6 / 23 / 81    | 4 / 9 / 15     |
| not bold-start but matches `^.{1,80}?\s*[-–—]\s` (unbolded DH form; **inferred** mostly DH, may over-count) | 206,668           | 32,138         | 424            |

Last char inside the bold run: he word 749,787 / `.` 604,946 / `:` 58,428 / `,` 24,631 / `–` 995; en word 37,462 / `.` 32,973 / `:` 5,768 / `,` 1,467; other `.` 31,156 / `,` 1,755.
Joint token (punctuation inside bold | text after `</b>`), top: he `.|" "` 593,262; `none|" "` 304,721; `:|" "` 51,620; `none|` directly text about 52k+; `none|". "` 38,760; `,|" "` 24,598; `none|"  "` 11,814; `none|" – "` 8,868; `none|" -  "` 3,408; `.|" — "` 3,204; `none|<br>` text about 15k. en `none|" "` 25,586; `.|" "` 22,805; `.|"  "` 9,246; `:|" "` 4,931; `none|"\n"` 2,726; `,|" "` 1,301; `none|<br><b` 1,112; `none|"—"` 1,007; `none|". "` 806; `none|" -- "` 565; `none|" - "` 283. other `.|"  "` 31,042 (93%).
Finding: " - " as the separator is rare (he 8.9k + 3.4k variants, en 283+565). The usual form is a **period (or colon/comma) inside the bold run followed by a space**. So "Python adds the bold and ' - '" does not match the data; Python would also have to add the `.` inside the bold. Put the trailing punctuation inside the DH range and store only what follows `</b>` as `sep`.

### 5.3 Can DH be a range plus a separator? [numbers measured; fit is inferred]

- **Structure fits every `<b>`-start segment**: anchor `kind=dh`, range `[0,k)` over the plain string (trailing punctuation inside), `sep` = exact text between `</b>` and the rest; nested styles inside the bold become STYLES inside the range. Recompose = `<b>` + html(plain[0:k]) + `</b>` + sep + html(plain[k:]).
- **Per-edition default separator**: share matching the version's dominant (punctuation, sep) token among bold-start segments: he 1,110,561 / 1,439,155 (77.2%; 1,989 of 4,593 versions are 100% uniform, 2,993 are at least 90%); en 61,611 / 78,486 (78.5%; 184 of 537 uniform; 278 at least 90%); other 32,921 / 33,209 (99.1%). Overall 1,205,093 / 1,550,850 = 77.7% of bold-start segments = **46.7% of all commentary segments**. The other 22% need `sep` per string (short text). Per-string `sep` fits 100% of bold-start segments = 1,550,850 (60.0% of commentary).
- Do not fit "bold at 0": 32k he segments with leading whitespace (fits with range start > 0), 239k unbolded dash-form DHs (fits as a range with `bold=false` and `sep=" - "`; +9%), segments with several bold runs (127k he; only the first is DH, later ones stay STYLES). About 69% of commentary segments in total with the `bold` flag [inferred].
- Exactness risk: a bold run at the start that is emphasis, not DH, must not be reclassified by pattern. Store DH as data only for indexes/nodes with `isSegmentLevelDiburHamatchil` (3,032 nodes); other bold runs remain STYLES. The `dibur_hamatchils` collection then becomes a SQL view (first 5 normalised words of the DH range), no regex pass.

---

## 6. `marked_up_text_chunks`

Shape [full]: one doc per (`ref` at segment level, `versionTitle`, `language` en|he); `spans: [{charRange:[a,b], text, type, ref?, topicSlug?, categoryPath?, deleted?}]` (`sefaria/model/marked_up_text_chunk.py`; pkeys ref+versionTitle+language; cascades on index/version title, topic slug, category path). `LinkerOutput` is a debug twin collection.

- 1,414,639 docs (he 1,138,381; en 276,258); 3,139,438 spans, mean 2.22 per doc, max 361.
- Types: `citation` 2,717,771 (+5 `deleted`); `named-entity` 421,662. `quote` and `category` exist in the enum/code, 0 rows. In 3,000 sampled docs: `charRange`,`text`,`type` always; `ref` on the 85% that are citations; `topicSlug` on the 15% that are named entities.
- Largest versions: Vilna Edition 80,556; Davidson English 62,043; Wikisource Talmud Bavli 50,103; Davidson Aramaic 46,671; On Your Way 27,207; Friedberg 26,465.

### Offsets are against the raw stored HTML string [verified]

- Writer: the generator passes `text_chunk.text` (the stored string with tags and footnotes) into `linker.link_with_footnotes(...)`; it normalises footnotes away for the model, then maps ranges back **to the original input** (footnote bodies are linked separately and `align_to_new_doc(..., offset)` places them in the full raw string). `_validate` requires `text[a:b] == span.text` on the raw TextChunk string.
- Verification [sample]: pass 1, 1,500 random chunks, 179 resolvable simple-ref segments: 616 of 616 spans equal the **raw HTML** slice; only 174 of 616 equal the plain-text slice (in tagged segments 448 raw matches vs 6 plain). Pass 2, 6,000 chunks, 622 resolvable segments, 2,650 spans: 0 mismatches against raw HTML. Of those 2,650 spans: 515 (19.4%) contain markup/entities in the span text (e.g. `<i><b>Ze’er Anpin</b></i>`), 64 (2.4%) have unbalanced tags inside (slice cuts a tag), 186 (7.0%) start right after a tag, 257 (9.7%) end right before a tag, about 105 (4%, crude) are inside a footnote body.
- Only simple `Title c:s` refs could be resolved (most Talmud / complex refs were skipped), so this is not a uniform sample of all chunks.

### What the reader does [grep]

- `TextRequestAdapter._format_text` (`sefaria/model/text_request_adapter.py` about 250-320), only for `return_format=wrap_all_entities` (JS `Sefaria.getTextsFromAPIV3(..., 'wrap_all_entities')`, `reader/views.py:769`): loads one chunk per segment ref, then `apply_spans_to_text` **splices `<a class="refLink|namedEntityLink|categoryLink mutc ..." href data-ref data-range="a,b">text</a>` into the raw string** from the last span backwards, skipping a span whose stored `text` no longer equals the slice (stale after an edit until the async task finishes); book-level refs are not linked outside debug.
- Frontend: `TextRange.jsx` handles `a.refLink`, `a.namedEntityLink` (`data-slug`) and `a.mutc` clicks; `data-range` is the key into `Sefaria._linkerOutputMap[sref|lang|charRange]` for the admin/debug popup (`LinkerAdminBox.jsx` selects `a.mutc[data-range=...]`); `ReaderApp.jsx:2566` strips these links on copy.
- `tracker.py:239` regenerates chunks after text edits (celery chain `linker/tasks.py`).

### Fit into ANCHORS, and what breaks with plain-text offsets

Rows (string, start, end, kind, target_ref | topic_slug | category_path, deleted, text snapshot) fit the ANCHORS columns, with `source='linker'`. They are generated, replaceable in bulk per string, and have no HTML until render.
Breakages when offsets go from raw-HTML to plain-text:

1. All 3.14M `charRange`s must be converted raw to plain. 19% contain tags in their text; 2.4% cut through a tag and cannot be a balanced `<a>` around a plain range.
2. **Byte-identical output**: today the `<a>` wraps an exact raw slice, so a tag opening or closing exactly at `start`/`end` is inside or outside the link depending on the raw offset (186 + 257 spans touch a boundary, 16.7%). With plain offsets that boundary is ambiguous; the anchor needs `seq/depth` ordering or an inside/outside affinity flag.
3. Spans in footnote bodies (about 4%) move into the note-body string's own offset space.
4. Writer side: run `link_with_footnotes` per plain string (segment and each note body); the footnote normaliser and `_map_normal_output_to_original_input` become unnecessary, and `_validate` compares against the plain string.
5. Renderer: `apply_spans_to_text` becomes one merge pass over STYLES + NOTES + ANCHORS ordered by (offset, seq). But `data-range` is used as an identifier by the debug UI and `_linkerOutputMap`; the HTML served to the client would change meaning unless the Python layer recomputes the old raw offsets from the recomposed HTML (needed for byte-identical `wrap_all_entities`) [inferred, not prototyped].
6. Benefit: markup-only edits (bold added) no longer shift anchors; only text edits do.

---

## Caveats

- Round-trip is on a stratified sample; census, footnote and DH counts are full-corpus.
- Not tested: bleach-sanitised API output; the mobile/other consumers of `<i data-commentator>`.
- `i data-commentator` was always empty in the sample but the whitelist allows content: allow range form.
- Language bucket `other` carries 135k footnotes and 69k `span dir=rtl` from a few translation corpora; single-quoted class attributes there are the largest norm-mode failure group (163 in sample).
