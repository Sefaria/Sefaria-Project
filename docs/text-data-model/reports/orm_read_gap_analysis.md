# ORM read-path test coverage: gap analysis (text storage migration)

Scope: the public, storage-dependent READ surface of the text model (Index, schema nodes, Version/VersionSet,
TextChunk / legacy text, Ref, Library, links, version state, TextRequestAdapter, client wrapper, helper/text readers).
Write paths and HTTP endpoints are owned by other agents and are out of scope.

## Method

- Public names were enumerated with `ast` from `sefaria/model/{text,legacy_text,schema,link,version_state,text_request_adapter}.py`,
  `sefaria/client/wrapper.py` and `sefaria/helper/text.py` (script: `scratchpad/tests/cov_grep.py`, raw output `scratchpad/tests/cov.tsv`).
- Every name was grepped (word match) over all test files in the repo (`**/tests/**`, `*_test.py`, `*_tests.py`, `test_*.py`),
  counting separately the hits in files that pytest actually collects under `pytest.ini`'s `python_files` globs.
- Word matches over-count generic names (`text`, `contents`, `ref`, `to`, `version`, `load`, `regex`, `serialize`), so every
  "covered" verdict for those, and every verdict on the core methods below, was checked by reading the test bodies.
- Verdicts: **well** = several targeted assertions, on more than one text shape; **thin** = one or two assertions, or a single
  text shape, or only presence/shape checks (`assert x`), or only reached indirectly; **none** = no test calls it.

## Headline findings

1. **Two model test files are never collected.** `sefaria/model/tests/virtual_text_tests.py` (virtual/dictionary refs) and
   `sefaria/model/tests/index_offsets_by_depth_tests.py` (the only `index_offsets_by_depth` tests, incl. `versionState()`)
   end in `_tests.py`; `pytest.ini` only collects `sefaria/model/tests/*_test.py`. Their coverage is effectively zero.
   (Same for all of `sefaria/model/linker/tests/*`, `sefaria/tests/test_tracker.py`, `sefaria/helper/tests/normalization_tests.py`.)
2. **Links: no read test at all.** `link_test.py` only tests `Link.save()` de-duplication. `LinkSet(ref)`, `refs_from`, `filter`,
   `summary`, `get_first_ref_in_linkset`, `Ref.linkset()` have no test (`Test_set_construction_from_ref.test_ref_linkset` is `pass`).
   Only `wrapper.get_links` (sefaria/tests/links_test.py, mostly mocked) and `get_book_link_collection` / `get_link_counts`
   (one smoke assertion each) are touched.
3. **Version state is almost untested.** `vstate_test.py` asserts only that `content` is truthy and that some section-name keys exist.
   No test checks `availableTexts`, `availableCounts`, `percentAvailable`, flags, `first_section_ref`, `StateNode.ja()`, or the
   Ref methods that read state (`get_state_ja`, `is_text_fully_available`, `is_text_translated`, `is_empty`, `get_subrefs_count`).
   These feed next/prev navigation, the TOC, `all_section_refs`/`all_segment_refs` and the v3 API.
4. **Index-level reads are thin.** `index_test.py` is one regex test. `contents()` is checked mainly in `index_schema_test.py`
   against hand-built indexes (not the stored library); `contents(with_content_counts=True)`, `toc_contents`, alt-struct
   accessors (`get_alt_struct_leaves/roots/node`, `get_trimmed_alt_structs_for_ref`), `referenceable_children`, `all_top_section_refs`,
   `author_objects`, `versionState()` have no test; `all_section_refs` / `all_segment_refs` only appear in other subsystems' tests.
5. **Text reading is reasonably covered for simple shapes only.** `chunk_test.py` covers TextChunk / LegacyTextChunk / TextFamily on
   Genesis, Rashi, Berakhot, a few complex texts; there are no assertions on merged-text `sources` beyond two tests, nothing on
   `nonempty_segment_refs`/`find_string`, nothing on depth-4, dictionary, `index_offsets_by_depth` (uncollected), or texts with no versions.
6. **Ref parsing/derivation is the best-covered area** (`ref_test.py`, `he_ref_test.py`, `library_test.py`), but all of it uses a
   small set of shapes (Genesis/Exodus, Shabbat/Berakhot, Rashi, a couple of complex texts). Several Zohar tests are `skip`ped
   because the Zohar schema changed.

## Coverage table

Legend: W = covered well, T = covered thinly, N = not covered. "Where" names the test file(s) that actually exercise it.

### `sefaria/model/text.py` — Index / AbstractIndex

| Method                                                                                                                              | Verdict | Where / note                                                                                                           |
| ----------------------------------------------------------------------------------------------------------------------------------- | ------- | ---------------------------------------------------------------------------------------------------------------------- |
| `Index().load` / `library.get_index`                                                                                                | W       | many files; `text_test.test_get_index`                                                                                 |
| `contents(raw=True)`                                                                                                                | T       | `index_schema_test` (hand-built indexes), `abstract_test`                                                              |
| `contents()` (as_index_contents + expand_metadata)                                                                                  | T       | `index_schema_test`, powered_by API tests (indirect)                                                                   |
| `contents(with_content_counts=True)` / `contents_with_content_counts()` / `annotate_schema_with_content_counts`                     | N       |                                                                                                                        |
| `expand_metadata_on_contents`, `time_period_and_place_contents`                                                                     | N       |                                                                                                                        |
| `toc_contents`, `slim_toc_contents`, `get_toc_index_order`, `get_base_text_order`                                                   | N       | only via TOC build in `category_test`                                                                                  |
| `get_base_texts_and_first_refs`, `get_first_ref_in_base_text`                                                                       | N       |                                                                                                                        |
| `nodes` (deserialized schema)                                                                                                       | W       | `index_schema_test`, `schema_test`, `node_test`                                                                        |
| `is_complex`, `is_new_style`, `is_dependant_text`, `versions_are_sparse`                                                            | N       |                                                                                                                        |
| `get_title(lang)` / `title`                                                                                                         | T       | indirect only                                                                                                          |
| `all_titles(lang)`                                                                                                                  | T       | 2 indirect hits                                                                                                        |
| `get_alt_structure` / `get_alt_structures`                                                                                          | T       | `schema_test`, `library_test` (1 each)                                                                                 |
| `has_alt_structures`, `alt_titles_dict`, `alt_titles_regex`, `get_alt_struct_node`, `get_alt_struct_roots`, `get_alt_struct_leaves` | N       |                                                                                                                        |
| `get_trimmed_alt_structs_for_ref`                                                                                                   | N       | (only via TextFamily `alts=True`, untested)                                                                            |
| `all_section_refs`, `all_segment_refs`, `all_top_section_refs`                                                                      | N / T   | only `embed_library_to_pgvector_test`, `search_dependencies_test` (mocked); `index_offsets_by_depth_tests` uncollected |
| `versionSet()`                                                                                                                      | T       | `text_test` (1)                                                                                                        |
| `versionState()`                                                                                                                    | N       | (only in uncollected file)                                                                                             |
| `author_objects`, `composition_*`, `publication_*`                                                                                  | N       |                                                                                                                        |
| `best_time_period`                                                                                                                  | T       | `text_test.test_best_time_period`                                                                                      |
| `get_primary_category`, `get_primary_corpus`                                                                                        | N       |                                                                                                                        |
| `referenceable_children`, `get_referenceable_alone_nodes`                                                                           | N       |                                                                                                                        |
| `find_string`, `text_index_map`                                                                                                     | T       | `chunk_test.test_text_index_map`, `schema_test.test_text_index_map`                                                    |

### Version / VersionSet / AbstractTextRecord

| Method                                                  | Verdict | Where / note                                                        |
| ------------------------------------------------------- | ------- | ------------------------------------------------------------------- |
| `Version().load` by title/versionTitle/language         | T       | `text_test`, `chunk_test` (fixtures)                                |
| `VersionSet(query)` ordering `(priority desc, _id asc)` | N       | order never asserted; it decides merge priority and default version |
| `content_node(node)`                                    | N       | (indirect through TextChunk)                                        |
| `sub_content`, `sub_content_with_ref`                   | W       | `text_test.TestModifyVersion`                                       |
| `get_top_level_jas`, `_trim_ending_whitespace`          | W       | `text_test`                                                         |
| `ja()`                                                  | T       | via TextChunk tests                                                 |
| `walk_thru_contents`                                    | T       | `text_test.test_version_walk_thru_contents` (one text)              |
| `word_count`, `char_count`, `verse_count`               | T       | `text_test.test_version_word_count`                                 |
| `first_section_ref`                                     | N       |                                                                     |
| `is_copyrighted`, `get_index`                           | N / T   |                                                                     |
| `VersionSet.merge`, `merge_texts`                       | T       | `text_test.test_merge`, `chunk_test` (2 tests on `sources`)         |
| `get_node_by_key_list`, `as_sized_string`               | N       |                                                                     |

### TextChunk (real-language) / LegacyTextChunk / VirtualTextChunk / TextFamily

| Method                                                              | Verdict | Where / note                                                                         |
| ------------------------------------------------------------------- | ------- | ------------------------------------------------------------------------------------ |
| `Ref.text()` -> `TextChunk.text` (single version, by lang / vtitle) | W       | `chunk_test` (verse, chapter, range, spanning, depth 1, commentary depth 3)          |
| `TextChunk.text` merged (`merge_versions`) + `sources`              | T       | `chunk_test.test_chapter_result_merge`, `test_sources_scoped_...`                    |
| `TextChunk.version()`                                               | T       |                                                                                      |
| `TextChunk.nonempty_segment_refs`, `find_string`                    | N       |                                                                                      |
| `TextChunk.text_index_map`                                          | T       | `chunk_test.test_text_index_map`                                                     |
| `as_string`, `word_count` on chunks                                 | T       |                                                                                      |
| `LegacyTextChunk` text / `is_merged` / `sources` / `version_ids`    | T       | `chunk_test` (family tests, `test_complex_with_depth_*`)                             |
| `VirtualTextChunk` (dictionary nodes)                               | N       | `virtual_text_tests.py` is uncollected                                               |
| `TextFamily(...).contents()`                                        | T       | `chunk_test.test_default_in_family`, `test_spanning_family`, `test_text_family_alts` |
| `TextFamily(commentary=True)`                                       | N       |                                                                                      |
| texts with no versions / empty text shapes                          | T       | `chunk_test.test_out_of_range_chunks`                                                |

### Ref (storage-dependent parts)

| Method                                                                                                                             | Verdict | Where / note                                                        |
| ---------------------------------------------------------------------------------------------------------------------------------- | ------- | ------------------------------------------------------------------- |
| parsing, `normal`, `he_normal`, `url`, `uid`                                                                                       | W       | `ref_test`, `he_ref_test`                                           |
| `is_talmud`, `is_section_level`, `is_segment_level`                                                                                | W       | `ref_test`                                                          |
| `is_bavli`, `is_commentary`, `is_dependant`, `is_range`, `is_spanning`, `is_book_level`, `range_size`                              | N       | (only incidentally)                                                 |
| `range_depth`, `range_index`, `span_size`                                                                                          | W       | `ref_test`                                                          |
| `starting_ref`, `ending_ref`, `section_ref`, `top_section_ref`, `context_ref`, `all_context_refs`, `padded_ref`, `surrounding_ref` | W       | `ref_test`                                                          |
| `split_spanning_ref`, `range_list`, `as_ranged_segment_ref`, `starting_refs_of_span`, `first_spanned_ref`                          | W       | `ref_test`                                                          |
| `subref`, `all_subrefs`                                                                                                            | T       | `ref_test.test_subref`, `test_all_subrefs` (1 assertion)            |
| `subrefs`, `get_subrefs_count`                                                                                                     | N       |                                                                     |
| `next_section_ref`, `prev_section_ref` (read version state)                                                                        | W       | `ref_test.test_next_ref`, `test_complex_next_ref`, ...              |
| `next_segment_ref`, `prev_segment_ref`, `last_segment_ref`                                                                         | W       | `ref_test`                                                          |
| `first_available_section_ref`                                                                                                      | T       | `ref_test.test_first_available_section_ref`                         |
| `recalibrate_next_prev_refs`                                                                                                       | N       |                                                                     |
| `get_state_node`, `get_state_ja`, `is_text_fully_available`, `is_text_translated`                                                  | N       |                                                                     |
| `is_empty`, `word_count`                                                                                                           | N       | (word matches are on other classes)                                 |
| `all_segment_refs`                                                                                                                 | T       | `search_dependencies_test` (mocked)                                 |
| `contains`, `overlaps`, `precedes`, `follows`, `in_terms_of`                                                                       | W       | `ref_test.Test_comparisons`                                         |
| `order_id`                                                                                                                         | W       | `ref_test.Test_Order_Id`                                            |
| `distance`                                                                                                                         | T       | `ref_test.test_distance`                                            |
| `regex`, `ref_regex_query`                                                                                                         | W / N   | `ref_test.test_ref_regex`, `ref_regex_test`; `ref_regex_query` none |
| `part_projection`, `condition_query`                                                                                               | W / T   | `ref_test.Test_condition_and_projection`                            |
| `storage_address`                                                                                                                  | N       |                                                                     |
| `versionset`, `version_list`                                                                                                       | N / T   | `ref_test.test_version_list` (1)                                    |
| `linkset`, `noteset`, `topiclinkset`                                                                                               | N       | test bodies are `pass`                                              |
| `normal_sections`, `normal_toSections`, `normal_section`, `normal_last_section`, `he_book`                                         | N       |                                                                     |
| `default_child_ref`, `has_default_child`                                                                                           | T       | `index_schema_test`                                                 |

### Library

| Method                                                                  | Verdict   | Where / note                                         |
| ----------------------------------------------------------------------- | --------- | ---------------------------------------------------- |
| `get_index` (titles, Hebrew titles, alt titles)                         | W         |                                                      |
| `get_refs_in_string`, `get_titles_in_string`, `get_wrapped_refs_string` | W         | `library_test` (40+ assertions), `he_ref_test`       |
| `get_toc`, `get_toc_tree`                                               | T         | `category_test`, `summaries_test` (structure checks) |
| `get_toc_json`, `get_toc_with_authors`, `get_search_filter_toc`         | N         |                                                      |
| `all_index_records`                                                     | T         | `audit_skip_bad_record_test`, `library_test` (1)     |
| `get_schema_node`, `get_title_node_dict`                                | T / N     | `library_test.test_get_title_node`, `ref_regex_test` |
| `full_title_list`, `citing_title_list`                                  | T / N     |                                                      |
| `get_text_titles_json`                                                  | T         | `library_test.test_get_en_text_titles` / `he`        |
| `get_indexes_in_category`, `get_indexes_in_category_path`               | N         |                                                      |
| `get_indexes_in_corpus`                                                 | T         | `library_test` (1)                                   |
| `get_dependant_indices`                                                 | T         | `text_test.test_get_dependent_indices`               |
| `get_indices_by_collective_title`, `get_text_categories`                | T         |                                                      |
| `get_term`, `get_term_dict`, `get_simple_term_mapping`                  | N / N / W | `library_test.Test_Term_Map`                         |
| `get_virtual_books`                                                     | T         |                                                      |
| `word_count`                                                            | N         |                                                      |

### Schema (`sefaria/model/schema.py`)

| Method                                                                                                                | Verdict | Where / note                                                                                |
| --------------------------------------------------------------------------------------------------------------------- | ------- | ------------------------------------------------------------------------------------------- |
| `deserialize_tree` / node construction / `validate`                                                                   | W       | `node_test`, `index_schema_test`                                                            |
| `serialize()`                                                                                                         | W       | `index_schema_test` (round trip of hand-built schemas)                                      |
| `full_title`, `full_titles`, `all_node_titles`, `title_dict`, `all_tree_titles`                                       | T       | mostly hand-built nodes; `full_titles` none                                                 |
| `address()`, `version_address()`                                                                                      | T       | `text_test` (version_address 3 hits)                                                        |
| `ref()`, `first_section_ref`, `last_section_ref`                                                                      | T / N   |                                                                                             |
| tree navigation (`first_child`, `next_sibling`, `next_leaf`, `ancestors`, ...)                                        | W       | `schema_test.test_relationships`                                                            |
| `get_leaf_nodes`, `get_leaf_nodes_to_depth`, `concrete_children`, `traverse_tree`, `visit_content`, `visit_structure` | T / N   |                                                                                             |
| `index_offsets_by_depth` (`check_index_offsets_by_depth`, `get_index_offset`, `trim_index_offsets_by_sections`)       | N       | only in the uncollected file                                                                |
| `DictionaryNode` / `DictionaryEntryNode` (`get_text`, `next_leaf`, `ref`)                                             | N       | `virtual_text_tests.py` uncollected                                                         |
| `AltStructNode` / `ArrayMapNode` (`ref`, `wholeRef`, `refs`, `get_ref_from_sections`)                                 | T       | `index_schema_test.test_alt_struct` (hand-built)                                            |
| `AddressType.toStr` / `toNumber` round trips                                                                          | T       | `schema_test.test_folio_type`, one Talmud case; Hebrew round trips mostly via `he_ref_test` |
| `AddressTalmud.normal_range`, `parse_range_end`, `oref_to_amudless_tref`                                              | T       | indirectly via `ref_test.Test_normal_forms`                                                 |

### Links (`sefaria/model/link.py`, `sefaria/client/wrapper.py`)

| Method                                                               | Verdict | Where / note                                                                                   |
| -------------------------------------------------------------------- | ------- | ---------------------------------------------------------------------------------------------- |
| `LinkSet(ref)`                                                       | N       |                                                                                                |
| `LinkSet.filter`, `refs_from`, `summary`, `get_first_ref_in_linkset` | N       |                                                                                                |
| `Link.ref_opposite`                                                  | N       |                                                                                                |
| `get_link_counts`                                                    | T       | `sefaria/tests/counts_test.py` (one call)                                                      |
| `get_book_link_collection`, `get_book_category_linkset`              | T       | `sefaria/tests/texts_test.py` (one call)                                                       |
| `get_category_commentator_linkset`, `get_category_category_linkset`  | N       |                                                                                                |
| `wrapper.get_links`                                                  | T       | `sefaria/tests/links_test.py` (range, category filter, perek/parasha exclusion; mostly mocked) |
| `format_link_object_for_client`                                      | T       | only through `get_links`                                                                       |
| `get_notes`, `format_note_object_for_client`, `format_sheet_as_link` | N       | (not text storage)                                                                             |

### Version state (`sefaria/model/version_state.py`)

| Method                                                                                                                    | Verdict | Where / note                                       |
| ------------------------------------------------------------------------------------------------------------------------- | ------- | -------------------------------------------------- |
| `VersionState(index)` load                                                                                                | T       | `vstate_test.test_integrity` (`assert vs.content`) |
| `content` tree (`availableTexts`, `availableCounts`, `percentAvailable`, `shape`, ...)                                    | N       |                                                    |
| `flags` / `get_flag`                                                                                                      | N       |                                                    |
| `first_section_ref`, `linksCount`                                                                                         | N       |                                                    |
| `state_node(snode)` / `StateNode(title=...)`                                                                              | T       | `vstate_test.test_section_counts`                  |
| `StateNode.get_available_counts_dict`                                                                                     | T       | key presence only                                  |
| `StateNode.ja`, `get_percent_available`, `get_available_counts`, `get_(un)translated_count_by_unit`, `meta=True`, `hint=` | N       |                                                    |

### `text_request_adapter.py`, `helper/text.py`

| Method                                                                                                                   | Verdict | Where / note                                                    |
| ------------------------------------------------------------------------------------------------------------------------ | ------- | --------------------------------------------------------------- |
| `TextRequestAdapter.get_versions_for_query`                                                                              | T       | `text_request_adapter_test` (2 tests, merge/sources flags only) |
| `resolve_default_version`                                                                                                | T       | indirectly                                                      |
| `helper.text.get_talmud_perek_ref_set`, `get_parasha_ref_set`                                                            | T       | `links_test` (as exclusion inputs)                              |
| `helper.text.word_frequency_for_text`, `dual_text_diff`, `make_versions_csv`, `get_core_link_stats`, `get_library_stats` | N       | read-only reporting helpers                                     |

## Top uncovered areas (priority for the migration)

1. Link reads: `LinkSet(ref)` and everything built on it (`refs_from`, `filter`, `summary`, `Ref.linkset`, client `get_links` on real data).
2. Version state content and every Ref method that reads it (`get_state_ja`, `is_text_fully_available`, `is_text_translated`, `is_empty`,
   `get_subrefs_count`, `all_subrefs`, `first_available_section_ref`), plus `Index.all_section_refs`/`all_segment_refs`.
3. Index read surface: `contents(with_content_counts)`, `toc_contents`, alt-struct accessors and `get_trimmed_alt_structs_for_ref`.
4. Version ordering semantics (`priority`, then insertion order) that decide merged text and default version.
5. Dictionary / virtual nodes and `index_offsets_by_depth` (their test files are not collected).
6. Deep (depth-4), Hebrew-only / English-only / no-version texts, sparse commentaries, all `base_text_mapping` variants.

All six are covered by the new parity harness (`sefaria/model/tests/orm_read_parity_*`), which pins current behaviour (including
current exceptions) rather than asserting intended behaviour; it complements, not replaces, targeted tests.

## Current behaviours the parity snapshots pin (decide consciously whether to preserve)

- `AbstractIndex.all_section_refs()` (and so `all_segment_refs`, `all_top_section_refs`) raises `UnboundLocalError: 'sections'`
  for every index with a DictionaryNode (Jastrow, Klein, BDB, BDB Aramaic, A Dictionary of the Talmud, Sefer HaShorashim
  animadversions) and for `Sheet`: its `except` handler logs a variable that is unset when the failure happens on the first node.
- `VersionState(title)` for an index with no vstate record silently builds and **saves** one (a write on a read path; also reached via
  `Index.versionState()`, `StateNode`, `all_section_refs`). The harness blocks it and pins `$write_blocked: vstate.insert_one`.
- `VersionSet` order is `(priority desc, _id asc)`: `_id` (insertion order) breaks priority ties and decides merged-text priority and the
  default version (`resolve_default_version` takes the first max). A new backend must keep an insertion-order key.
- `Ref` objects are cached process-wide and memoize `_next`/`_prev`; `recalibrate_next_prev_refs()` mutates the shared instance, so
  `prev_section_ref` of `Genesis 1` was observed as `Ref("Genesis")` in one process and `None` in another, depending on cache eviction.
- `library.get_refs_in_string(..., lang="he")` returns refs in hash-seed-dependent order (documented as unordered); it also
  finds `Berakhot 1a:1` inside `משנה ברכות א:א`.
- Complex/book-level and SchemaNode refs: `range_index`, `range_depth`, `top_section_ref`, `split_spanning_ref`, `subref`,
  `next/prev_section_ref` raise `AttributeError: 'SchemaNode' object has no attribute 'depth'`; StateNode methods raise
  `KeyError` on SchemaNode / DictionaryNode refs; `get_state_node()` fails on DictionaryEntryNode.
- `Ref("Zohar, Lech Lecha 1:1").prev_segment_ref()` raises `TypeError` (None + int) across an `index_offsets_by_depth` node boundary.
- `Ref("Genesis 1:40")` parses (beyond the chapter) and yields empty text; `Ref("Genesis 51")` raises `InputError`.
- `Jerusalem Talmud Berakhot, Venice 2a` (page addressing through the Venice/Vilna alt structs) does not parse.
- `TextChunk.version()` raises on merged chunks (the default for `Ref.text()` without a vtitle when more than one version matches).
- `AddressType.to_class_by_address_type("Year")` raises `IndexSchemaError`; `AddressAliyah.toNumber` cannot parse its own `toStr` output.
- `library.get_toc()` returns whatever ToC the last process stored in the shared Redis cache (observed flipping between with/without
  `enComplete`/`heComplete` flags during the run); the harness snapshots a fresh `TocTree(library)` instead.
- Links are regenerated by other processes (their `_id`s change), so link snapshots exclude `_id` and compare as multisets.
- `library.get_text_titles_json()` returns a JSON _string_ read from the shared Redis cache (not a list); the harness snapshots
  `build_text_titles_json()` (the list it is built from).
- `library.get_book_link_collection`, `get_link_counts`, `LinkSet.get_first_ref_in_linkset` run unindexed regex queries over
  `links.refs` (tens of seconds to minutes each); they are in the slow `parity_library` selection.

## The parity harness (files)

- `sefaria/model/tests/parity_harness.py` — mode/backend/snapshot machinery, canonicalization, compaction, read-only write guard.
- `sefaria/model/tests/orm_read_parity_cases.py` — subjects and case callables (21 case groups).
- `sefaria/model/tests/orm_read_parity_test.py` — 1076 targeted cases (`-m parity`).
- `sefaria/model/tests/orm_read_parity_library_test.py` — 16 whole-library fingerprint shards + 3 link aggregates + orphans (`-m parity_library`).
