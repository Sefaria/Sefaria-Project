# Load report: refnodes

Generated 2026-11-26 18:56:42 by `load_text_model` (run 18).
Scope: full library. Mode: load.
Duration: 0.8 min. Database size after the domain: 16 GB.

## Reconciliation

| Table                                               |  Mongo | Postgres | Note                                                     |
| --------------------------------------------------- | -----: | -------: | -------------------------------------------------------- |
| reference_node                                      | 59,039 |   59,039 | Mongo column = reference NODE rows written by structures |
| reference_node with a start and no end (0 expected) |        |        0 |                                                          |
| reference_node whole-node targets (no addresses)    |        |      175 |                                                          |
| reference_node whose range has no text (no chunks)  |        |      232 |                                                          |
| citation markers with a target                      | 38,985 |   38,931 |                                                          |
| anchor                                              |        |  185,352 |                                                          |

## Counters (this run)

| Counter                                 |  Value |
| --------------------------------------- | -----: |
| alt_range_differs:named_section_widened |    212 |
| alt_range_differs:start_only_item       |  1,691 |
| alt_ranges_checked                      | 58,864 |
| citations_resolved                      | 38,931 |
| citations_total                         | 38,985 |
| first_segment_leaf_ends_extended        |    212 |
| first_segment_leaves_widened            |  7,418 |
| lengths_checked                         |  5,585 |
| lengths_differ_from_text                |  2,755 |
| reference_nodes                         | 59,039 |
| reference_nodes_without_text            |    232 |
| rows:reference_node                     | 59,039 |
| start_only_children                     |  1,700 |
| start_only_ends_computed                |  1,700 |

## Units

| Status | Units |   Rows | Seconds |
| ------ | ----: | -----: | ------: |
| done   | 1,192 | 103555 |    44.8 |

## Problems by code

5,105 problem rows. Full list: `SELECT * FROM text_model_migration.problem WHERE domain = 'refnodes' AND code = '<code>'`.

| Code                                     | Severity |  Rows | Units | Examples                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| ---------------------------------------- | -------- | ----: | ----: | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `lengths_differ_from_text`               | info     | 2,755 |     1 | Mishnah Bava Metzia/node:544: {"lengths": [10, 101], "derived": [73, 118], "category": "text_beyond_declared"}<br>Bereshit Rabbah/node:963: {"lengths": [100, 1036], "derived": [100, 1037], "category": "text_beyond_declared"}<br>Ein Ayah/node:966: {"lengths": [127, 3, 38], "derived": [5, 3, 37], "category": "fewer_than_declared"}                                                                                                                                                                                                                                                                                       |
| `alt_addresses_differ_from_range`        | info     | 1,903 |     4 | Seder HaDorot/node:75978: {"target_node_id": 75971, "addresses": [[2, 1], [2, 1]], "stored_chunks": [3341147, 3341150], "addresses_resolve_to": [3341147, 3341147], "category": "named_sec<br>Seder HaDorot/node:75980: {"target_node_id": 75971, "addresses": [[4, 1], [4, 1]], "stored_chunks": [3341152, 3341163], "addresses_resolve_to": [3341152, 3341152], "category": "named_sec<br>Seder HaDorot/node:75992: {"target_node_id": 75971, "addresses": [[16, 1], [16, 1]], "stored_chunks": [3341175, 3341181], "addresses_resolve_to": [3341175, 3341175], "category": "named_s                                           |
| `alt_range_without_text`                 | info     |   233 |    37 | Aderet Eliyahu/@Parasha/1: {"ref": "Aderet Eliyahu, Genesis 6:9-11:32", "reason": "range_has_no_text"}<br>Aderet Eliyahu/@Parasha/4: {"ref": "Aderet Eliyahu, Genesis 23:1-25:18", "reason": "range_has_no_text"}<br>Aderet Eliyahu/@Parasha/5: {"ref": "Aderet Eliyahu, Genesis 25:19-28:9", "reason": "range_has_no_text"}                                                                                                                                                                                                                                                                                                     |
| `alt_start_only_leaf`                    | info     |    61 |     2 | Sources and References on Likkutei Torah/@Daf/0: {"wholeRef": "Sources and References on Likkutei Torah, Beshalach 1:1-3:3", "children": 10, "note": "resolved ranges: from the item's address to the ne<br>Sources and References on Likkutei Torah/@Daf/1: {"wholeRef": "Sources and References on Likkutei Torah, Pekudei 3:1-8:36", "children": 24, "note": "resolved ranges: from the item's address to the nex<br>Sources and References on Likkutei Torah/@Daf/2: {"wholeRef": "Sources and References on Likkutei Torah, Vayikra 1:1-7:23", "children": 26, "note": "resolved ranges: from the item's address to the nex |
| `citation_unresolved`                    | warning  |    54 |     1 | 2776985: {"ref": "Kol Yaakov, Yoreh De'ah 282:1:1", "reason": "segment_has_no_text", "kind": "unresolved"}<br>2776986: {"ref": "Kol Yaakov, Yoreh De'ah 282:5:1", "reason": "segment_has_no_text", "kind": "unresolved"}<br>2776987: {"ref": "Kol Yaakov, Yoreh De'ah 282:6:1", "reason": "segment_has_no_text", "kind": "unresolved"}                                                                                                                                                                                                                                                                                           |
| `coerced_bool`                           | warning  |    44 |     3 | Rif Halakhot Ketanot (Menachot)/@Hilchot/0: {"field": "includeSections", "value": "true"}<br>Rif Halakhot Ketanot (Menachot)/@Hilchot/1: {"field": "includeSections", "value": "true"}<br>Rif Halakhot Ketanot (Menachot)/@Hilchot/2: {"field": "includeSections", "value": "true"}                                                                                                                                                                                                                                                                                                                                              |
| `alt_child_outside_leaf`                 | warning  |    33 |     5 | Jerusalem Talmud Megillah/@Vilna/0/34: {"leaf": "Jerusalem Talmud Megillah 1:1:1-12:8", "child": "Jerusalem Talmud Megillah 1:12:8-9"}<br>Jerusalem Talmud Shabbat/@Vilna/18/8: {"leaf": "Jerusalem Talmud Shabbat 19:1:1-6:2", "child": "Jerusalem Talmud Shabbat 19:5:2-6:3"}<br>Jerusalem Talmud Shabbat/@Vilna/18/9: {"leaf": "Jerusalem Talmud Shabbat 19:1:1-6:2", "child": "Jerusalem Talmud Shabbat 19:6:3"}                                                                                                                                                                                                             |
| `alt_first_segment_leaves_cover_section` | info     |    22 |     5 | Chiddushei Rabbi Akiva Eiger on Bava Kamma/@Chapters/node:37159: {"structure": "Chapters", "node_id": 37159, "leaves": 4, "sections_in_node": 4, "ends_extended": 0, "rule": "FIRST_SEGMENT_SECTION_LEAV<br>Chiddushei Ramban on Beitzah/@Chapters/node:8495: {"structure": "Chapters", "node_id": 8495, "leaves": 2, "sections_in_node": 2, "ends_extended": 0, "rule": "FIRST_SEGMENT_SECTION_LEAVES", "note": "ad<br>Maharam Schiff on Eruvin/@Chapters/node:24194: {"structure": "Chapters", "node_id": 24194, "leaves": 2, "sections_in_node": 2, "ends_extended": 0, "rule": "FIRST_SEGMENT_SECTION_LEAVES", "note": "addr |
