# Alternative structures as plain range pointers

Measured on the local Mongo (`index.alt_structs`, read-only) with the Ref class used for parsing. Scripts: `alt1.py`, `alt2.py`, `alt3.py`, `alt4.py` in this folder. "(inferred)" marks anything read from code rather than measured.

## 0. Population

- 1,190 indexes carry `alt_structs`; 1,239 structures (names: Chapters 838, Parasha 121, Topic 77, Letter 61, Venice 39, Vilna 39, Pages 33, other 31).
- 30,062 leaves, all `ArrayMapNode` (no structure has a non-ArrayMapNode leaf; 0 exceptions). Every leaf has `depth` and `wholeRef` (str, never empty).
- depth 0: 26,942. depth 1: 3,059. depth 2: 61. (so 3,120 with depth > 0, as expected.)
- Shape of structures: 1,163 are root + leaves (2 levels), 37 have 3 levels, 5 have 4 levels, and 34 are a single root that is itself an ArrayMapNode (the `default: true` depth-1 leaves, e.g. one "Chapters" array for a whole Talmud tractate).
- Titles: 27,713 leaves have inline `titles`, 2,227 use `sharedTitle` (term), 122 have neither (the 88 `default` leaves plus 34 others).

## 1. Depth-0 leaves: is `wholeRef` one contiguous range in one index?

26,942 depth-0 leaves, all parse as a Ref. Exceptions by kind:

| kind                                                                                    | count  |
| --------------------------------------------------------------------------------------- | ------ |
| missing / empty / non-string `wholeRef`                                                 | 0      |
| unparsable                                                                              | 0      |
| spans several schema nodes of a complex text (start and end resolve to different nodes) | 0      |
| single section/segment ref (not a range)                                                | 17,389 |
| range spanning sections (e.g. "Psalms 1-9")                                             | 9,283  |
| range inside one section (e.g. "Psalm 119:1-96")                                        | 270    |
| points to another index than the one that owns the structure                            | 26     |
| points to a whole non-leaf node of a complex text (node-level ref, no sections)         | 98     |

Notes:

- The 26 other-index cases are all one structure, "Notes by Rabbi Yehoshua Hartman on Ner Mitzvah" (Contents): the leaf points into the base text "Ner Mitzvah, Volume I n". A pointer therefore has to carry its own target index, not inherit the owner's.
- The 98 node-level cases (e.g. `Ben Ish Hai, Halachot 1st Year, Bereshit`) point at a complex-text node as a whole; the pointer must be able to address a node (a placement range that covers a subtree), not only a segment range.
- Junk on depth-0 leaves: 12,404 carry `refs: []`, 268 carry `refs: ""` (Tur), 292 carry `addressTypes` (128 of them `[]`), 121 carry `startingAddress`. None of these has behaviour except through `includeSections` (below).
- Implicit children: 8,037 depth-0 leaves have a truthy `includeSections` (7,575 `true`, 418 `true` with `refs: []`, 44 with the string `"true"`). Their children are not stored: they are computed at read time as `Ref(wholeRef).split_spanning_ref()` (schema.py:1250-1261, referenceable_book_node.py:401-412) and total **147,605** sections (measured). 7,012 leaves set `includeSections: false` (non-default).

## 2. Depth > 0 leaves (3,120)

Expansion into child leaves with a plain range each:

| quantity                       | depth 1           | depth 2                       |
| ------------------------------ | ----------------- | ----------------------------- |
| leaves                         | 3,059             | 61                            |
| items in `refs` (= child rows) | 27,343            | 1,711                         |
| empty-string items             | 77 (in 29 leaves) | 0                             |
| non-string items               | 0                 | 0                             |
| unparsable items               | 0                 | 0                             |
| union endpoints == `wholeRef`  | 3,058 of 3,059    | 0 of 61 (55 inside, 6 exceed) |

Total child rows: **29,054** (28,977 after dropping the 77 empty placeholders).

- depth 2 (61 leaves, Likkutei Torah / Torah Ohr sources, `addressTypes: [Folio, Integer]`, `sectionNames: [Daf, Paragraph]`): `refs` is NOT nested. It is one flat list whose items are single-segment START points (e.g. `...Beshalach 1:1`, `1:36`, `1:63`), one per column/daf; the extent of each child is implied by the next item. (Item shape seen in sample, extent rule inferred.) So a child row for these needs an explicit end, which is derivable (next start minus one, last child ends at wholeRef end), but it is not a range today.
- depth 1 contiguity, measured pairwise on 3,059 leaves at segment level (24,218 adjacent pairs): 18,358 pairs adjacent; 5,717 pairs share a boundary segment (item N ends in the segment where item N+1 starts; typical of Jerusalem Talmud halakhot); 126 pairs have a gap; 17 pairs go backwards/overlap by more than the boundary. Leaves with no anomaly: 2,074 of 2,799 leaves that have at least two items. 665 only share boundary segments; ~65 have gaps (some gaps may be empty segments in the base text; not separately verified) and 15 have a backwards pair (Tikkunei Zohar, Yalkut Shimoni). => items are mostly ordered, NOT always contiguous and NOT always disjoint. Storing each child with its own explicit range (start and end) is fine; storing only starts is not.
- Address types (leaves with depth > 0): Integer 2,177, Talmud 477, Folio 297, Aliyah 108, [Folio, Integer] 61. Section names: Paragraph 1,879, Daf 477, Column 297, Room 202, Aliyah 108, [Daf, Paragraph] 61, Chapter 39, Pages 33, Verse 14, Vav 7.
- Address-shaping fields on depth>0 leaves: `startingAddress` on 2,695 (1,857 int, 959 str such as `"1a"`, over all leaves; only 4 equal 1), `skipped_addresses` on 21, `addresses` on 11; the remaining ~420 depth>0 leaves (Aliyah 108, plain Integer 313) use none of them.

How the displayed address of child k (0-based) is computed today (the one place this matters, BookPage.jsx:978-990 "ArrayMapNode" component; same logic in referenceable_book_node.py:419-436 `__get_section_with_offset`):

1. if `addresses` exists: number = `addresses[k]`.
2. else number = k + 1; if `startingAddress`: number = k + toNumber(startingAddress); if `skipped_addresses`: number += count of skipped values <= number (bisect_right).
3. label = the parent's `addressTypes[0]` applied to that number (Integer -> "5", Talmud -> "3b" (2 columns per daf), Folio -> "12c" (4 columns), Aliyah -> "Third Aliyah", etc.), localised en/he by the address class `toStr`.
4. a child whose item is `""` is skipped but still consumes its number.

Ref resolution of an alt label, e.g. a user typing the alt title + number: text.py:2749-2751 parses the label with the leaf's address type and calls `ArrayMapNode.get_ref_from_sections` = `refs[s-1]` (schema.py:1242-1245), i.e. positional, with no startingAddress/addresses/skipped handling. So for the 2,695 leaves that have `startingAddress` != 1 this path and the TOC/linker path disagree unless the label is chosen consistently (inferred from code; I could not obtain a clean live check because the full alt title was not matched for the samples tried). A row-per-child design with an explicit number per child removes this inconsistency.

What must be stored per child to reproduce today's addresses:

- one integer `address_number` (explicit; this alone replaces `startingAddress`, `skipped_addresses` and `addresses`, 2,695 + 21 + 11 leaves);
- the address type, which can stay ONE value on the parent grouping (Integer / Talmud / Folio / Aliyah) with the label computed, or be replaced by an explicit he/en label per child (more storage, no code). No leaf needs more than one address type except the 61 depth-2 ones, which in practice are one level of Folio addresses with an Integer second level that is not materialised;
- a start and end of the range (end derivable only for the 61 depth-2 leaves).

## 3. Remaining ArrayMapNode attributes

| attribute                          | leaves setting it                                | behaviour (file:line)                                                                                                                                                                               | belongs on                                                                                                                                                                                                            |
| ---------------------------------- | ------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `includeSections`                  | 15,049 (true-ish 8,037, false 7,012)             | python: `serialize(expand_refs)` only when truthy, schema.py:1250; linker: referenceable_book_node.py:180, 401, 412; UI: BookPage.jsx:954 defaults to true, `false` hides the per-section link list | leaf-derived behaviour; with explicit children it becomes "this range's children are the base sections (derived)" vs "children listed"; keep as a single boolean on the grouping node, or drop and always materialise |
| `startingAddress`                  | 2,816 (121 depth 0 = vestigial)                  | offset in schema.py:1263-1264, BookPage.jsx:982, referenceable_book_node.py:428                                                                                                                     | drop (replaced by per-child number)                                                                                                                                                                                   |
| `skipped_addresses`                | 21                                               | BookPage.jsx:983-988, referenceable_book_node.py:431-434                                                                                                                                            | drop                                                                                                                                                                                                                  |
| `addresses`                        | 11                                               | BookPage.jsx:980, referenceable_book_node.py:424                                                                                                                                                    | drop                                                                                                                                                                                                                  |
| `addressTypes` / `sectionNames`    | 3,412 (292 vestigial on depth 0)                 | label computation, schema.py:1275 validation                                                                                                                                                        | one address-type value on the parent grouping node (or per-child labels)                                                                                                                                              |
| `lengths`, `diburHamatchilRegexes` | 0                                                | n/a                                                                                                                                                                                                 | drop                                                                                                                                                                                                                  |
| `isMapReferenceable`               | 54 (all `false`, depth 1)                        | referenceable_book_node.py:176: leaf excluded from the linker                                                                                                                                       | generic node flag (inverse of `referenceable`), or drop if the 54 are re-expressed with `referenceable=false`                                                                                                         |
| `isSegmentLevelDiburHamatchil`     | 4,891 (all `true`, depth 0)                      | schema.py:1198 `is_segment_level_dibur_hamatchil`, used at referenceable_book_node.py:~169 to make the leaf resolve by dibur hamatchil within `wholeRef`                                            | generic node flag (it is also on JaggedArrayNode, schema.py:1627)                                                                                                                                                     |
| `referenceableSections`            | 34 (all `[False]`, the 34 default depth-1 roots) | ref_resolver.py:709, 720; referenceable_book_node.py:59, 320                                                                                                                                        | generic node (list tied to depth); with children it becomes a flag "children not referenceable by number"                                                                                                             |
| `match_templates`                  | 12,507 leaves (+135 non-leaf)                    | linker title trie, has_match_template.py:9; ref_resolver.py:761; match_template.py:79                                                                                                               | generic node (also on SchemaNode, categories, passages)                                                                                                                                                               |
| `numeric_equivalent`               | 5,798 (+6 non-leaf)                              | resolved_ref_refiner.py:63, 72, 196; referenceable_book_node.py:171                                                                                                                                 | generic node                                                                                                                                                                                                          |
| `referenceable`                    | 606 leaves, all `"optional"` (+90 non-leaf)      | referenceable_book_node.py:130, 226, 247                                                                                                                                                            | generic node                                                                                                                                                                                                          |
| `default`                          | 88 (54 depth 0, 34 depth 1)                      | `is_default()` drives the default-child resolution (text.py:2649) and referenceable default (referenceable_book_node.py:130)                                                                        | generic node                                                                                                                                                                                                          |
| `sharedTitle` / `titles`           | 2,227 / 27,713                                   | title group                                                                                                                                                                                         | generic node                                                                                                                                                                                                          |

## 4. Non-leaf alt nodes and non-ArrayMapNode leaves

- Structure roots: 1,205 plain roots with `nodes` (+34 roots that are leaves). Roots carry only `nodes` (and sometimes titles); they have no behaviour (`get_alt_struct_roots` drops them, text.py:443).
- Non-root titled groupings: 758 nodes (e.g. Parasha > aliyot, Letter groupings, Venice/Vilna pages). 135 of the non-leaf nodes have `nodeType: AltStructNode` (class at schema.py:1201); they carry `match_templates` (135) and `referenceable` (90) and nothing numbered: no `addressTypes`, `depth`, `refs`. Titles: 630 inline, 128 sharedTitle. Nesting: 37 structures at 3 levels, 5 at 4 levels. 27 groupings have mixed leaf and non-leaf children.
- Leaves that are not ArrayMapNodes: none (30,062 of 30,062 are ArrayMapNode).

## Verdict

Minimal columns for a reference node (alt-structure node): `title` (or term/shared title reference), `ordinal` within its parent, `parent`, target `index` + a start and an end placement in the default structure (a range pointer; node-level allowed), and for a grouping of numbered children one `address_type` plus an explicit `address_number` on each child. Generic node columns (shared with every other tree node, not specific to alt structs): `match_templates`, `numeric_equivalent`, `referenceable` (incl. "optional"), `default`, `is_segment_level_dibur_hamatchil`, `referenceable_sections`, plus an inherited `include_sections` meaning "children derived". `depth`, `section_names`, `starting_address`, `skipped_addresses`, `addresses`, `address_types` (per-leaf), `is_map_referenceable` (fold into `referenceable`) and `is_segment_level_dh` on the leaf column set can be dropped from the leaf.

The owner's position holds for essentially all the data: 26,942 depth-0 leaves are plain single ranges and 29,054 depth>0 items become plain child ranges. Real cases a plain range pointer cannot express as-is:

1. 8,037 `includeSections` leaves whose children are never stored and are computed from the base text (147,605 sections). Either keep a "children derived from the base structure" flag or materialise 147,605 rows.
2. 61 depth-2 Likkutei Torah / Torah Ohr leaves (1,711 items): items are start points, not ranges; the end must be computed (next start minus one, last = wholeRef end).
3. Numbering that is not 1..N: 2,695 `startingAddress` leaves (1,857 numeric, 959 text such as "1a"), 21 with `skipped_addresses`, 11 with `addresses`: needs an explicit number per child (cheap), because positional numbering in `get_ref_from_sections` disagrees with the TOC numbering for them (inferred).
4. 77 empty-string placeholders (29 leaves): drop the row, keep the number.
5. 26 pointers into another index, and 98 pointers at a whole complex-text node: the pointer needs a target index and node-level addressing.
6. Child ranges are not guaranteed disjoint or gap-free: 709 leaves share a boundary segment (5,717 pairs), 55 leaves have gaps (126 pairs), 15 leaves go backwards (17 pairs). A range pointer handles all of these if each child stores both ends; it does not if only starts were stored.
7. Data quality to clean on migration: 44 `includeSections: "true"` strings, 12,672 meaningless depth-0 `refs` values, 292 vestigial `addressTypes`, 121 vestigial `startingAddress` on depth 0, 1 leaf whose `refs` exceed `wholeRef` (depth 1) and 6 at depth 2.
