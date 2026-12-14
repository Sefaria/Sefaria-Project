# Dictionary (lexicon) entries: JSON content, position, slug

Measured on the local Mongo (read-only). Scripts in this folder: `lex1.py` (shapes), `lex2.py` (order), `lex3.py`/`lex5.py` (links), `t1.py` (Ref behaviour). "(inferred)" marks anything read from code rather than measured.

## 1. Lexicons, entry counts, shapes, renderers

`lexicon` has 10 documents; `lexicon_entry` has 108,247 entries (sum matches). Eight lexicons are attached to an index through a `DictionaryNode` (all `nodeType: DictionaryNode`, fields `lexiconName`, `firstWord`, `lastWord`, `headwordMap`; the node is `default: true` in the schema or sits next to ordinary JaggedArray nodes such as Preface, Abbreviations):

| lexicon                                             | index                      | entries | entry class (lexicon.py) / renderer                                                                                                    |
| --------------------------------------------------- | -------------------------- | ------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| Jastrow Dictionary                                  | Jastrow                    | 32,512  | JastrowDictionaryEntry: inherits `DictionaryEntry.as_strings` (lexicon.py:326), overrides `get_sense` (:400), `headword_string` (:409) |
| Klein Dictionary                                    | Klein Dictionary           | 31,111  | KleinDictionaryEntry: `as_strings` inherited, `get_sense` (:426)                                                                       |
| BDB Dictionary                                      | BDB                        | 11,015  | BDBEntry: own `as_strings` (:526), `get_sense` (:496), `headword_string` (:457), `get_alt_headwords` (:492)                            |
| BDB Aramaic Dictionary                              | BDB Aramaic                | 863     | BDBEntry                                                                                                                               |
| Sefer HaShorashim                                   | Sefer HaShorashim          | 2,101   | HebrewDictionaryEntry (base `as_strings`, own `headword_string` :391)                                                                  |
| Animadversions by Elias Levita on Sefer HaShorashim | same name                  | 501     | HebrewDictionaryEntry                                                                                                                  |
| Kovetz Yesodot VaChakirot                           | Kovetz Yesodot VaChakirot  | 1,167   | KovetzYesodotEntry: own `as_strings` (:549)                                                                                            |
| Krupnik Dictionary                                  | A Dictionary of the Talmud | 20,177  | KrupnikEntry: own `as_strings` (:756), `get_content` (:744), binyans/pos helpers                                                       |

Not attached to an index (no `index_title`, no DictionaryNode, no refs to them, only word-form lookups):

| lexicon              | entries | class                                                                                            |
| -------------------- | ------- | ------------------------------------------------------------------------------------------------ |
| BDB Augmented Strong | 8,674   | StrongsDictionaryEntry (base as_strings)                                                         |
| Halachic Terminology | 126     | base `LexiconEntry`: no `as_strings`, no renderer at all (content is a bare `definition` string) |

The class map (`LexiconEntrySubClassMapping`, lexicon.py:760) also lists Jastrow Unabbreviated, Ben Yehuda Dictionary, Rashi Foreign Lexicon; none has a lexicon document or entries in this database. So **8 attached lexicons use 6 distinct render paths** (base, Jastrow, Klein, BDB, Kovetz, Krupnik; Hebrew = base with a different headword string) plus Strong's on the base path.

Content shapes (keys counted over all entries; "senses nest" = senses inside senses):

- Common top-level keys: `_id, headword, parent_lexicon, content` on all. Order/links: `rid` (all except Strong's and Halachic), `prev_hw`/`next_hw` (all attached lexicons; n-1 each), `refs` (Jastrow, Klein, Sefer HaShorashim, Animadversions: one `refs` list per entry; this `refs` field is entry data (inferred: citations); it is not the `links` collection).
- Jastrow (32,512): `rid, refs, content{senses, morphology}, quotes, plural_form (16,933), alt_headwords (19,351), language_code (5,837), language_reference (4,499)`. Sense keys `definition, number (7,565), grammar (4,390), senses (4,043)`; max sense nesting depth 3.
- Klein (31,111): `rid, refs, content{senses, morphology (26,817)}, notes (30,156), derivatives (6,157), language_code (20,106), alt_headwords (673), plural_form (37), morphology (8)`. Sense keys `definition, number, grammar, senses (9,237), plural_form, language_code, morphology, notes, alternative`; depth 3.
- BDB (11,015) and BDB Aramaic (863): `rid, content{senses}, strong_numbers, quotes, GK, TWOT, root, all_cited, brackets, alt_headwords, ordinal, occurrences, headword_suffix, peculiar`. Sense keys `definition, senses (8,034 / 398), num, form, all_cited, note, pre_num, occurrences`; max depth 6 (BDB) and 5 (Aramaic).
- Sefer HaShorashim (2,101) and Animadversions (501): `rid, refs, content{senses:[{definition}]}`; no nesting; depth 2.
- Kovetz Yesodot (1,167): `rid`; `content` is a dict whose KEYS ARE HEBREW SECTION HEADINGS (about 330 distinct keys: `הגדרה` 698, `מקור וטעם` 635, `ערכים קרובים` 698, `פרטי הדין` 600, `reference` 469, ... most keys occur once); no `senses` at all. Keys therefore are data, not schema.
- Krupnik (20,177): `rid, pos_list (10,667), emendation (392), alt_headwords (1,942), used_in (45), biblical (890), no_binyan_kal (277), equals (16)`; `content` is a dict with `senses` (17,889) and/or `binyans` (1,135), or a bare STRING (1,153 entries; the only attached lexicon with `content` of mixed type). Sense keys `definition, notes (15,643), number, pos`.
- BDB Augmented Strong (8,674): `strong_number, transliteration, pronunciation, language_code, content{morphology, senses}`; `grammar` senses (544) with nested senses (2,998).
- Halachic Terminology (126): `content{definition, refs (5)}`.

So the "JSON per entry" idea is sound for storage (one JSON document per entry already is the current form; every shape is a JSON object or a bare string) but there is no single schema: 8 shapes plus Kovetz's data-defined keys.

## 2. Ordering

Entry order today comes from four overlapping mechanisms: (a) `prev_hw`/`next_hw` chain (used by `next_leaf`/`prev_leaf`, schema.py:1840-1860), (b) `rid` (used by `DictionaryNode.get_child_order`, schema.py:1962, as `str(rid)` for tree ordering), (c) Mongo `_id` order (what `DictionaryNode.all_children` and search indexing actually iterate: `LexiconEntrySet` default sort `_id`, schema.py:1944, lexicon.py:794), (d) no sort of the headword anywhere.

Measured, per attached lexicon (chain walked from the unique entry without `prev_hw`):

| lexicon           | single chain, all entries           | cycles/breaks        | `rid` unique + equals chain order        | `_id` order == rid order | chain == plain sort |
| ----------------- | ----------------------------------- | -------------------- | ---------------------------------------- | ------------------------ | ------------------- |
| Jastrow           | yes (32,512)                        | none                 | yes                                      | yes                      | no                  |
| Klein             | NO: walk returns 15,005 then cycles | 2 defects, see below | yes (31,111 unique, strictly increasing) | yes                      | no                  |
| BDB               | yes (11,015)                        | none                 | yes                                      | 1 inversion              | no                  |
| BDB Aramaic       | yes                                 | none                 | yes                                      | yes                      | no                  |
| Sefer HaShorashim | yes                                 | none                 | yes                                      | yes                      | no                  |
| Animadversions    | yes                                 | none                 | yes                                      | yes                      | no                  |
| Kovetz            | yes                                 | none                 | yes                                      | yes                      | no                  |
| Krupnik           | yes                                 | none                 | yes                                      | yes                      | no                  |

- `rid` is a zero-padded string with a letter prefix (`A00000`, `BDB00001`, `KRU00000`, `M01660`); along the chain it never descends, so string order equals numeric order.
- Klein defects (data, 2 entries): `M00006 מֵ◌` has `prev_hw: מַ◌` (rid M00003) while its true predecessor by rid is `מַ◌ ᴵᴵ` (M00005), so the forward link of M00005 and the back link of M00006 disagree; and `M01662 מֶטֶמְפְּסִיכוֹזָה` has `next_hw: מַטְמֹֽרֶת` (M01658, backwards) and rid M01663 does not exist, creating the cycle. The rid order is clean; the chain is not. (Also 19 Klein word-form lookups dangle.)
- Plain sort: the chain does NOT equal a sort by codepoint, by NFD, or by nikud-stripped consonants (mismatches at almost every position for the big lexicons: e.g. Jastrow 32,502 of 32,512 positions differ under codepoint sort; even Kovetz differs at 67, 8 after stripping vowels). The editors' order is a dictionary order (inferred from the samples: it ignores nikud and places superscript-numbered homographs `א ²`, `א ³` right after `א`). It cannot be reconstructed from the headword. So the order must be stored; no collation reproduces it (not tried: ICU Hebrew collation with custom tailoring, but the nikud-stripped binary sort already fails on 99 percent of positions for Jastrow and Krupnik).

**Can each entry get a deterministic integer position?** Yes: sort by `rid` (complete, unique and monotone in the 8 attached lexicons; the prev/next chain gives the same answer in 7 of 8 and is broken in Klein). Verified; Strong's and Halachic have no rid and no chain (position would have to come from `_id` or be arbitrary; they have no refs so order is not user-visible).

## 3. Addressing

- Entry ref forms (all measured with `Ref()` on this database): `Jastrow, א`, `Jastrow, א 1`, `Jastrow, א ² 1`, `BDB, אָב 1`, `Klein Dictionary, א`. Title, comma-space, headword as stored, optional space and a segment number. The parse regex is `^title[, _]*(\S[^0-9.]*)(?:[. ](\d+))?$` (schema.py:1773): the headword may contain no digits and no `.`, which holds in all attached lexicons (0 digits, 0 dots, 0 colons; 9 Jastrow and 5 Kovetz headwords contain commas, which still parse). URL form: `Jastrow,_א.1`.
- Homographs: disambiguated INSIDE the headword string by the editors (`א`, `א ²`, `א ³`, `סְקַף I`, `גַּם²`). Result: headwords are unique inside every attached lexicon (0 duplicates, 0 NFC collisions in Jastrow, Klein, BDB, BDB Aramaic, Sefer HaShorashim, Animadversions, Kovetz, Krupnik; no leading/trailing whitespace; all NFC). Duplicates exist only in the non-attached lexicons: BDB Augmented Strong 646 headwords duplicated (1,386 entries, 740 NFC collisions), Halachic Terminology 1 headword (2 entries). Those two have no entry refs; they are reached only through `word_form.lookups`, where 30,425 BDB Augmented Strong lookups and 2 Halachic ones already match more than one entry (the code returns all, lexicon.py:830-875).
- So `(lexicon, headword-as-stored-in-refs)` is a unique key for all 8 attached lexicons and can be the slug as is. It is NOT unique for Strong's/Halachic (those need a disambiguator, e.g. `strong_number` for Strong's; none exists for Halachic).
- Depth below the entry: a `DictionaryEntryNode` has `depth 1`, `sectionNames ["Line"]` (schema.py:1794-1796), but `as_strings` returns ONE string, so there is exactly one segment. A ref can carry any number: `Jastrow, א 2` parses ([2]) without validation. `Jastrow, א 1:1` crashes with AttributeError (not an InputError). **Measured in `links`: every link end that carries a section carries the number 1; no end carries any other section number, depth 2, or a range.** So refs never point inside an entry beyond "the entry text".
- Ranges across entries: not supported. `Jastrow, א-א ²`, `Jastrow, א 1-2`, `BDB, אָב-אבב` all silently collapse to the first entry/segment (the regex captures only the first word). 0 range-shaped ends found in links to dictionary entries.
- Link ends in `links` (5,069,919 links) whose end is a dictionary entry, by lexicon (ends, with "entry + 1" meaning `headword 1`, "entry" meaning the bare headword):

| index                      | ends `headword 1` | ends bare `headword` | ends inside the entry (section != 1, depth, range) | ends elsewhere in the same book (Preface, Abbreviations, Index...) |
| -------------------------- | ----------------- | -------------------- | -------------------------------------------------- | ------------------------------------------------------------------ |
| Jastrow                    | 216,751           | 3                    | 0                                                  | 118                                                                |
| Klein Dictionary           | 94,531            | 1                    | 0                                                  | 13                                                                 |
| BDB                        | 140,001           | 4,460                | 0                                                  | (not dictionary)                                                   |
| BDB Aramaic                | 4,013             | 192                  | 0                                                  | 0                                                                  |
| Sefer HaShorashim          | 23,641            | 0                    | 0                                                  | 200 (a different node, Biblical Aramaic Lexicon)                   |
| Animadversions             | 827               | 0                    | 0                                                  | 0                                                                  |
| Kovetz Yesodot             | 3,880             | 0                    | 0                                                  | 8                                                                  |
| A Dictionary of the Talmud | 20,146            | 0                    | 0                                                  | 137                                                                |

Total about 508,000 link ends at entries; **0 point inside an entry beyond segment 1**. BDB Augmented Strong and Halachic Terminology have no link ends.

## 4. Verdict on "entry = ordinary chunk with placement, entry JSON in a side table"

Conclusion: workable, because the entry is semantically one segment (1 segment per entry, all refs use segment 1), and order and key are both recoverable; it needs five explicit special cases.

What maps cleanly:

- Position: `rid` order gives a complete integer position for all 8 attached lexicons (Klein must use rid; its chain is broken).
- Slug = stored headword: unique in all 8; refs resolve through it unchanged (`Jastrow, א ² 1` -> slug `א ²`, segment 1).
- Segment addressing: depth-1 "Line" with a single segment. Every stored ref ends in `1`, so a chunk with exactly one segment preserves all 508,000 link ends; `Entry` vs `Entry 1` both resolve to the same chunk (as today).
- Text API: entry text is already computed (`get_text` -> `as_strings`), not stored in `texts`, which is why TextChunk special-cases virtual nodes (text.py:1932, 3496-3510) and the version title comes from the lexicon doc (text.py:4341). With a render function per lexicon this stays computed on read; or the render output could be cached into the chunk text (it is one string per entry).

What would break or need a special case:

1. **Render functions**: 6 Python renderers (above) and `ALLOWED_TAGS` sanitising (lexicon.py:238-272). One render function per lexicon is feasible but content is not uniform: Kovetz keys are Hebrew headings, Krupnik `content` may be a bare string, BDB nests 6 levels. The JSON column must stay `jsonb` with per-lexicon validation, and rendering must run in Python (not in SQL).
2. **Word lookup API** (reader/views.py:3787 `dictionary_api`, lexicon.py `LexiconLookupAggregator`): `word_form.lookups` stores `{headword, parent_lexicon}` pairs (332,720 word forms, about 552,000 lookups: BDB 200,443, Jastrow 130,058, BDB Aug. Strong 110,631, Klein 92,262, BDB Aramaic 18,368, Halachic 333). It queries entries by `{headword, parent_lexicon}` (indexed). In the new model the pointer becomes (lexicon, slug) -> chunk id: a lookup by `(lexicon, headword)` unique index, which works for the 8 attached lexicons. Dangling today: 19 Klein and 201 Strong's lookups point to headwords that no longer exist. For Strong's the pointer is ambiguous (30,425 lookups match 2+ entries): that lexicon needs either a different key (strong_number) or an explicit entry id in `lookups`.
3. **Detached lexicons** (Strong's 8,674, Halachic 126) have no index and no Ref: they cannot be chunks "under a dictionary node" unless a node is created for them; they only need the side table plus a lookup key.
4. **Search indexing**: the indexer walks `DictionaryNode.all_children()` (iterates in `_id` order, builds one DictionaryEntryNode per entry, each triggers a Mongo load; text.py:1668-1686, schema.py:1934-1946). Position-ordered chunks make this a plain scan; the `_id`/rid order only differ in 1 BDB pair. Autocomplete tries (autospell.py:640-650) are keyed on `strip_nikkud(headword)` and `alt_headwords`: those need slug/headword plus `alt_headwords` accessible from the side table (alt headwords are inside JSON: Jastrow 19,351, Krupnik 1,942, BDB 724, Klein 673).
5. **Navigation and structure**: `next_leaf`/`prev_leaf` follow `prev_hw`/`next_hw` (schema.py:1840-1860) and would become position +/- 1 (this fixes Klein). `DictionaryNode.firstWord/lastWord` and `headwordMap` (22-23 letter anchors per lexicon, `Jastrow, ש` style) are derived data that would be recomputed from position; renaming a headword today (`change_lexicon_headword`, helper/schema.py:1112-1230) rewrites prev/next, firstWord/lastWord and headwordMap and the refs; with slug = headword a rename still changes the ref (unchanged requirement) but no longer rewrites chain pointers; with position, inserting an entry renumbers positions (use gap-based positions, a decision for the schema owner).
6. The owner's constraint "refs keep using the headword so refs are unchanged" is satisfied for the 8 attached lexicons with no data fix, except: (a) Klein's two chain defects (fix by taking rid order), (b) headwords containing commas (14) and the unmatched-paren/asterisk forms (`(זִימְרָא`, `*סִילכָּא`) which are legal today and must be kept byte-identical in the slug, (c) Ref parsing of `Entry 1:1` crashes (AttributeError) and cross-entry ranges silently truncate; the new model should reject both properly rather than copy the bug.

Verdict: Chunk + position + side-table JSON is adequate. The special cases are: per-lexicon renderers and a validated JSON column, the lookup pointer by (lexicon, slug), a disambiguator for the two unattached lexicons, recomputed `headwordMap`/first/last, and fixing Klein from rid.
