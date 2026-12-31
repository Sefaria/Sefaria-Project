# Orphan versions (texts.title not in index.title)

Method: grouped all `texts` docs by `title` (11,728 version docs) and diffed against the set of `index.title` (6,608 indexes). Read-only.

## Counts (measured)

- Orphan titles: **5**; orphan version docs: **6**.
- 3 titles / 4 versions are test fixtures from the concurrently running write-path tests (`WPChar Ver pgsuecaax` x2, `WPChar Text cfrrmdaaj`, `WPChar ApiLink smrzrhaao`) - ignored (4 segments total).
- **Real orphans: 2 titles / 2 versions**, 229 non-empty segments in total (0 + 229).

## Classification (measured unless marked)

| Orphan title                                                                             | Alt title of an index?                                                                                                         | Case/space/punct variant of an index title? | Node title in a complex index? | Term name?             | old title in `history`? | Pointed at by links / vstate / marked_up / user_history? | Classification                                                                                                                                                                                                                                                                                                                                                                                          |
| ---------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------- | ------------------------------ | ---------------------- | ----------------------- | -------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Teruma`                                                                                 | no                                                                                                                             | no                                          | no                             | no (`term` has 0 hits) | no (0)                  | none found                                               | Stale stub: empty version (`chapter: []`, 0 segments), metadata is "Talmud Bavli. German. Lazarus Goldschmidt. 1929 [de]" (actualLanguage de). No Bavli "Terumah" index exists. Garbage/empty.                                                                                                                                                                                                          |
| `On the Account of Creation`                                                             | no (Philo's index lists "On the Account of the World's Creation Given by Moses", "De Opificio Mundi", ... but not this string) | no (normalised string differs)              | no                             | no                     | no (0)                  | none found (see caveat)                                  | **Stale pre-rename duplicate**. Philo index is now `On the Account of the World's Creation`; that title already holds a version with the same versionTitle (`Loeb Classical Library, Harvard University Press, 1929`, en) and **identical `chapter` content** (229 segments, `chapter == chapter` in Python). Differences are only that the orphan lacks `status: locked` and `license: Public Domain`. |
| `WPChar Ver pgsuecaax` (2 versions), `WPChar Text cfrrmdaaj`, `WPChar ApiLink smrzrhaao` | n/a                                                                                                                            | n/a                                         | n/a                            | n/a                    | n/a                     | n/a                                                      | test fixtures - ignore                                                                                                                                                                                                                                                                                                                                                                                  |

## Full list

| title                      | versionTitle                                           | language               | segments | classification                                                            |
| -------------------------- | ------------------------------------------------------ | ---------------------- | -------- | ------------------------------------------------------------------------- |
| Teruma                     | Talmud Bavli. German. Lazarus Goldschmidt. 1929 [de]   | en (actualLanguage de) | 0        | empty stub, unreachable                                                   |
| On the Account of Creation | Loeb Classical Library, Harvard University Press, 1929 | en                     | 229      | exact duplicate of version under "On the Account of the World's Creation" |
| WPChar Ver pgsuecaax       | WPChar Keep pgsuec                                     | en                     | 1        | test fixture                                                              |
| WPChar Ver pgsuecaax       | WPChar Drop pgsuec                                     | en                     | 1        | test fixture                                                              |
| WPChar Text cfrrmdaaj      | (test)                                                 | en                     | 1        | test fixture                                                              |
| WPChar ApiLink smrzrhaao   | WPChar ApiLink En smrzrh                               | en                     | 2        | test fixture                                                              |

## References checked

- `vstate.title` exact: 0 for both. `marked_up_text_chunks.ref` prefix `^<title> `: 0 for both. `user_history` (only 5 docs locally; fields ref/book/...): 0 matches. `term`: 0.
- `links`: exact-match probes on indexed `refs`/`expandedRefs0`/`expandedRefs1` for `<title>`, `<title> 1`, `<title> 1:1`, `On the Account of Creation, Introduction 1`: 0 hits. **Caveat:** the full prefix scan (`^<title> ` over `refs`, 5.07M docs) did not finish - mongod was saturated by parallel test runs - so "no links" rests on the exact-ref probes plus the fact that neither string resolves as a book name (below). A link to either would be a dead (BookNameError) ref anyway.
- `history`: the collection is **small locally (866 docs, dated 2026-09-16 .. 2026-11-22)**, so it cannot show historical renames; 0 hits on title/ref for both. There are no index-rename rev_types in it. Absence here is NOT evidence about production.

## Code path (sefaria/model/text.py) - can an alt title reach a version stored under a non-primary title?

No.

- `AbstractIndex.versionSet()` (line 80): `VersionSet({"title": self.title})` - exact primary `index.title` only.
- `Version.get_index()` (line 1536): `Index().load({"title": self.title})` - an orphan version would have no index.
- `Ref.condition_query` (line ~4326): `{"title": self.index.title, ...}`; `TextChunk`/`Ref.versionset` (lines 1887, 2118-2137, 4318-4408) all use `oref.index.title`.
- `library.get_index(bookname)` (line 5486) resolves alt/node titles to the Index object via `_index_map` / `_title_node_maps` and returns `node.index`; every downstream version query then uses the **primary** `index.title`. So lookup by alt title never queries `texts` by the alt string.
- Rename: `process_index_title_change_in_versions` (line ~6590) does `db.texts.update_many({"title": old}, {"$set": {"title": new}})`, i.e. versions follow the index, so orphans only arise from renames done by other means (direct DB writes/imports). `Index` deletion calls `VersionSet({"title": indx.title}).delete()` (line 6632).
- Therefore versions with a non-index title are unreachable by any Ref/API/TOC path (inferred from code reading plus the 0 hits above).

## Verdict

**Safe to drop**, with two notes for a human:

1. `On the Account of Creation` (229 segs): content is byte-identical to the live Philo Loeb version, so nothing is lost. Only difference is missing `status`/`license` fields (the live copy has them). Dropping is safe; optional sanity check that the live copy is complete (it is: same 229 segments).
2. `Teruma`: empty stub; drop. If the migration team wants belt-and-braces, check production (not just local) `history` and `links` for these two strings before dropping, because the local `history` is only ~866 rows and the local `links` prefix scan could not complete.
   Test fixtures (`WPChar ...`) are transient and should be excluded from the check.
