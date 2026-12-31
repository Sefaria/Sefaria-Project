# Read APIs on the relational text model (`/api/tm/`)

New read endpoints written directly on the Postgres text model, and reader-next (`reader-next/`) reading through
them. The existing endpoints stay as they are (the old classes as a face over Postgres, step 4); these are the
endpoints a client gets when it does not need MongoDB's document shapes.

Why: step 5 ([`reports/step5_postgres_vs_mongo.md`](reports/step5_postgres_vs_mongo.md)) measured the old endpoints
on Postgres at 1.7× MongoDB, because every read rebuilds a MongoDB-shaped document from normalized rows. What
reader-next reads of each old answer, and where each answer enters the app, is in
[`reports/reader_next_api_inventory.md`](reports/reader_next_api_inventory.md).

## Rules for every endpoint

1. **Shaped by what the reader needs, read from the tables that hold it.** An endpoint answers one need of the
   client in one request (opening a text is one request, not five). It reads the repository layer / SQL of
   `text_model/repository` and builds its answer from rows. It does not build `Version`, `Link`, `Topic` ...
   documents of the old classes to take them apart again. `Ref` and the in-memory `library` (index records, schema
   nodes, the table of contents tree, terms) may be used freely: they cost no statement.
2. **GET, JSON, camelCase keys, UTF-8.** Lists that can be long are paged or come as counts first. No field that
   the reader does not read (the inventory lists the fields read). HTML of a segment is the stored rendering
   (`chunk_edition_html`), the same string the old endpoints serve.
3. **Refs are data, not strings to parse.** Wherever an answer names a place in a text it gives the ref _and_ its
   parts (`book`, `address`, section ref) so the client never parses a ref with a regular expression.
4. **A version is named by its language and title** (`"hebrew|Miqra according to the Masorah"`, the form in
   reader-next's URLs) in requests, and answers carry that same key plus the version's metadata.
5. **Errors:** `{"error": message, "code": word}` with 404 for a book or ref that does not exist, 400 for a bad
   request, 501 when the server is not on Postgres (`text_model/api/common.py`: `tm_view`, `tm_json`, `tm_error`).
6. **Cacheable:** every answer depends only on its URL (no user data in these endpoints; a user's notes stay on
   the old endpoints), except the two random ones (`random`, `topics/pool/<pool>`). See "Caching in Varnish" below.
7. **Code:** one module per domain in `text_model/api/` exporting `urlpatterns` (joined in
   `text_model/api/urls.py`, mounted at `api/tm/`). Tests in `text_model/api/tests/<domain>_api_test.py`.
8. **Client:** an adapter in `reader-next/src/lib/<domain>` asks `textModelApi()` (`src/lib/api/tm.ts`,
   `PUBLIC_TEXT_MODEL_API=1`) and, when on, builds the _same reader type_ from the `/api/tm/` answer (`tmGet`).
   Off is the default and leaves every existing path and test untouched. Nothing outside `src/lib` changes unless a
   new endpoint removes a request the feature code makes (then the feature asks the adapter for less).
9. **Proof:** for a spread of refs over every book type (`reader-next/fixtures/api/manifest.json`), the reader type
   built from the new answer equals the one built from the old answer, field by field; a difference is either fixed
   or listed here with its reason. And the new read is timed against the old one.

Writes are out of scope: they keep using the existing endpoints, which write to Postgres through the old classes.

**MongoDB reads left in `/api/tm/`** (audited 2026-12-09, word forms moved 2026-12-10; each reads a collection that was not moved to Postgres):

| Where                                                                                                        | Reads                                                                 | Why it stays                                                          |
| ------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------- | --------------------------------------------------------------------- |
| `repository/api_text.py` `linker_chunks` (`/api/tm/passage`)                                                 | `marked_up_text_chunks`: the linker's citation/entity spans           | Stays on MongoDB by decision (Decided 27); no Postgres table          |
| `api/links.py` `_apply_linker_spans` (`/api/tm/links` with texts)                                            | `marked_up_text_chunks` through `MarkedUpTextChunkSet`                | Same collection, same reason                                          |
| `repository/api_topics.py` `time_period` (topic pages, person/author topics with only `generation` or `era`) | `time_period` through `LifePeriod().load({"symbol": ...})`, one query | `time_period` STAYS (reports/scope_collections.md); no Postgres table |

Everything else there reads Postgres or memory (`Ref`, `library`, `library.get_topic_link_type`; `WebPage` is used
only for its string helpers). One old-class read remains on Postgres: `api/topics.py` builds an in-memory
`AuthorTopic` whose aggregation of an author's works calls `Category().load` / `Term().load` (domain `index`, so
Postgres through the old classes, not MongoDB).

## Caching in Varnish

Varnish keeps `passage/`, `links/` (both), `related/` (both), `book/` and `book-meta/`, for a day like the old endpoints
(`helm-chart/sefaria/templates/configmap/varnish-config.yaml`), because edits invalidate them
(`sefaria/system/varnish/wrapper.py`), always by a ban, which covers every query string (versions, filters, pages):

- `invalidate_ref` (text, links, linker output): `passage`, `links` and `related` of the section, of anything in it, and of
  the refs that contain it (a book's passage is its first section);
- `invalidate_index` and `invalidate_counts` (the index record, the sections with text): `book` and `book-meta`;
- `invalidate_title` (a book saved, renamed or deleted): all five.

As on the old `/api/related`, a saved topic link or web page invalidates nothing: such an answer, and a book's related
topics, may be a day old.

Not kept: `random` and `topics/pool/` (random); `versions/` (a version's metadata is edited without an invalidation; the
old `/api/texts/versions/` is not kept either); `translations/`, `texts` (many refs in one query string), `terms`,
`topic/`, `topics`, `topics/toc` and `words/`, whose edits invalidate nothing in Varnish.

## Endpoints

Filled in per domain as each is built: URL, parameters, answer, what it replaces, measured time.

### Text (`text_model/api/text.py`)

SQL in `text_model/repository/api_text.py`; tests in `text_model/api/tests/text_api_test.py`; client in
`reader-next/src/lib/text/tm-passage.ts`, `src/lib/text/queries.ts`, `src/lib/versions/book-versions.ts`,
`src/lib/versions/translations.ts`.

#### `GET /api/tm/passage/<ref>` — open a text

Replaces, for opening one passage: `/api/v3/texts/<ref>` (with `return_format=wrap_all_entities`,
`fill_in_missing_segments=1`), `/api/ref/<ref>` (first section of a ref above section level), `/api/texts/<ref>`
(the neighbours of an address with no text) and the raw index request that the reader made for the book's corpus.

| Parameter     | Meaning                                                                                                                             |
| ------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| `primary`     | `<language family>\|<version title>` of the text side; absent = Sefaria's default source version                                    |
| `translation` | the same for the translation side; absent = the default translation in the interface default (English)                              |
| `fill=0`      | do not fill the segments the chosen version lacks from the other versions of its language (default: fill, as the reader asks today) |
| `spans=0`     | do not wrap the linker's citations and named entities (default: wrap; one MongoDB query on `marked_up_text_chunks`, about 1.2 ms)   |

A ref above section level (a book, a schema node, a daf of a depth 3 commentary) is answered with its first section
that has text, and `asked` holds the ref as asked. Segments are a flat list in reading order, each with its ref and
its address; a segment appears when at least one of the two versions has it.

```json
{
  "ref": "Genesis 1",
  "heRef": "בראשית א׳",
  "sectionRef": "Genesis 1",
  "heSectionRef": "בראשית א׳",
  "sections": ["1"],
  "toSections": ["1"],
  "isSpanning": false,
  "prev": null,
  "next": "Genesis 2",
  "book": "Genesis",
  "indexTitle": "Genesis",
  "heIndexTitle": "בראשית",
  "categories": ["Tanakh", "Torah"],
  "primaryCategory": "Tanakh",
  "corpus": "Tanakh",
  "isComplex": false,
  "isDependant": false,
  "collectiveTitle": "",
  "textDepth": 2,
  "sectionNames": ["Chapter", "Verse"],
  "addressTypes": ["Perek", "Pasuk"],
  "versions": {
    "primary": {
      "key": "hebrew|Miqra according to the Masorah",
      "versionTitle": "...",
      "languageFamilyName": "hebrew",
      "...": "..."
    },
    "translation": { "key": "english|THE JPS TANAKH: Gender-Sensitive Edition", "...": "..." }
  },
  "availableVersions": [{ "key": "...", "versionTitle": "...", "...": "..." }],
  "segments": [
    {
      "ref": "Genesis 1:1",
      "address": ["1", "1"],
      "sectionRef": "Genesis 1",
      "primary": "<html>",
      "translation": "<html>",
      "alt": { "en": ["Bereshit"], "he": ["בראשית"], "whole": true, "aliyah_en": "First", "...": "..." }
    }
  ],
  "warnings": [{ "slot": "translation", "code": "no_version", "message": "..." }]
}
```

An address the library knows but that has no text in any version is a 200 with a flag, not an error:

```json
{
  "ref": "Rashi on Genesis 1:3",
  "heRef": "...",
  "sectionRef": "...",
  "heSectionRef": "...",
  "sections": ["1", "3"],
  "toSections": ["1", "3"],
  "isSpanning": false,
  "empty": true,
  "sectionHasText": false,
  "prev": "Rashi on Genesis 1:2",
  "next": "Rashi on Genesis 1:4"
}
```

A book or address that does not exist is 404 `{"error", "code"}`. Warm: 4 SQL statements (cells of the range with the
editions that have each; stored HTML of the two versions; neighbours; versions of the work) and 1 MongoDB query; 5
when the ref was above section level. A dictionary entry's text comes from the lexicon, as in the old API.

#### `GET /api/tm/versions/<ref>` — versions of a book or of a ref

Replaces `/api/texts/versions/<book>` (versions list) and `/api/v3/texts/<ref>?version=translation|all` (the
translations pane).

| Parameter                          | Meaning                                                                                                  |
| ---------------------------------- | -------------------------------------------------------------------------------------------------------- |
| `role=translation` / `role=source` | only the translations / only the versions in the text's own language                                     |
| `text=1`                           | add to each version `text`: the flat list of its HTML strings in the ref (segments it lacks are skipped) |

The answer is a list of versions (the same metadata and `key` as in the passage answer), in Sefaria's order, limited
to those with text in the ref (for a book: anywhere in the book). 2 SQL statements.

#### `GET /api/tm/translations/<lang>` — the translations page of a language

Replaces `/api/texts/translations/<lang>` (`src/lib/translations/tm-translations.ts`, entered from
`translations-page.ts` `fetchTranslations`; reader-next's server builds the page from it, the library TOC and the
terms, as before). The answer keeps the old grouping, corpus → second category ("Uncategorized" when the text has
one category) → texts in the old order, with only what the page reads of a text: `title`, `url` (the reader at the
text's first section in its first version in that language, `/Genesis.1?ven=german%7C...&lang=bi`, or in English and
Hebrew a commentator's category page, `/texts/Tanakh/Rishonim on Tanakh/Rashi`) and `order` (the first number of the
index's `order`, which the page sorts by).

```json
{
  "lang": "de",
  "corpora": {
    "Tanakh": { "Torah": [{ "title": "Genesis", "url": "/Genesis.1?ven=german%7C...&lang=bi", "order": 1 }] }
  }
}
```

A language with no versions is 200 with no corpora. 2 SQL statements (the versions in the language with their works,
`api_text.translation_rows`; the first section with text of those works); the index fields are the library's.

#### `GET /api/tm/random` — a random segment with text

Replaces `/api/texts/random` for `/random/link` (`src/lib/text/tm-random.ts`, entered from
`src/server/redirects.ts` `randomLinkRedirect`). The old endpoint answers with a redirect whose Location names the
ref; this one answers the segment as data, `{"ref": "Mishnah Arakhin 1:4", "book": "Mishnah Arakhin", "sections":
["1", "4"]}`, and the adapter makes the same path (`/Mishnah%20Arakhin%201:4`). As the old `random_ref`: a book is
picked among all (or those named by `titles=a|b` or by first category `categories=a|b`), then one of its addresses
with text, each as likely as another; a book with nothing to pick (no text, a dictionary) is passed over (20 tries,
then 404). `Cache-Control: no-store` (its answer does not depend only on its URL). 2 SQL
statements per book tried on `text_availability_node` (the stored addresses with text of each node; no scan of
placements, no `ORDER BY random()`), plus the work's id and layout.

#### Kept on the old endpoints, and why

- **Text history, `/api/activity/<ref>/<lang>/<version>`.** The history is on Postgres (`chunk_edition_history`), but
  the page is for signed-in readers only (the endpoint answers 401 to others) and each item names the user who made
  the change (`user{name, profileUrl}` from Django's users and profiles): user data, which stays out of `/api/tm/`
  (rule 6). reader-next reads it on its server with the reader's cookie, as before.
- **Compare (`/compare`): `/api/name`, `/api/texts/<ref>?...firstAvailableRef=1&fallbackOnDefaultVersion=1` and
  `/api/shape/<title>`.** Not built in this step (see "Not done" below the timings). `/api/name` (0.9 ms) and
  `/api/shape` (1.0 ms) are in-memory reads that would stay as they are.

`/api/bulktext/<refs>`, whose only caller was the topic page, is replaced by `/api/tm/topic` and `/api/tm/texts`
(Topics, below).

### Links and related (`text_model/api/links.py`, `related.py`)

SQL in `text_model/repository/api_links.py` (the candidate search is `_REF_HITS_SQL` of
`text_model/repository/links.py`, Decided item 55, so the set of links is the one the old endpoint serves on
Postgres); tests in `text_model/api/tests/links_api_test.py`; client in
`reader-next/src/lib/connections/tm-links.ts`, used by `features/reader/TextColumn.tsx` (dots),
`features/reader/ConnectionsPane.tsx` (summary, lists) and `features/workspace/links.tsx` (linked panels).

Both endpoints replace `/api/links/<section>?with_text=0&with_sheet_links=1` (every link of the section, 6 MB for
Genesis 1, counted, filtered and sorted in the browser); the list with `text=1` also replaces the
`/api/v3/texts/<section>` request the sidebar made for every linked section on screen.

#### `GET /api/tm/links/<ref>/summary` — counts of the links of a section, range or segment

No parameters. `cells` rows are `[segment, book, count, hasEn]`, indexes into `segments` and `books`; a fifth number,
when present, is the count for the dot beside the segment (two links stored between the same two places, one each
way, are one connection in a list and two in the old dots). The dots (under any sidebar filter) and the category /
book summary of the section or of one segment are sums of `cells`; for a selection of several segments the reader
asks the summary of their range (`Genesis 1:1-3`), where a link on a range of verses counts once. `books` come in the
order of their first link, `count` and `hasEn` are for the whole ref. `essays` are the essay links (a handful at
most) as the list gives links, without `anchorRefExpanded`.

```json
{
  "ref": "Berakhot 2a",
  "heRef": "ברכות ב׳ א",
  "book": "Berakhot",
  "segments": ["Berakhot 2a:1", "Berakhot 2a:2", "..."],
  "books": [
    {
      "category": "Commentary",
      "collectiveTitle": { "en": "Rosh", "he": "רא\"ש" },
      "indexTitle": "Rosh on Berakhot",
      "count": 1,
      "hasEn": true
    },
    "..."
  ],
  "cells": [[0, 1, 3, 1], [0, 2, 2, 1], [0, 3, 1, 1], "..."],
  "essays": [{ "id": "...", "type": "essay", "displayedText": { "en": "...", "he": "..." }, "...": "..." }]
}
```

Warm: 6 to 10 SQL statements (two to resolve the ref, the candidates with both ends in one statement, then
placements, work titles, anchors' segments and which sources have an English version), 33 KB for Berakhot 2a and
201 KB for Genesis 1 (the old answer: 265 KB and 5.9 MB).

#### `GET /api/tm/links/<ref>` — the links, filtered, sorted, a page at a time

| Parameter         | Meaning                                                                                                                                           |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| `name`            | a category (`Commentary`) or a collective title (`Rashi`)                                                                                         |
| `category`        | narrows a title to one category (`name=Rashi&category=Quoting Commentary`)                                                                        |
| `index`           | one book by its title (linked panels: `index=Rashi on Genesis&limit=1000`)                                                                        |
| `essay`           | the essay links with that display title; without it essay links are left out                                                                      |
| `sort=he`         | sources in Hebrew ref order (default English); the order is the sidebar's (`sortLinks`)                                                           |
| `offset`, `limit` | page (default 20, at most 1000); `total` is the count of the whole filtered list                                                                  |
| `text=1`          | each link with the text of its source: default primary and translation versions as the old text API picks them, stored HTML, linker spans applied |

```json
{
  "ref": "Berakhot 2a:1",
  "heRef": "ברכות ב׳ א:א׳",
  "book": "Berakhot",
  "total": 2,
  "offset": 0,
  "limit": 20,
  "links": [
    {
      "id": "10668035",
      "type": "commentary",
      "category": "Commentary",
      "collectiveTitle": { "en": "Rashi", "he": "רש\"י" },
      "indexTitle": "Rashi on Berakhot",
      "anchorRef": "Berakhot 2a:1",
      "anchorRefExpanded": ["Berakhot 2a:1"],
      "anchorVerse": 1,
      "sourceRef": "Rashi on Berakhot 2a:1:1",
      "sourceHeRef": "רש\"י על ברכות ב׳ א:א׳:א׳",
      "source": {
        "book": "Rashi on Berakhot",
        "sections": [3, 1, 1],
        "toSections": [3, 1, 1],
        "sectionRef": "Rashi on Berakhot 2a:1"
      },
      "commentaryNum": 1.0001,
      "text": {
        "primary": { "versionTitle": "Vilna Edition", "lang": "he", "dir": "rtl", "parts": ["<html>"] },
        "translation": {
          "versionTitle": "Sefaria Community Translation",
          "lang": "en",
          "dir": "ltr",
          "parts": ["<html>"]
        }
      }
    }
  ]
}
```

An essay link also has `displayedText` and `anchorVersion`. `text` is `null` for a source the endpoint does not
render (a dictionary entry, whose text is the lexicon's): the reader asks the text API for that one, as before. A
ref that does not exist is 404; a ref links cannot be read of is 400. `text=1` adds 4 SQL statements (placements of
the sources, editions with text in the linked sections, versions of the works, cells with stored HTML) and one
MongoDB query on `marked_up_text_chunks` for the page; 11 to 17 statements in all.

A row does not say whether its source has an English version (`sourceHasEn` of the old rows): the reader shows that per
category and book, from the summary's `hasEn`, and reads it on no row. The summary asks it in a statement of its own, once
per source: inline in the statement that reads the links it cost 39 ms of 128 for Exodus 20.

What a page costs. The links of the ref are found, filtered, deduplicated and counted for every page (`total`), as slim
rows. Names are read for the page only: the order is by verse and then by the source's ref, and a ref begins with its
book's title, so the verse and the book alone say which links the page falls among (`_page`,
`RefLinks.in_title_order`); only those are named and sorted. What is left per page is the statement that finds the
links. To drop that too, the answer would have to carry a cursor (verse, book, comment number, link id) and the
statement would have to filter and order by it, which needs the title order and the category of the books in the
database; or the ordered link ids of a ref and filter would be kept in a cache that link writes clear. Neither is done.

A filter that names few books is applied in the statement that reads the links: the category and collective title of
a book are the library's, not columns, so the endpoint first lists, from the index records in memory, the books the
filter can name (`_books_of_filter`: `index`, a collective title, a category of at most 500 books), and the statement
keeps only the links whose other end is in one of those works (`LEAN_IN_BOOKS_SQL`). A filter by a whole category of
commentaries (5,460 books are "Commentary") is applied after the read, as before. The statement still visits every
link end of the ref and the other end of each to learn its work (for Genesis 1:1: 2,743 ends, 20 ms, to return the 11
links into Rashi), because nothing stored on a link end says which work the other end is in.

#### `GET /api/tm/related/<ref>` — what is attached to a section besides links

`text_model/api/related.py`, SQL in `text_model/repository/api_related.py` (the candidate search is `REF_HITS_SQL` of
`text_model/repository/topics.py`, Decided items 55-57 and 63, so the set of items is the one the old endpoint serves
on Postgres); tests in `text_model/api/tests/related_api_test.py`; client in
`reader-next/src/lib/connections/tm-related.ts`, entered from `related.ts` (`fetchSectionResources`) and
`webpages.ts` (`webPagesQueryOptions`).

Replaces the topics, manuscripts, media and guides of `/api/related/<section>?with_links=0&sheets=count`. No
parameters; any ref with text can be asked (the reader asks sections). Every item names the place it is anchored to
(`anchorRef`) and `segments`, the indexes into `segments` (the segment refs of the ref, in reading order) of the
segments of the ref it covers; the reader files each item under those. What many items share comes once, in a table
the items name by index: `topics` and `dataSources` for `topicLinks` (the ref-topic links, in the old order: most
relevant first), `manuscripts` for `manuscriptPages`, `media` (the recordings) for `mediaClips`. `guides` are anchors
only (the reader counts them). A topic's `description` is there when it is published; `pr` is the link's rank.

```json
{
  "ref": "Genesis 1",
  "heRef": "בראשית א׳",
  "book": "Genesis",
  "segments": ["Genesis 1:1", "Genesis 1:2", "..."],
  "topics": [
    { "slug": "creation", "title": { "en": "Creation", "he": "בריאה" }, "description": { "en": "...", "he": "" } }
  ],
  "dataSources": [{ "en": "Curation of the Sefaria Learning Team", "he": "..." }],
  "topicLinks": [{ "topic": 0, "dataSource": 0, "pr": 22.05, "anchorRef": "Genesis 1:1", "segments": [0] }],
  "manuscripts": [
    {
      "slug": "leningrad-codex-(1008-ce)",
      "title": "Leningrad Codex (1008 CE)",
      "heTitle": "...",
      "description": "...",
      "heDescription": "...",
      "license": "...",
      "source": "..."
    }
  ],
  "manuscriptPages": [
    {
      "manuscript": 0,
      "pageId": "LC_Folio_1v",
      "image": "https://...jpg",
      "thumbnail": "https://..._thumbnail.jpg",
      "anchorRef": "Genesis 1:1-26",
      "segments": [0, 1, "..."]
    }
  ],
  "media": [
    {
      "url": "https://.../Bereshit-1.mp3",
      "source": "PocketTorah",
      "sourceHe": "...",
      "sourceSite": "...",
      "license": "CC-BY-SA",
      "description": "...",
      "descriptionHe": "..."
    }
  ],
  "mediaClips": [{ "media": 0, "start": "2.028362", "end": "9.018015", "anchorRef": "Genesis 1:1", "segments": [0] }],
  "guides": [{ "anchorRef": "Pirkei Avot 1:1", "segments": [0] }]
}
```

A ref that does not exist is 404; an address without text is 200 with empty lists. Warm: 5 to 8 SQL statements (two
to resolve the ref; the found targets of every kind in one statement; the placements that bound anchors reaching out
of the ref; then one statement each for the link rows, the topics, the manuscript pages and the recordings, when
there are any). 35 KB for Genesis 1, 10 KB for Berakhot 2a (the old answer: 129 KB and 23 KB). Not here: sheets (see
below) and a user's notes.

#### `GET /api/tm/related/<ref>/websites` — the web pages citing a segment

Replaces `/api/related/<segment>/websites`. `<ref>` is a segment, or a range of segments of one section (anything
else is 400); a range is answered as its segments together, each page once.

| Parameter         | Meaning                                                        |
| ----------------- | -------------------------------------------------------------- |
| `offset`, `limit` | page (default 500, at most 1000); `total` counts all the pages |

Pages come in the old endpoint's order (the reader sorts them by interface language itself). A page names its site by
index into `sites` (the sites of the pages listed) and the segments of the ref its `anchorRef` covers. As in the old
endpoint: pages of sites on the allow list, with a title, updated in the last year; of the copies of one page (same
title, same places cited) the latest; titles and descriptions cleaned by the same functions.

```json
{
  "ref": "Psalms 23:1",
  "heRef": "...",
  "book": "Psalms",
  "segments": ["Psalms 23:1"],
  "total": 71,
  "offset": 0,
  "limit": 500,
  "sites": [
    {
      "name": "My Jewish Learning",
      "domain": "myjewishlearning.com",
      "favicon": "https://www.google.com/s2/favicons?domain=myjewishlearning.com"
    }
  ],
  "pages": [
    {
      "site": 0,
      "url": "https://myjewishlearning.com/article/jewish-symbols/",
      "title": "Symbolism in the Bible",
      "description": "...",
      "linkerHits": 1501,
      "anchorRef": "Psalms 23:1-6",
      "segments": [0]
    }
  ]
}
```

`authors` and `articleSource` are present on the pages that have them. 5 SQL statements. The reader asks with `limit=1000` and a further page only when `total` is larger.

#### Sheets, related, notes

- **Sheets in connections.** `with_sheet_links=1` of the old request mixed library sheets into the links. Sheets
  did not move to Postgres and are not links of the text model, so `/api/tm/links` has none: with the flag on the
  connections panel shows texts only. A reader that wants them needs a separate call on the sheets domain (no
  endpoint exists today that answers only the anchors and counts; `/api/sheets/ref/<ref>` returns whole sheets).
- **Sheets among the related resources.** `/api/tm/related` has no sheets either (below). With the flag on the reader
  asks the old `/api/related/<section>?with_links=0&sheets=count` for the section's public sheets alone, beside the new
  request (the old endpoint has no parameter that answers only sheets, so its topics, manuscripts and media are computed
  and unread), and its own private sheets as before (`?private=1`). A sheets endpoint that would replace both uses
  needs, for a ref, per public sheet: its `id` (a selection counts distinct sheets, and the reader's own sheets from
  the private request are told apart by id), the ref it is anchored to and the indexes of the ref's segments it covers;
  and for the sheets of collections listed in the library (the ones `with_sheet_links=1` turns into links): the title
  and the collection's category and collective title (`format_sheet_as_link`), so they can join the dots, the summary
  and the lists. `_slim_sheets_for_ref` (sefaria/sheets.py) already reads exactly the first part in one MongoDB query.
- **Notes.** reader-next reads only the signed-in user's notes (`/api/notes/<ref>?private=1`, inventory 3.16); it
  never reads public notes. User data stays out of `/api/tm/` (rule 6), so no notes endpoint is needed and
  `text_model/api/notes.py` was not created.

### Book, catalog, names (`text_model/api/book.py`, `catalog.py`)

SQL in `text_model/repository/api_book.py`; tests in `text_model/api/tests/book_api_test.py` and
`catalog_api_test.py`; client in `reader-next/src/lib/book/tm-book.ts`, `src/lib/toc/tm-toc.ts`,
`src/lib/catalog/index-details.ts`, `src/lib/text/commentary.ts`, `src/lib/translations/terms.ts`.

#### `GET /api/tm/book/<title>` — a book: its metadata and its table of contents, resolved

Replaces `/api/v2/index/<title>?with_content_counts=1&with_related_topics=1` (book page, About box, navigation pane,
index editor). The old answer is the index record with its schema; reader-next rebuilt the table of contents from
`schema`, `alts`, `content_counts`, `lengths`, `toc_zoom`, `index_offsets_by_depth`, `refs`, `offset`, `addresses`,
`skipped_addresses` and `headwordMap` (a port of the old schema renderer, `src/lib/toc/model.ts`). The new answer
holds the tree already resolved: every structure, every node with its titles, and for each content node the sections
that have text, each with its label in both languages and its ref. The client only lays it out (which place is
current, which headings are collapsed); it derives no address, daf number, skipped address or zoom level.

| Parameter  | Meaning                                                      |
| ---------- | ------------------------------------------------------------ |
| `toc=0`    | leave out `toc` and `firstSectionRef` (no availability read) |
| `topics=0` | leave out `relatedTopics`                                    |

A title variant (`Gen`) or a node's title (`Pesach Haggadah, Kadesh`) is answered with its book (`title` is the
canonical one, as the old endpoint); an unknown title is 404. Optional fields are absent when the book has none.

```json
{
  "title": "Berakhot",
  "heTitle": "ברכות",
  "categories": ["Talmud", "Bavli", "Seder Zeraim"],
  "heCategories": ["תלמוד", "בבלי", "סדר זרעים"],
  "corpus": "Bavli",
  "dependence": null,
  "baseTextTitles": [],
  "baseTextMapping": null,
  "collectiveTitle": null,
  "enShortDesc": "...",
  "compPlace": "Talmudic Babylon",
  "compDate": [450, 550],
  "pubDate": [1483],
  "compDateString": { "en": " (c.450  – c.550 CE)", "he": "..." },
  "compPlaceString": { "en": "Talmudic Babylon", "he": "..." },
  "sectionNames": ["Daf", "Line"],
  "titleVariants": ["Berakhot", "..."],
  "heTitleVariants": ["..."],
  "relatedTopics": [{ "slug": "prayer", "title": { "en": "Prayer", "he": "תפילה" } }, "..."],
  "firstSectionRef": "Berakhot 2a",
  "toc": {
    "default": "Chapters",
    "structures": [
      {
        "key": "Chapters",
        "root": {
          "t": "group",
          "nodes": [
            {
              "t": "map",
              "title": { "en": "Chapter 1; MeEimatai", "he": "מאימתי" },
              "whole": "Berakhot 2a:1-13a:15",
              "ref": "Berakhot 2a:1",
              "links": [["2a", "ב.", "Berakhot 2a:1-14"], ["2b", "ב:", "Berakhot 2b"], "..."]
            }
          ]
        }
      }
    ]
  }
}
```

Also: `authors` (`[{en, he, slug}]`), `enDesc`, `heDesc`, `heShortDesc`, `pubPlace`, `pubDateString`,
`pubPlaceString`, `dedication` (`{en, he}`), `lexiconName` (a dictionary), `heCollectiveTitle`, `heBaseTextTitles`.
`titleVariants`, `heTitleVariants`, `compDate`, `pubDate` and `sectionNames` are read only by the index editor.

`toc.structures` lists the schema (`key: "schema"`) and then each alternate structure, without those the index
excludes from its table of contents (`exclude_structs`; the Torah's `Parasha` is kept, marked `excluded`, because the
reader shows the portions beside the chapters). `toc.default` is the structure shown first. A structure's `root` is a
node; a node is one of:

| `t`       | Fields                                                                        | What it is                                                                                                                                                                                              |
| --------- | ----------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `group`   | `title {en, he}`, `ref`, `open`, `nodes`                                      | A heading with nodes below. `ref` names the node, for comparing with the place on screen; `open: true` = never shown collapsed (a default node, or one with `includeSections`). A root has only `nodes` |
| `jagged`  | `title`, `ref`, `default`, `open`, `depth`, `sectionNames`, `tocZoom`, `body` | A content node. `body` is a level (below). A root has no title                                                                                                                                          |
| `link`    | `title`, `ref`                                                                | A titled node one level deep: the title links straight to its text                                                                                                                                      |
| `map`     | `title`, `whole`, `ref`, `links`                                              | A leaf of an alternate structure: `whole` is all of it, `ref` where it starts; `links` its sections when it lists them, else it is one link to `whole`                                                  |
| `letters` | `title`, `links`                                                              | A dictionary: `[letter, ref]` per letter                                                                                                                                                                |

A level of a content node is `{"sections": [[index, label, Hebrew label, level], ...]}` while more than two levels
remain (a section with its own level below: "Chapter 3" over its verses), then `{"links": [...]}`. A link is
`[label, Hebrew label, ref]`: `["2a", "ב.", "Berakhot 2a"]`. Only sections with text in some version are listed; the
label is the reader's (a daf for Talmud, a folio column, a year, else the number and its Hebrew numeral); with
`toc_zoom` the ref goes down to the first place with text, as before (`"Book 1:1:2"`).

**Size: what comes collapsed.** Lists at the top of a node are always written out. In a grid inside a section (a
text three or more levels deep) and in the sections of a `map`, two or more consecutive plain numbers come as one run
of four items `[first label, text before the ref's number, first number of the ref, count]`:
`[4, "Rashi on Genesis 1:", 4, 9]` stands for the nine links labelled 4 to 12 with refs `Rashi on Genesis 1:4` to
`1:12`. Address types with their own labels (Talmud, Folio, Year) are never runs. Measured: Genesis 8.8 KB (old
15.6), Berakhot 8.2 (17.9), Siddur Ashkenaz 79 KB (195), the Zohar 457 KB (1.43 MB: its `Essay` structure has 1,879
nodes over 16,852 sections). The one shape that grows is a text three levels deep: Rashi on Berakhot 36 KB against
30, because its sections come as labels and runs where the old answer has bare counts.

Warm: 3 SQL statements (the work's id; `text_availability_node` for the positions with text of the content nodes; the
related topics counted in one statement over `resource_target`, `ref_topic_link` and `topic_title`), plus the
library's own reads for authors and places (0 to 2). The schema, alternate structures and titles are the in-memory
library's. An index that excludes its schema reads the positions of one node only (what `firstSectionRef` and the
split of a `map`'s whole ref need).

#### `GET /api/tm/book-meta/<title>` — the fields read wherever a ref is opened

Replaces `/api/v2/raw/index/<title>` (8.4 KB for Genesis), of which reader-next reads `corpora[0]` (the key of the
version preference) and the commentary fields (`commentaryToBase`, linked panels). No parameters, no statement.

```json
{
  "title": "Rashi on Genesis",
  "corpus": null,
  "dependence": "Commentary",
  "baseTextTitles": ["Genesis"],
  "baseTextMapping": "many_to_one",
  "collectiveTitle": "Rashi"
}
```

`/api/tm/passage` already carries the corpus of the text opened, so with the flag on `reader-route.ts` asks this
endpoint only where the passage has none; the remaining callers are `TextPanel.tsx` (remembering a chosen
translation), `workspace/open-ref.ts` and `workspace/links.tsx`.

#### `GET /api/tm/terms` — the Hebrew names of the library's terms

Replaces the read of `/data.js` (9.4 MB) by reader-next's server, which took its `terms:` line. The translations page
reads only `terms[name].he`, so the answer is that half: `{"terms": {"Exodus": "ספר שמות", "Tanakh": "תנ\"ך", ...}}`,
93 KB, from the library's in-memory term mapping (no statement). No parameters.

#### Kept on the old endpoints, and why

- **The library's table of contents, `/api/index`.** Served from the in-memory tree, as fast on Postgres as on
  MongoDB (19 ms in process here; step 5: 42.3 / 40.7), kept 10 minutes by reader-next's server and a day by browsers.
  Of the 4.0 MB answer reader-next reads every field of a book and of a category except `commentator`,
  `heCommentator` (336 KB together), `enComplete`, `heComplete` (47 KB), `name` and `nodeType`: a slimmer answer would
  save about 10%. Not built. `/api/category` is not called by reader-next.
- **Names, `/api/name/<q>`.** Completion comes from the library's in-memory autocompleter and ref recognition from
  `Ref`; 0.9 ms on both stores. With `ref_only=1` it already answers a typed ref with its parts (`ref`, `url`,
  `index`, `book`, `sections`, `internalSections`, `is_book`, `is_segment`), which is what a `resolve` endpoint would
  return; user and collection completions are not text model data. The ref arithmetic left on the client compares
  two refs it already holds (is the place on screen inside this heading: `toc/refs.ts`; the sections of a range:
  `text/plan.ts`), where a request per comparison would be worse. `/api/tm/passage` and `/api/tm/book` now deliver
  refs with their parts where the client used to build them (segment refs, table of contents links).
- **`/api/shape/<title>`** is asked only by Compare, for a ref above section level (1.0 ms). Compare still reads the
  old texts endpoint, so it was left; the sections of a node are in `toc` of the book answer when Compare moves.
- **`/api/terms/<name>`** (the index editor's check before it creates a term) and the index editor's `POST` are
  writes' companions and stay.

### Topics (`text_model/api/topics.py`)

SQL in `text_model/repository/api_topics.py`; tests in `text_model/api/tests/topics_api_test.py`; client in
`reader-next/src/lib/topics/tm-topics.ts`, entered from `topic-page-source.ts` (page, texts), `toc-source.ts` and
`topic-toc.ts` (topics TOC, A-Z list), `topics-api.ts` (A-Z list in the browser) and `src/lib/connections/entity.ts`
(the popup on a name). Pools are Django's tables (`django_topics`, default database), read through its manager.

#### `GET /api/tm/topic/<slug>` — a topic page in one request

Replaces, for opening a topic page: `/api/v2/topics/<slug>?annotate_time_period=1&with_html=1&with_links=1&...`
(asked with an `interfaceLang` cookie, which ordered the sources), the first `/api/bulktext/<refs>` requests of the tab
shown, and what reader-next's server read beside them to finish the page: the topics TOC (the category and its
subtopics), the A-Z list (is the topic listed: `noindex`) and the library TOC (each source's book).

| Parameter        | Meaning                                                                                                                                                                                                                                      |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `lang=en` / `he` | the interface language the sources are ordered for (default `en`; the old endpoint read the cookie)                                                                                                                                          |
| `text=N`         | (at most 100) add `text` to the first N sources of each list the page can open on: Top Citations, and Sources with the notable ones (a published title or prompt in `lang`) first, so the first N of Notable Sources too. The reader asks 70 |
| `translation`    | the reader's translation language (`transLangPref` of the old bulktext): the `en` side is read from the versions in that language                                                                                                            |

```json
{
  "slug": "parashat-bereshit", "primaryTitle": {"en": "Parashat Bereshit", "he": "פרשת בראשית"},
  "description": {"en": "...", "he": "..."}, "timePeriod": {"name": {...}, "yearRange": {...}},
  "image": {"uri": "...", "caption": {"en": "...", "he": "..."}}, "ref": {"en": "Genesis 1:1-6:8", "he": "...", "url": "Genesis.1.1-6.8"},
  "parasha": "Bereshit", "portalSlug": "...", "learnMore": {"enWikiLink": "https://..."},
  "pools": ["library", "..."], "noindex": false,
  "categories": [{"slug": "torah-portions", "en": "Torah Portions", "he": "פרשות השבוע"}],
  "siblings": [{"slug": "parashat-bereshit", "en": "...", "he": "..."}],
  "linkGroups": [{"slug": "related-to", "title": {...}, "pluralTitle": {...},
                  "links": [{"topic": "adam", "title": {...}, "tfidf": 0.12, "shouldDisplay": true, "pools": [...]}]}],
  "sourceGroups": [{"linkType": "about", "sources": [
     {"ref": "Genesis 1:1", "book": 0,
      "order": {"availableLangs": ["en", "he"], "numDatasource": 1, "tfidf": 0.3, "pr": 12.1, "curatedPrimacy": {"en": 0, "he": 0}, "compDate": -1000},
      "descriptions": {"en": {"title": "...", "prompt": "...", "published": true, "reviewState": "reviewed"}},
      "text": {"heRef": "בראשית א׳:א׳", "he": "<html>", "en": "<html>"}}]}],
  "books": [{"title": "Genesis", "categories": ["Tanakh", "Torah"], "primaryCategory": "Tanakh", "heCategory": "תנ״ך"}],
  "works": [{"url": "/texts/...", "title": {...}, "description": {...}}]
}
```

The sources are the old endpoint's in its order (`sort_and_group_similar_refs` reused as it is: by relevance for the
interface language, sources on overlapping places merged), texts only (no sheets: the Library's tabs never list them).
`order` holds the numbers the page sorts by with their defaults filled in (`normalizeOrder`), a description only the
fields read (`hasAiContext` for `ai_context`). `text` is the old bulktext's: per direction (`he` right-to-left
versions; `en` left-to-right ones, or those in `translation`) each segment from the first version in version order
that has it, the stored HTML, cut to 500-600 characters (`TextChunk.as_sized_string`, footnotes removed); a
dictionary entry's text is the lexicon's, read by the old code. `noindex` is reader/views.py `topic_page`'s rule;
`siblings` the first 20 subtopics of the category (the side column's fallback); `linkGroups` only the groups the side
column shows. A slug that does not exist is 404.

Warm: 8 to 11 SQL statements (44 for an author, below; the topic with its titles and person row; its links to topics and those topics; the
sources with their targets, descriptions and the segments of ranges; their refs; the texts with stored HTML in one
statement, two for a long source), plus one on Django's pool tables. For an author, the works are grouped by the old
code (`AuthorTopic.get_aggregated_urls_for_authors_indexes`) with the library's index records in memory instead of
its two index scans (1.5 s for Rashi on the Postgres face).

#### `GET /api/tm/texts?ref=...&ref=...` — the sized texts of refs

Replaces `/api/bulktext/<refs>?asSizedString=true&minChar=500&maxChar=600[&transLangPref=]` for the texts after the
first 70 of a tab (the topic page was its only caller). `ref` repeated (at most 100), `translation` as above. Answer
`{"texts": [{"asked", "ref", "heRef", "he", "en"}]}` in the order asked; a ref the library does not know is
`{"asked", "error": true}`. 3 SQL statements for 70 refs. The client splits the refs so a query stays under 3,500
characters.

#### `GET /api/tm/topic/<slug>/brief` — the popup on a name in the text

Replaces `/api/v2/topics/<slug>?annotate_time_period=1&with_html=0&...` (`entity.ts`): `{slug, primaryTitle,
description, timePeriod}`, and for an ambiguous name `possibilities`, each the same four fields. 1 to 3 statements.

#### `GET /api/tm/topics/toc` and `GET /api/tm/topics` — the topics TOC and the A-Z list

- `topics/toc` replaces `/api/topics-toc`: the library's in-memory tree with only the keys read (`slug`,
  `primaryTitle`, `shouldDisplay`, `displayOrder`, `pools`, `description`, `categoryDescription`, `children`), as
  `{"toc": [...]}`, serialized once per tree. No statement. 1.66 MB (old 1.84).
- `topics` replaces `/api/topics?limit=0` (`get_all_topics(min_sources=3, textual_only=True)` on the Library pool):
  `{"columns": ["slug", "en", "he", "titlesEn", "titlesHe", "description"], "topics": [[...], ...]}`, most sources
  first, `description` only when published. The adapter makes each row a `TopicListItem` with `shouldDisplay: true`
  and `pools: ["library"]` (what put it in the list). 3 statements: the slugs of the pool (Django), the topics with
  their counts, their titles.

#### `GET /api/tm/topics/pool/<pool>?n=` — the landing page's cloud

Replaces `/api/topics/pools/<pool>?n=`, which built every topic of the sample with `Topic.init` to serve its whole
record: `{"topics": [{slug, primaryTitle}]}`, the random sample of Django's manager (`sample_topic_slugs`, as before) in
its order, with the titles the cloud shows. `n` default 10, kept within 1 to 200. 1 SQL statement and Django's sample.

#### Kept on the old endpoints, and why

- **`/api/topics/library-count`, `/api/topics/trending`, `/_api/topics/featured-topic`.** The library count is one
  count on Django's pool tables, cached a day. Trending topics come from Google Analytics (not reachable here, so
  nothing could be compared); the old endpoint then reads their topics in one query. The featured topic is Django's
  topic of the day (empty here) and one topic; the card reads its `secondary_image_uri`, which no column of
  `django_topics_topic` was checked to hold. Not built.
- **The sheets of a topic** (`with_refs` of sheets, the Voices module) and analytics: sheets did not move.
- **The moderators' reads before a write** (`topic-page-source.ts`, every ref-topic link with its descriptions and
  prompts, with credentials) and the writes (generate, publish, mark reviewed) stay on the old endpoints.

### Lexicon (`text_model/api/lexicon.py`)

Reads in `text_model/repository/api_lexicon.py`; tests in `text_model/api/tests/lexicon_api_test.py`; client in
`reader-next/src/lib/lexicon/tm-words.ts`, entered from `lookup.ts` (`lexiconQueryOptions`, the dictionary box).

#### `GET /api/tm/words/<word>` — the dictionary entries of a selected or typed word

Replaces `/api/words/<word>?always_consonants=1&never_split=1[&lookup_ref=<segment ref>]`. `<word>` is one word or
two or three taken as one form (never split), NFC. The lookup is the old one (`LexiconLookupAggregator`): the word as
written and its consonants are both tried; with `ref`, of the forms of a spelling those attested at the ref are kept
when there are any; entries come in the old order (by stored id, the ones a form marks `primary` first).

| Parameter | Meaning                                                                                |
| --------- | -------------------------------------------------------------------------------------- |
| `ref`     | the segment the word was selected in (absent for a word typed into the dictionary box) |

An entry's dictionary is named by index into `lexicons` (the old answer repeats its whole details in every entry). An
entry carries `content` (the body as the dictionary stores it: senses, definition, morphology ...) and, when stored,
`altHeadwords`, `languageCode`, `languageReference`, `notes`, `derivatives` and BDB's `peculiar`, `allCited`,
`ordinal`, `occurrence`, `occurrences`, `brackets`, `headwordSuffix`.

```json
{
  "word": "בְּרֵאשִׁ֖ית",
  "ref": "Genesis 1:1",
  "lexicons": [
    {
      "name": "BDB Augmented Strong",
      "toLanguage": "eng",
      "textCategories": ["Tanakh, Torah", "Tanakh, Prophets", "Tanakh, Writings"],
      "source": "Open Scriptures on GitHub",
      "sourceUrl": "https://github.com/openscriptures/strongs",
      "attribution": "...",
      "attributionUrl": "..."
    },
    "..."
  ],
  "entries": [
    {
      "lexicon": 0,
      "headword": "רֵאשִׁית",
      "content": { "senses": ["..."] },
      "altHeadwords": ["..."],
      "languageCode": "...",
      "allCited": true
    },
    "..."
  ]
}
```

A word with no entry is 200 with empty lists; a `ref` the library does not know is 404. Reads: Postgres only, no
MongoDB query. One statement (`api_lexicon._ENTRIES_SQL`) finds the forms of both spellings on the indexes of
`word_form (form)` and `word_form (consonantal_form)`, keeps of each spelling's forms those attested at the ref when
any is (`attested_chunk_ids && <the chunks of the ref>`), and reads the entries their WORD_FORM_LOOKUP rows name, with
their lexicons and only the stored fields read, primary first (`is_primary`), then by id. With a ref, one statement
before it names the ref's node (`AddressResolver`, the path query; a dictionary ref takes one more for its entry's
position): 1 statement typed, 2 selected. The old read: one MongoDB query per spelling and another when no form is
attested (2 to 4), then 5 to 58 statements (the entries, the neighbouring headwords, a lexicon per entry).

"Attested at the ref" is the old test, `refs: {$regex: "^<normal ref>"}` over a form's stored ref strings: a ref is a
prefix of a stored one. `prefix_place` turns it into address intervals on the ref's node: the ref itself and, when its
last number is written in decimal digits, the numbers that extend it (`Genesis 1:1` also covers `Genesis 1:10`..`19`
and `1:100`..`199`; `Berakhot 2a:1` covers `2a:10`..`19`; a daf such as `Berakhot 2a` covers only itself), read in
the same statement as a CTE over `placement (node_id, address_numbers)`. The loader stores a stored range by its first
chunk, so a stored `Genesis 1:1-3` is found from `Genesis 1:1` and not from `Genesis 1:2`, as before.

**Word forms on Postgres (2026-12-10).** The tables WORD_FORM and WORD_FORM_LOOKUP (later phase, migration
`0005_later_phase`, complete-model.md 6.3) were empty, and the old lookup could not be reproduced from them: 745
lookups are `primary: true` (each the only lookup of a form generated by `adjust_most_common_talmud_words`) and the
lookup lists their entries first; WORD_FORM_LOOKUP had no column for it (of the 1,484 spellings that reach a primary
form, 1,299 would have changed order: `היום`, `שור`, `הבית`, `הא` ...). Done, with the owner's approval, on the local
database:

- Migration `text_model/migrations/0023_word_form_lookup_primary_and_form_indexes.py`: `word_form_lookup.is_primary`
  (boolean, not null, default false), indexes `word_form_form` on `word_form (form)` and `word_form_consonantal_form`
  on `word_form (consonantal_form)`. Nothing else was needed: a lookup's `strong_number` (544 lookups) is resolved
  at load time to the entry it picks, and `language_code` (126,785 forms) is read by no lookup and is not kept.
- Loader `text_model/migration/word_forms.py` (`manage.py load_text_model --domain word_forms`; idempotent, stable ids
  through the id map, batches of `--batch-size`, report `reports/load_word_forms.md`): 370,008 forms (= MongoDB),
  262,408 with attested chunks (= MongoDB's forms with `refs`), 601,772 lookups giving 642,913 lookup rows (one per
  entry named: 30,426 lookups name more than one entry, Strong's repeated headwords), 745 primary rows (= MongoDB).
  Skipped and reported: 220 lookups naming no entry (201 BDB Augmented Strong, 19 Klein; their forms are kept, since
  a form narrows the lookup at a ref whatever it names), and 25,669 of the 163,016 distinct stored refs that name no
  chunk (584,498 of 6,028,475 ref occurrences): 25,660 segments without text, almost all in tractates whose
  segmentation changed since the forms were made (`Chullin 65a:20` where the daf now has fewer segments: Chullin,
  Niddah, Bekhorot, Arakhin, Keritot, Temurah, Meilah, Tamid), 8 that no longer parse, 1 empty range. 0.8 minutes.
- `WordForm` (the old class) stays on MongoDB (`storage_domain = None`), so `/api/words` and every other old caller
  behave as before. A word form written through the old classes (an import of a dictionary's forms) reaches the
  tables only by rerunning the loader; rerun it also after `texts` or `structures` (chunk ids, entry ids), whose
  `--truncate` empties it first.

#### Kept on the old endpoints, and why

- **Completion, `/api/words/completion/<word>[/<lexicon>]`.** Served from the library's in-memory tries (no statement
  on either store), answer `[[headword, form], ...]` is already what the box reads.
- **The moderator's entry editor, `/api/lexicon-entry/...`** reads the whole stored entry it is about to write back:
  a write's companion, with credentials.

## Differences from the old answers

Listed per domain: what the reader type built from the new answer has that differs from the old one, and why.

### Text

Live comparison (`reader-next/src/lib/text/tm-passage.tm-live.test.ts`, 82 cases) and the backend tests
(`text_model/api/tests/text_api_test.py`, 86 cases) pass with these differences, each one asserted there:

| Difference                                                                                                                                                                              | Why                                                                                                                |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| A segment with no text in both versions shown is not listed (the old answer pads with `""`)                                                                                             | An empty cell is not a segment; the reader skipped them already                                                    |
| Version metadata holds only the fields the reader reads, plus `key`; an absent field is `""` (`versionSource`: `null`); `formatAsPoetry` is left out                                    | Rule 2 and rule 4. The adapter drops `key`, so `VersionMeta` is the same                                           |
| `TextPassage.corpus` is set (optional field, new)                                                                                                                                       | Saves the raw index request of `reader-route.ts`; with the flag off it stays undefined and the old request is made |
| For a ranged ref, `availableVersions` (and so the default version) is limited to versions with text in the range; the old answer lists those with text anywhere in the sections touched | The stricter answer is the correct one for the passage shown. Tests check the new list is an ordered subset        |
| A ref above section level is answered with its first section with text (`asked` names the request) instead of the old pair `/api/ref` + second texts request                            | One request. The reader stores the answer under both refs                                                          |
| An address with no text is 200 `empty: true` with its neighbours; the adapter raises the same `SefariaApiError` (404, "We have no text for ...")                                        | Removes the probing `/api/texts` request                                                                           |
| `warnings` items are `{slot, code, message}`                                                                                                                                            | Only their count is read                                                                                           |
| Opening `Pesach Haggadah` (the book) opens `Pesach Haggadah, Kadesh`; the old path ended in "not found", because `/api/ref` names a first section without its sections                  | Improvement                                                                                                        |
| Linker spans are matched to segments by segment ref; the old code consumed a positional queue                                                                                           | Same output on every ref compared; not exposed to an offset when a segment is missing                              |
| A one-segment passage gets no alt-structure marker                                                                                                                                      | Mirrors the old behaviour (kept on purpose, looks like an old quirk)                                               |
| A dictionary segment ref (`Jastrow, אב 1`) answers only the lines named                                                                                                                 | Old answer returns the whole entry                                                                                 |
| Translations pane: `text` of each version is a flat list of strings                                                                                                                     | The pane joins them; nesting was never read                                                                        |

The translations page and the random segment (added 2026-12-09). Live comparison
(`reader-next/src/lib/translations/tm-translations.tm-live.test.ts`: the 14 languages with a page, the
`RawTranslations` and the `TranslationsPageModel` built from both answers with the same catalog;
`reader-next/src/lib/text/tm-random.tm-live.test.ts`: 8 redirects of `/random/link` each way) and the backend tests
(`text_model/api/tests/text_api_test.py`: 13 languages against `/api/texts/translations`, 33 random picks checked
against `/api/texts`) pass with these differences:

| Difference                                                                                                                                                                                                                                     | Why                                                                                                                                                                                                         |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A text of the translations page has only `title`, `url` and the first number of `order`; `versionTitle`, `rtlLanguage` and the rest of `order` are absent                                                                                      | Rule 2                                                                                                                                                                                                      |
| A text's first section is the work's stored one (`work_availability_state`), as MongoDB's endpoint reads it from the version state; the old endpoint on Postgres computes it from the placements                                               | 17 ms against 1.9 s for Hebrew. Equal for every text listed in the languages compared; the two works where they differ are dictionaries, which the page does not list                                       |
| A version whose work has no first section is left out; the old endpoint fails on it (500)                                                                                                                                                      | On MongoDB the Hebrew page fails today because `Psalm 154`'s stored first section is `Psalm CLIV`, which does not parse (sefaria.org answers "he" with a 500 too); Postgres stores `Psalm 154`              |
| Random: a segment is picked among the addresses with text of the book's jagged-array nodes; the old code picks among `index.all_segment_refs()` and, when a book fails, starts again from the whole library (ignoring `categories` / `titles`) | Same rule, read from the stored addresses; the new one retries within the books asked. A random answer is compared by kind: a segment ref in normal form, with text, of a book asked, in the same path form |
| Random: `Cache-Control: no-store`, a JSON answer instead of a 302                                                                                                                                                                              | The client makes the path; rule 6 cannot hold for a random answer                                                                                                                                           |

### Links

Live comparison (`reader-next/src/lib/connections/tm-links.tm-live.test.ts`: 14 sections of every book type — dots
under 12 filters each, essays, summaries of the section / a segment / a range, lists for the top books and two
categories in both orders — 10 lists with text, and the linked panels) and the backend tests
(`text_model/api/tests/links_api_test.py`, 46 tests against `/api/links` and `/api/v3/texts`) pass with these
differences:

| Difference                                                                                                                                                                                                                                                                          | Why                                                                                                                          |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| A link between a section and another place of the same book whose ref starts with the section's ref (`Genesis 12:3` to `Genesis 1:5`, read for `Genesis 1`) is anchored at the end inside the section; the old answer anchors it at `Genesis 12:3`, where the reader never shows it | The old code picks the anchor by string prefix. The new one is the correct link; such links now appear in the dots and lists |
| No sheets among the links                                                                                                                                                                                                                                                           | Sheets did not move; see above. The local database has no library sheets, so this was not compared                           |
| Rows carry only what the reader reads (inventory 3.13); `compDate`, `heTitle`, `inline_reference`, `sourceHasEn` and `ref` of the old shape are absent, and the source's ref comes in parts (`source`)                                                                              | Rules 2 and 3                                                                                                                |
| A selection of several segments that are not adjacent is counted and listed as the range from the first to the last                                                                                                                                                                 | One request; the old code filtered rows in the browser. A contiguous selection (what the reader makes) is exact              |
| `text` of a dictionary entry source is `null`                                                                                                                                                                                                                                       | Its text is the lexicon's; the reader falls back to the text API                                                             |
| Linker spans of the linked text are read from MongoDB (`marked_up_text_chunks`), one query per page                                                                                                                                                                                 | That collection did not move                                                                                                 |

### Related resources

Live comparison (`reader-next/src/lib/connections/tm-related.tm-live.test.ts`: 18 sections of every book type — what is
filed under each segment, the Topics / Manuscripts / Torah Readings lists and the Resources counts for every segment,
a run of three and the whole section — and the web pages of 14 segments, with their order and grouping by site in
both interface languages) and the backend tests (`text_model/api/tests/related_api_test.py`, 146 tests against
`/api/related` and `/api/related/<ref>/websites`) pass with these differences:

| Difference                                                                                                                                                                                                                                | Why                                                                                                                                                                                              |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| No sheets (`SectionResources.sheets` is empty); the reader asks the old endpoint for them in a second request (`sectionSheetsQueryOptions`, joined by `withSheets` in `ConnectionsPane`)                                                  | Sheets did not move. The Sheets count arrives with the old request; topics, manuscripts and readings no longer wait for it. The local database has no sheets: compared as empty                  |
| An item names the segments it covers inside the ref asked (`segments`); the old `anchorRefExpanded` of a topic link or guide lists every segment of its anchor, wherever it lies                                                          | The reader only looks an item up under segments of the section; the adapter rebuilds `anchorRefExpanded` from the indexes                                                                        |
| A ref-topic link (or page, or manuscript) whose target has no text (kept as written at load: `Ramban on Exodus 6:2:2`) is left out; the old answer files it under a segment ref that no text has                                          | Nothing shows it. 1,203 topic links, 49 manuscript targets and 1,867 web page targets are such                                                                                                   |
| Each audio clip has the source, license and description of its own recording; the old answer gives every clip of the ref those of the last recording it read (`get_media_for_ref` reads `media` after its loop)                           | Fix. The fields are equal where a ref has one recording; where it has several (Exodus 20: 2, Leviticus 19: 4) the clips, their times and anchors are compared and the recording's fields are not |
| Topic rows carry only what the reader reads (inventory 3.14): no `class`, `descriptions` (the prompts), `is_sheet`, `linkType`, `pools`, `shouldDisplay`, `titleIsTransliteration`, and of `order` only `pr`; a data source is `{en, he}` | Rule 2                                                                                                                                                                                           |
| Topic links are ordered for the English interface (`sort_refs_by_relevance(lang="english")`); the old endpoint uses the request's interface language, though its answer is cached by URL alone                                            | Rule 6. The reader re-sorts by `pr`                                                                                                                                                              |
| Web pages of a range of segments (`Genesis 1:1-3`) are the pages of its segments; the old endpoint looks the range's own ref up among segment refs (nothing on MongoDB)                                                                   | Improvement; the reader still asks once per selected segment                                                                                                                                     |
| Web pages are paged (`offset`, `limit`, `total`); a site's name, domain and icon come once                                                                                                                                                | Rule 2. Berakhot 2a:1 has 516 pages in production                                                                                                                                                |

### Book, catalog, names

Live comparison (`reader-next/src/lib/book/tm-book.tm-live.test.ts`: 38 books of every book type — the table of
contents as `TocStructure[]` with nothing current, at the first section, and at a link in the middle of every
structure as a section and as a segment; the fields the book page, About and the index editor read; the commentary
fields; the terms) and the backend tests (`text_model/api/tests/book_api_test.py`, 100 tests against
`/api/v2/index`, `/api/v2/raw/index`, `get_topics_for_ref` and `Ref.split_spanning_ref`; `catalog_api_test.py`, 8
against `/data.js` and `/api/terms`) pass. The table of contents is equal on every book compared. Differences:

| Difference                                                                                                                                                                                                                      | Why                                                                                                                                                                                                                                                                                                                                                 |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Related topics with equal votes: the 18 kept can differ at the cut, and equal ones come in another order                                                                                                                        | The old list is cut after sorting every ref-topic link document of the book by relevance (a stable sort over the order MongoDB's index returned them). The new one orders equal votes by the number of links, then the slug. The backend test asserts the new list is a top list of the same votes, and equal as a set where no tie crosses the cut |
| An optional field the old record holds as `null` or `[]` (`heDesc`, `authors`) is absent                                                                                                                                        | Rule 2; every reader treats the three alike                                                                                                                                                                                                                                                                                                         |
| The record the features get holds only the fields read (no `schema` tree, `alts`, `titles`, `match_templates`); `schema` is `{}` (or `{lexiconName}`), kept because the features test it to know a book has a table of contents | Rule 2. `IndexDetails`, the index editor's draft and `lexiconNameOf` are equal                                                                                                                                                                                                                                                                      |
| A ref of the table of contents whose node title contains a colon is the node's real ref                                                                                                                                         | The old client replaced the first colon of the string it built with a space. No book compared has one                                                                                                                                                                                                                                               |
| `toc_zoom` on a text four or more levels deep whose first sub-section is empty: the link goes to the first place with text                                                                                                      | The old client took the first sub-section even when empty (and built a ref ending in `:`). Not met in the books compared                                                                                                                                                                                                                            |
| An address padded with 0 (a string stored where a section belongs, Decided 54) is not a section                                                                                                                                 | The old content counts cannot be computed for such a node                                                                                                                                                                                                                                                                                           |
| Terms: only the Hebrew name of a term                                                                                                                                                                                           | The English half was never read                                                                                                                                                                                                                                                                                                                     |

### Topics

Live comparison (`reader-next/src/lib/topics/tm-topics.tm-live.test.ts`: 14 topics in both interface languages —
people, an author under Authors, a parasha, a category, an ambiguous name, a Hebrew slug, the largest topics — the
`TopicPageModel` built as `readTopicPage` builds it from `/api/v2/topics`, `/api/topics-toc` and `/api/index`, against
the one built from `/api/tm/topic`; the texts delivered with the page against `/api/bulktext` of the same refs; the
next 70 texts and a translation language through `/api/tm/texts`; the popup on 16 names; the topics TOC; the A-Z list
and a pool) and the backend tests (`text_model/api/tests/topics_api_test.py`, 82 tests against `/api/v2/topics`,
`/api/bulktext`, `/api/topics-toc`, `get_all_topics` and `/api/topics/pools`) pass with these differences:

| Difference                                                                                                                                                                 | Why                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Only the related-topic groups the side column shows are served (`shouldDisplay`); the model's `links` holds those, each `shouldDisplay: true`, every link `hasOrder: true` | Rule 2. The page drops the others itself (`sideSections`); every link of a shown group is ordered on the old path too (asserted)                                                                                                                                                                                                                                                                                                                                                |
| Of sources merged because they cover overlapping places, the ref shown can differ (`abraham`: `Genesis 23:10-17` or `23:17-19`)                                            | The old code picks it by walking a set of segment-ref strings (`iterate_and_merge`), so its answer depends on the process's string hash seed (fails with `PYTHONHASHSEED=1`, passes with others). The new read walks chunk ids. Both tests accept a differing ref when the two overlap (backend) or are of one book (live), at most three per page                                                                                                                              |
| The order of the sources is chosen by `lang` in the URL, not by the `interfaceLang` cookie                                                                                 | Rule 6                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| A sized text whose first section begins with segments no version has, in a text numbered with offsets (the Zohar), does not count them                                     | The text model stores no chunk for a segment no version has; where displayed numbers are positions the empty ones are counted back from the numbers (`Mekhilta DeRabbi Shimon Ben Yochai 16:5-20:8` is exact). Not met among the refs compared                                                                                                                                                                                                                                  |
| The A-Z list's items carry `shouldDisplay: true`, `pools: ["library"]` and every title without `primary`; no `displayOrder`, `categoryDescription`                         | Only those are read (the list's filter, cards and A-Z slices). Compared in the backend test with pools given in memory (pytest's pool tables are empty), and live on the local pool tables, filled 2026-12-09 by `scripts/migrations/migrate_good_to_promote_to_topic_pools.py` (40,659 topics; library 5,472, sheets 14,940, torah_tab 700; `general_en`/`general_he` stay empty): 4,106 topics, the same in the same order. The cloud's pool (`general_en`) is compared empty |
| The landing page's cloud items are `{slug, primaryTitle}`                                                                                                                  | The cloud reads only those                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| The popup's answer has only the four fields read (and `possibilities`)                                                                                                     | Rule 2                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |

### Lexicon

Live comparison (`reader-next/src/lib/lexicon/tm-words.tm-live.test.ts`: 46 words — selected in 28 places of every
book type with dictionaries (Tanakh, Mishnah, Talmud, a commentary, Mishneh Torah, the Siddur, the Zohar, the
Haggadah), two and three words taken as one, and 18 typed into the box, a Latin form, words with no entry, 10
spellings that reach a primary form (`היום`, `שור`, `הבית`, `הא`, `טמא`, `מאי` ...) and three Ben Yehuda forms among
them — the `LexiconEntryData[]` built from `/api/words` against the one built from `/api/tm/words`, field by field and
in order, and the entries shown for the text's categories) and the backend tests
(`text_model/api/tests/lexicon_api_test.py`, 48 tests, 39 of them against `/api/words` in the same process) pass:
every entry and its order are equal. Both compare the old endpoint, which reads the forms from MongoDB, with the new
one reading WORD_FORM.

A wider sweep (script kept outside the repository, 2026-12-10): 6,120 lookups — 1,800 forms drawn at random, typed;
1,273 of them selected at one of their own stored refs and 1,273 at segment 1 of that ref's section (where the prefix
test reaches `:10`..`:19`); the 745 primary forms typed, and 732 of them at a ref of another form of the spelling; 300
Ben Yehuda forms typed — old `LexiconLookupAggregator` against `build_words`, entries and order: 6,085 equal, 35
different, every one from the first two rows below (26 at a stored ref that no longer exists, 4 at segment 1 of a daf
with such refs, 5 at a Jastrow entry whose name starts with `*`). (9 more lookups could not be compared: the old
endpoint on Postgres fails on a lookup with a Strong number.)

Differences:

| Difference                                                                                                                                                                                                                                                                                           | Why                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| An entry has only the fields the reader reads; `refs`, `quotes`, `prev_hw`, `next_hw`, `strong_number`, `GK`, `page_num`, a lexicon's `language`, `version_title` ... are absent, and a lexicon's details come once                                                                                  | Rule 2                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| A form that names its entry by Strong number too (544 lookups, `תּוּבַל קַיִן`) is answered                                                                                                                                                                                                          | The old endpoint on Postgres fails on that third key ("not supported on Postgres"); on MongoDB it answers the entry. Asserted in the backend test                                                                                                                                                                                                                                                                                                                                               |
| A `ref` the library does not know is 404                                                                                                                                                                                                                                                             | The old answer was a 200 with `error`; the reader sends only refs of the passage on screen                                                                                                                                                                                                                                                                                                                                                                                                      |
| A stored ref that names no segment with text is not "attested" anywhere: selected at segment `n` of a daf, a form whose only refs there are such stale `n0`..`n9` refs (`Tamid 28a:15` when the daf now has 14 segments) no longer narrows the lookup (4 of 1,273 lookups at segment 1 in the sweep) | Not fixed: WORD_FORM holds chunks, and these refs (25,660 distinct, 584,498 occurrences, mostly Chullin, Niddah, Bekhorot, Arakhin, Keritot, Temurah, Meilah, Tamid, whose segmentation changed after the forms were made) name none. The old answer comes from the string prefix of a ref to a segment that no longer exists, and both answers miss the form at the segment where the word now is. Reproducing it would need the stale ref strings in a new column (owner's choice; not added) |
| At a ref with a regular-expression character, the forms attested there narrow the lookup (`Jastrow, *אוֹלָד 1`: the old answer lists every form of `אולר`, the new one the Jastrow entry attested there)                                                                                             | The old lookup put the ref into the regular expression unescaped: `, *` matches spaces, so `^Jastrow, *אוֹלָד 1` never matches the stored `Jastrow, *אוֹלָד 1` and the lookup falls back to every form. 893 distinct stored refs have such a character (Jastrow entries named `*...` or `(...`, 1,347 Jastrow entries in all); 52 work titles have `(`. The new test compares chunks, which is what the old one meant                                                                           |
| A stored ref not in normal form (308, `Bereishit Rabbah 18:1`) is found from its normal form                                                                                                                                                                                                         | The old regex compared strings, so `Bereshit Rabbah 18:1` did not match it; the loader resolves it to its chunk                                                                                                                                                                                                                                                                                                                                                                                 |
| A `ref` that is a range or a whole book or node does not narrow the lookup                                                                                                                                                                                                                           | The prefix of a range string cannot be told from chunks (a stored range is held by its first chunk), and a node's title is a prefix of other titles' refs. The reader sends one segment                                                                                                                                                                                                                                                                                                         |

## Timings

Old endpoint on MongoDB, old endpoint on Postgres, new endpoint; milliseconds, warm median.

### Text

Django test client in process, Postgres backend, warm median of 15, 2026-12-07 (script kept outside the repository;
"old" is the set of requests reader-next makes today for the need). MongoDB figures are those of step 5 where the
case was measured there (single request); "-" = not measured.

| Need                                        | Old requests                            | Old on MongoDB          | Old on Postgres (SQL) | New (SQL) |
| ------------------------------------------- | --------------------------------------- | ----------------------- | --------------------- | --------- |
| Open Genesis 1                              | v3 texts + raw index                    | 18.4 (v3 alone)         | 49.1 (13)             | 10.3 (4)  |
| Open Rashi on Genesis 1                     | v3 chapter, v3 first section, raw index | 22.5 (v3 chapter alone) | 63.7 (24)             | 2.3 (5)   |
| Open Berakhot 2a                            | v3 texts + raw index                    | -                       | 17.8 (12)             | 3.3 (4)   |
| Open Zohar, Bereshit 1                      | v3 texts + raw index                    | -                       | 168.0 (52)            | 5.6 (4)   |
| Open Pesach Haggadah, Kadesh                | v3 texts + raw index                    | -                       | 15.3 (11)             | 2.3 (4)   |
| Open a node (Arukh HaShulchan, Orach Chaim) | `/api/ref`, v3 texts, raw index         | -                       | 62.0 (15)             | 4.4 (5)   |
| Empty address (Rashi on Genesis 1:3)        | v3 texts (404) + v1 texts               | -                       | 4.5 (12)              | 1.2 (4)   |
| v1 texts Genesis 1                          | `/api/texts/Genesis.1`                  | 17.4                    | 17.8 (13)             | 10.6 (4)  |
| Versions of Genesis                         | `/api/texts/versions/Genesis`           | 36.2                    | 12.4 (3)              | 4.0 (2)   |
| Versions of Genesis 1:1                     | `/api/texts/versions`                   | -                       | 2.1 (2)               | 1.5 (2)   |
| Versions of Berakhot                        | `/api/texts/versions/Berakhot`          | -                       | 7.0 (3)               | 2.5 (2)   |
| Translations of Genesis 1:1 with text       | v3 `translation\|all`                   | -                       | 11.3 (8)              | 2.5 (2)   |

The translations page and the random segment, 2026-12-09, same method (old on MongoDB measured here with the same
script; random: median and worst of 41 requests, each picking another book):

| Need                       | Old request                  | Old on MongoDB, size | Old on Postgres (SQL), size   | New (SQL), size   |
| -------------------------- | ---------------------------- | -------------------- | ----------------------------- | ----------------- |
| Translations page, English | `/api/texts/translations/en` | 89.8, 121 KB         | 101 (2), 117 KB               | 12.9 (2), 71 KB   |
| German                     | the same                     | 8.7, 70 KB           | 12.4 (2), 70 KB               | 5.7 (2), 42 KB    |
| Hebrew                     | the same                     | fails (500)          | 2094 (2), 267 KB              | 49.0 (2), 166 KB  |
| French                     | the same                     | 8.1, 42 KB           | 8.2 (2), 42 KB                | 2.9 (2), 26 KB    |
| Yiddish                    | the same                     | 3.4, 9 KB            | 2.3 (2), 8 KB                 | 1.2 (2), 5 KB     |
| Random segment             | `/api/texts/random` (302)    | 12.8, worst 289      | 15.4, worst 448 (111 for one) | 7.0, worst 10 (4) |

What the old translations read spends on Postgres is the first section of every work listed, computed from the
placements (one lateral statement over 6,225 works for Hebrew, 1.9 s); the new read takes the stored one. The old
random request builds every segment ref of the book it picked (`all_segment_refs`), so a large book costs seconds
(one request took 21.6 s through the dev server); the new one reads two rows of `text_availability_node`.

Not done in the text domain: **Compare** (`/compare`). Its reads are on Postgres but were not moved in this step. What
a new read would have to reproduce: the setup (`secRef`, `refArray`, `nextChapter`) from `/api/name`, `/api/texts`
with `firstAvailableRef=1` and `/api/shape`, which one `/api/tm/compare/<ref>` could answer from `Ref` and
`text_availability_node`; and each table's text, the v1 texts endpoint's raw strings of one version chosen by
version title and legacy language (`vhe` / `ven`, not a language family) with `pad=0` and `fallbackOnDefaultVersion=1`,
aligned by segment number. `/api/tm/passage` does not fit as it is: it names versions by language family and lists
only segments some version has. With the flag on, Compare keeps the old endpoints.

Every case is below the old endpoint on MongoDB where that was measured. Genesis 1 varied between 5.6 and 10.3 ms
between runs (the machine was shared with a reloading dev server); about 1.2 ms of each passage is the MongoDB query
for the linker spans. No index or stored table was found to be needed.

### Links

Django test client in process, Postgres backend, warm median of 15 (best in brackets), 2026-12-08, script kept
outside the repository. "Old" is what reader-next asks today for the need: for opening, the one `/api/links` request;
for a list, the `/api/v3/texts` requests of the linked sections of the first 20 links (the links themselves were
already in the browser). MongoDB figures are step 5's where the case was measured there; "-" = not measured.

| Need                                                 | Old requests                  | Old on MongoDB | Old on Postgres (SQL), size | New (SQL), size   |
| ---------------------------------------------------- | ----------------------------- | -------------- | --------------------------- | ----------------- |
| Open Genesis 1: dots and summary                     | `/api/links/Genesis.1`        | 464            | 974, best 475 (13), 5.9 MB  | 160 (8), 201 KB   |
| Open Berakhot 2a                                     | `/api/links/Berakhot.2a`      | 32             | 87, best 65 (12), 265 KB    | 17.0 (9), 33 KB   |
| Open Psalms 23                                       | `/api/links`                  | -              | 51 (13), 304 KB             | 12.6 (6), 34 KB   |
| Open Shulchan Arukh, Orach Chayim 1                  | `/api/links`                  | -              | 38 (12), 231 KB             | 16.1 (8), 15 KB   |
| Summary of a selection, Genesis 1:1-3                | none (counted in the browser) | -              | -                           | 60.9 (10), 87 KB  |
| Linked panels: Genesis 1 into Rashi                  | `/api/links/Genesis.1`        | 464            | 892, best 442 (13), 5.9 MB  | 69.1 (8), 29 KB   |
| List Genesis 1:1, Rashi, 20 with text                | 1 text request                | -              | 13 (12), 23 KB              | 26.6 (11), 14 KB  |
| List Genesis 1:1, Commentary, 20 with text           | 5 text requests               | -              | 96 (60), 208 KB             | 50.0 (16), 204 KB |
| List Genesis 1:1, Talmud, Hebrew order, 20 with text | 15 text requests              | -              | 190 (164), 490 KB           | 33.1 (17), 72 KB  |
| List Berakhot 2a:1, Commentary, 20 with text         | 6 text requests               | -              | 43 (63), 96 KB              | 15.8 (14), 53 KB  |
| List Berakhot 2a:1, Tanakh, 20 with text             | 5 text requests               | -              | 135 (63), 245 KB            | 14.4 (17), 9 KB   |

Every case is below the old endpoint on MongoDB where that was measured, and below the old requests on Postgres,
except one: a list whose 20 links lie in a single linked section of the most linked verse (Genesis 1:1, Rashi) is
26.6 ms against one 13 ms text request. It was 39.8 ms before the filter by book went into the statement (the rows
"Linked panels", "Rashi", "Talmud" and "Tanakh" above were re-measured after that change; the others are as first
measured). What is left is the statement itself, 20 ms to return 11 links: it reads the 2,743 link ends of the verse
and, for each, the other end and its chunk to learn its work, and only then can drop the links into other books. An
index cannot help as the tables are: the work of a link's other end is two joins away from the end that is found.
Storing it on the end (`link_end` with the other end's `work_id`, indexed with `chunk_id` / `anchor_id`) would make
the read follow the links kept; this was not tried (no schema change in this step). No other index or stored table was
found to be needed.

### Related resources

Django test client in process, warm median of 15, 2026-12-08, script kept outside the repository. "Old" is the request
reader-next makes today; it was run on both backends (the MongoDB column is this machine's MongoDB, same script).
Web pages are not comparable with MongoDB: Postgres holds a sample of 20,000 web pages, MongoDB all of them (the old
answers there are 0.3 to 2.9 MB), so that column is left out for them.

| Need                                        | Old request                                        | Old on MongoDB | Old on Postgres (SQL), size | New (SQL), size |
| ------------------------------------------- | -------------------------------------------------- | -------------- | --------------------------- | --------------- |
| Resources of Genesis 1                      | `/api/related/Genesis.1?with_links=0&sheets=count` | 21.7           | 58.6 (38), 129 KB           | 10.4 (8), 35 KB |
| Resources of Berakhot 2a                    | same                                               | 7.5            | 32.1 (36), 23 KB            | 5.6 (7), 10 KB  |
| Resources of Psalms 23                      | same                                               | 3.7            | 31.5 (29), 5 KB             | 4.8 (7), 2 KB   |
| Resources of Pirkei Avot 1                  | same                                               | 26.0           | 63.9 (40), 245 KB           | 12.0 (7), 70 KB |
| Resources of Shulchan Arukh, Orach Chayim 1 | same                                               | 5.4            | 35.8 (25), 23 KB            | 4.0 (5), 9 KB   |
| Resources of Zohar, Bereshit 1              | same                                               | 2.8            | 37.4 (24), 3 KB             | 4.8 (6), 1 KB   |
| Resources of Rashi on Genesis 1:1           | same                                               | 4.9            | 28.0 (30), 21 KB            | 6.4 (6), 8 KB   |
| Web pages of Genesis 1:1                    | `/api/related/Genesis.1.1/websites`                | -              | 198 (13), 82 KB             | 15.8 (5), 59 KB |
| Web pages of Leviticus 19:18                | same                                               | -              | 165 (8), 51 KB              | 6.4 (5), 35 KB  |
| Web pages of Psalms 23:1                    | same                                               | -              | 101 (8), 45 KB              | 5.3 (5), 32 KB  |
| Web pages of Berakhot 2a:1                  | same                                               | -              | 38.8 (17), 2 KB             | 3.0 (5), 2 KB   |

The sections with many resources are below the old endpoint on MongoDB (Genesis 1, Pirkei Avot 1: half). Three small
ones are not: Psalms 23, Zohar, Bereshit 1 and Rashi on Genesis 1:1 take 4.8 to 6.4 ms against 2.8 to 4.9 ms, with
almost nothing to return. That is the floor of this endpoint: 5 to 7 statements at 0.1 to 1 ms each (two of them
resolve the ref) and about 1.5 ms of Django middleware, where MongoDB answers each of the old read's lookups in a
fraction of a millisecond. All are 4 to 9 times faster than the old endpoint on Postgres. With the flag on the reader
also makes the old request for the sheets (see above), so the Sheets count itself arrives no sooner than before. No
index or stored table was found to be needed.

### Book, catalog, names

Django test client in process, warm median of 15, 2026-12-08, script kept outside the repository. "Old" is the
request reader-next makes today, measured here on both stores (step 5 measured `/api/v2/index/Genesis` without content
counts and related topics: 1.39 / 1.15).

| Need                                      | Old request                                            | Old on MongoDB | Old on Postgres (SQL), size | New (SQL), size         |
| ----------------------------------------- | ------------------------------------------------------ | -------------- | --------------------------- | ----------------------- |
| Book page / About / navigation: Genesis   | `/api/v2/index` with content counts and related topics | 291            | 515 (14), 15.6 KB           | 29.1 (3), 8.8 KB        |
| Berakhot                                  | the same                                               | 449            | 1453 (23), 17.9 KB          | 29.4 (3), 8.2 KB        |
| Rashi on Genesis                          | the same                                               | 114            | 212 (15), 19.0 KB           | 9.6 (5), 16.9 KB        |
| Rashi on Berakhot                         | the same                                               | 16.1           | 102 (24), 29.9 KB           | 13.2 (5), 36.3 KB       |
| Zohar                                     | the same                                               | 308            | 1249 (13), 1.43 MB          | 40.3 (3), 457 KB        |
| Siddur Ashkenaz                           | the same                                               | 46.1           | 192 (13), 195 KB            | 10.3 to 16.0 (3), 79 KB |
| Pesach Haggadah                           | the same                                               | 28.7           | 44.7 (13), 21.4 KB          | 3.1 (3), 7.5 KB         |
| Mishnah Berakhot                          | the same                                               | 11.1           | 26.4 (14), 3.9 KB           | 3.4 (3), 3.1 KB         |
| Jastrow                                   | the same                                               | 5.3            | 282 (15), 4.6 KB            | 19.4 (5), 3.3 KB        |
| Without related topics: Genesis           | `/api/v2/index?with_content_counts=1`                  | 3.2            | 3.9 (3)                     | 3.2 (2)                 |
| Without related topics: Rashi on Berakhot | the same                                               | 15.5           | 21.6 (14)                   | 10.4 (4)                |
| Without related topics: Zohar             | the same                                               | 24.7           | 30.4 (3)                    | 23.1 (2)                |
| Commentary fields and corpus of Genesis   | `/api/v2/raw/index/Genesis`                            | 0.5            | 0.5 (0), 8.4 KB             | 0.4 (0), 0.1 KB         |
| Terms                                     | `/data.js`                                             | 12.4, 9.4 MB   | 10 to 24, 9.4 MB            | 1.1 (0), 93 KB          |
| Library table of contents (kept)          | `/api/index`                                           | 19.3           | 19 to 21, 4.0 MB            | -                       |
| Shape (kept)                              | `/api/shape/Genesis`                                   | 0.9            | 1.0 (1)                     | -                       |
| Names (kept)                              | `/api/name/Rashi`                                      | 0.9            | 0.9 (0)                     | -                       |

What the old request spends is the related topics: it builds every ref-topic link document of the book to count
them (Genesis: 290 ms on MongoDB, 510 on Postgres), which the new endpoint counts in one statement (20 ms for Genesis,
14 for the Zohar, 25 for Berakhot). Without them the old endpoint was at parity and the gain is the resolved,
smaller answer. Every case is below the old endpoint on MongoDB except one: **Jastrow, 19.4 ms against 5.3**. A
dictionary has 33,149 chunks and almost no topic links; the statement probes `resource_target` once per chunk
(17 ms), where MongoDB answers its regex on an index at once. The cost of the count follows the number of the work's
chunks and of the resources that point at them (Genesis: 19,413 resources of every kind, of which a quarter are topic
links), because `resource_target` did not say what kind of resource a row belongs to (it does since migration `0025`,
and only the topic links are read; these timings are from before it). A stored table of the votes
per work and topic (derived, like `topic_stat`) would make the read a lookup; not created (no schema change in this
step). Two things were measured and changed on the way: joined to `chunk`, the planner read all 570,000 rows of
`resource_target` for a large work (Zohar 98 ms; 14 ms with the chunks given as an array), and
`Ref.split_spanning_ref` loads the work's state document on every call (9 calls, 17 ms, for the chapters of a
tractate; the endpoint splits with the positions it already read). No index was found to be needed.

### Topics

Django test client in process, Postgres backend, warm median of 15 (the A-Z list: of 5), 2026-12-09, script kept
outside the repository. "Old" is what reader-next asks today for the need: for opening a page, the topic request
(with the interface language's cookie) and the bulktext requests (35 refs each, as their URL length allows) of the
first 70 sources of the tab shown; the topics TOC, the A-Z list and the library TOC that reader-next's server also
read are kept by it for an hour and are not counted. SQL counts include the statements on Django's tables. MongoDB
figures are the ones given for this step (topic request alone); "-" = not measured. The A-Z list and the pool are
measured with pools given in memory (every second topic in the Library's pool; the sample fixed), as in the backend
test.

| Need                                          | Old requests                        | Old on MongoDB | Old on Postgres (SQL), size | New (SQL), size        |
| --------------------------------------------- | ----------------------------------- | -------------- | --------------------------- | ---------------------- |
| Open Moses (topic + 70 texts)                 | topic + 2 bulktext                  | -              | 966 (498), 726 KB           | 86.9 (9), 301 KB       |
| Moses, topic alone                            | `/api/v2/topics/moses`              | 207            | 198 (218), 636 KB           | 49.3 (8), 218 KB       |
| Open Shabbat                                  | topic + 2 bulktext                  | -              | 658 (399), 741 KB           | 72.7 (10), 285 KB      |
| Shabbat, topic alone                          | `/api/v2/topics/shabbat`            | 46             | 95 (120), 649 KB            | 48.0 (8), 196 KB       |
| Open Torah Portions (a category)              | topic + 2 bulktext                  | -              | 541 (373), 450 KB           | 38.8 (9), 82 KB        |
| Torah Portions, topic alone                   | `/api/v2/topics/torah-portions`     | 15.9           | 52.8 (149), 379 KB          | 15.5 (8), 16 KB        |
| Open Rashi (an author: works)                 | topic + 2 bulktext                  | -              | 2106 (504), 166 KB          | 106 (44), 108 KB       |
| Open Parashat Bereshit                        | topic + 2 bulktext                  | -              | 563 (264), 241 KB           | 30.4 (11), 83 KB       |
| Open Prayer                                   | topic + 2 bulktext                  | -              | 805 (538), 1.2 MB           | 90.6 (11), 385 KB      |
| Prayer, topic alone                           | `/api/v2/topics/prayer`             | -              | 140 (262), 1.1 MB           | 69.9 (10), 306 KB      |
| Next 70 texts (Moses / Shabbat / Prayer)      | 2 bulktext                          | -              | 724 / 563 / 663 (about 280) | 51.4 / 50.0 / 55.3 (3) |
| Popup on a name (Moses / Rav Adda, ambiguous) | `/api/v2/topics` not annotated      | -              | 1.0 (2) / 3.9 (10)          | 0.7 (1) / 2.0 (3)      |
| Topics TOC                                    | `/api/topics-toc`                   | -              | 2.2 (0), 1.84 MB            | 1.5 (0), 1.66 MB       |
| A-Z list                                      | `/api/topics?limit=0`               | 1,600 (given)  | 614 (6), 1.4 MB             | 65.3 (2), 738 KB       |
| Cloud of 50 topics                            | `/api/topics/pools/general_en?n=50` | -              | 10.6 (50), 25 KB            | 1.1 (1), 4 KB          |

The bulktext figures varied between runs on this machine (the next 70 texts of Moses: 270 ms in an earlier run, 724
here); the new ones did not (within 10%). Opening a page is 7 to 20 times faster than the old requests on Postgres,
and the topic alone is below MongoDB's for Moses and at parity for Shabbat and Torah Portions (48.0 against 46, 15.5
against 15.9). What the new topic read spends, for a large topic, is the old ordering and merging of the sources
(`sort_and_group_similar_refs`, in Python; not profiled) and the answer's size: the sources carry their
ranking numbers and curation, which the page sorts and filters by. Rashi's 44 statements are the old grouping of an
author's works (`Category` and `Term` loads), its two index scans answered from memory (they took 1.5 s). No index or
stored table was found to be needed.

### Lexicon

**With the word forms on Postgres (2026-12-10).** Django test client in process, warm median of 15, each figure the
median of three runs of the script (`lexicon_timings_wf.py`, kept outside the repository; the runs varied by up to
40% on this machine, which was under memory pressure, with 7 GB compressed and a dev server running). "Old" is the
request reader-next makes (`always_consonants=1&never_split=1`, with `lookup_ref` when selected). "New, forms from
MongoDB" is the endpoint as it was before (copies of its two modules), served through the same view in the same
process, its answer checked byte-equal to the new one's. SQL counts are Postgres statements; the old reads and "new,
forms from MongoDB" also make 1 to 4 MongoDB queries for the forms, the new read none.

| Need                                                                    | Old on MongoDB, size | Old on Postgres (SQL), size | New, forms from MongoDB (SQL) | New, Postgres only (SQL), size |
| ----------------------------------------------------------------------- | -------------------- | --------------------------- | ----------------------------- | ------------------------------ |
| `בְּרֵאשִׁ֖ית` selected in Genesis 1:1                                  | 4.74, 11 KB          | 6.61 (5), 11 KB             | 4.31 (1)                      | 5.39 (2), 10 KB                |
| `אמר` selected in Berakhot 2a:1                                         | 37.1, 30 KB          | 37.5 (12), 30 KB            | 6.49 (1)                      | 5.62 (2), 22 KB                |
| `אב` typed                                                              | 7.95, 75 KB          | 15.1 (22), 74 KB            | 6.09 (1)                      | 6.09 (1), 64 KB                |
| `היום` typed (a primary form)                                           | 10.3, 106 KB         | 16.8 (9), 106 KB            | 8.21 (1)                      | 6.99 (1), 100 KB               |
| `שור` selected in Bava Kamma 2a:1 (none attested there; a primary form) | 17.9, 114 KB         | 48.9 (58), 114 KB           | 16.1 (1)                      | 7.46 (2), 83 KB                |

Reading the forms from Postgres costs about what reading them from MongoDB did, and less where MongoDB's "attested
at the ref" query is slow (`שור`, 84 forms: 16.1 against 7.5 ms). In the statements themselves (psycopg2, warm median
of 15): the forms, entries and lexicons take 1.2 to 2.7 ms (execution 0.3 ms for `בְּרֵאשִׁ֖ית`, the rest is planning
and decoding the entries' JSON), naming the ref's node 0.35 to 0.45 ms; the rest of each request is Django. The
"attested" test reads the arrays of the forms of the spelling only (`&&` against at most a few hundred chunk ids):
1.2 ms for `אמר` in Berakhot 2a:1, 211 forms with 272,648 attested chunks, so no GIN index on
`attested_chunk_ids` was needed. Two figures moved from the run of 2026-12-09 below on the same code (`בְּרֵאשִׁ֖ית`
2.69 then, 4.31 now; `אב` 2.65, 6.09): the machine, not the code.

Sizes (after `VACUUM ANALYZE`): `word_form` 53 MB with its TOAST (the attested chunk arrays) and 27 MB of indexes
(`word_form_form` 11 MB, `word_form_consonantal_form` 7.7 MB, primary key 7.9 MB), 80 MB in all; `word_form_lookup`
27 MB and 22 MB of indexes (primary key 14 MB, `lexicon_entry_id` 7.9 MB), 49 MB. MongoDB's `word_form`: 226 MB of
documents (67 MB on disk, compressed) and 73 MB of indexes, 59 MB of them on `refs`.

**Before, with the forms on MongoDB (2026-12-09).** Django test client in process, warm median of 15, 2026-12-09, script kept outside the repository. "Old" is the request
reader-next makes (`always_consonants=1&never_split=1`, with `lookup_ref` when selected), measured here on both stores
(step 5 measured `/api/words/שלום` with no parameters: 4.84 on MongoDB, 11.3 on Postgres). SQL counts are Postgres
statements; the forms are MongoDB queries on both paths.

| Need                                                              | Old on MongoDB, size | Old on Postgres (SQL), size | New (SQL), size |
| ----------------------------------------------------------------- | -------------------- | --------------------------- | --------------- |
| `שלום`, no parameters (step 5's request; new: as the reader asks) | 4.65, 88 KB          | 5.23 (16), 88 KB            | 3.07 (1), 80 KB |
| `בְּרֵאשִׁ֖ית` selected in Genesis 1:1                            | 2.03, 11 KB          | 4.14 (5), 11 KB             | 2.69 (1), 10 KB |
| `אמר` selected in Berakhot 2a:1                                   | 32.6, 30 KB          | 37.2 (12), 30 KB            | 6.17 (1), 22 KB |
| `אבא` typed                                                       | 4.20, 76 KB          | 6.12 (11), 76 KB            | 2.60 (1), 72 KB |
| `אב` typed                                                        | 6.13, 75 KB          | 6.63 (22), 74 KB            | 2.65 (1), 64 KB |
| `מאימתי קורין` selected in Berakhot 2a:1 (no entry for the pair)  | 1.16                 | 1.91 (0)                    | 0.69 (0)        |
| `קקקקקק` typed (no entry)                                         | 0.78                 | 0.93 (0)                    | 0.65 (0)        |

Every case is below the old endpoint on Postgres, and below MongoDB's except one: a word selected in a verse with few
forms (`בְּרֵאשִׁ֖ית`, 2.69 against 2.03 ms), where the new read makes two MongoDB queries and a statement for three
entries. What the old read spends on `אמר` in Berakhot (211 forms) is its regex query per spelling and its fallback;
the new read's first version, which tested "attested at the ref" in the projection (`$regexMatch` over the 272,648
refs of those forms), took 56 ms and was replaced by a second query on the index of `refs` (0.4 ms). No Postgres index
or stored table was found to be needed.
