# Text data model: complete schema

Status: **approved** (diagram approved by the owner on 2026-11-25). The schema is implemented in `text_model/` (see [`schema-reference.md`](schema-reference.md)); the loaders are being written (step 2).

This completes the conceptual diagram in section 12 of
[Rethinking Sefaria's Text Data Model](https://github.com/YishaiGlasner/textual-systems-notes/blob/main/papers/rethinking-sefarias-text-data-model.md)
with every attribute that exists in the current MongoDB data, and decides for every collection whether it moves.

**Where the numbers come from.** All counts were measured, unless marked _inferred_, on one of two local snapshots:

- the **earlier snapshot** (November 2026), which included notes and sheets. Every count not listed below comes from it and was not re-measured;
- the **fresh dump** (loaded 2026-11-23, without sheets). The topic graph (section 6.2), calendars (section 6.3), lexicons and dictionary links in this revision were measured on it. Sheet numbers are still those of the earlier export. The current local database does have notes (114,791); note counts in this doc not otherwise marked are from the earlier export (114,792).

The production size of `user_history` (641,098,374 rows) is an estimate supplied by the owner, not a local measurement.
Supporting measurement reports are in [`reports/`](reports/).

## How to read the diagrams

| Style          | Meaning                                                                                                |
| -------------- | ------------------------------------------------------------------------------------------------------ |
| Default border | Entity from the paper, unchanged                                                                       |
| Yellow border  | Entity from the paper, with added columns. Added columns carry the comment `NEW`                       |
| Green border   | New entity, not in the paper                                                                           |
| Blue border    | New entity, migrated as a later step (after the main cutover)                                          |
| Purple border  | Table that already exists in Postgres (`django_topics`), reused. Added columns carry the comment `NEW` |
| Grey border    | Derived data the database maintains or rebuilds; never the source of truth                             |

Types are written without punctuation so that every renderer accepts them: `int_array`, `string_array` and
`bool_array` mean Postgres arrays of that type.

### Naming conventions

Column and key names follow four rules (decided; the full review is in [`reports/naming_review.md`](reports/naming_review.md)):

1. **Booleans start with `is_` or `has_`** (`is_hidden`, `is_locked`, `has_base_section_list`).
2. **Language-specific columns end in `_en` / `_he`**, and "description" is spelled out (`description_en`, `title_he`). `lang` is spelled `language`.
3. **Order words:** `position` is the order among siblings, `ordinal` is a global sort value (`PLACEMENT.ordinal`, `ANCHOR.ordinal_range`), and `priority` is used only on `EDITION_WORK`.
4. **Keys and instants:** a primary key and every foreign key to it are `<full_table_name>_id`; instants end in `_at`; abbreviations are spelled out (`dibbur_hamatchil`, `jagged_array`, `composition`, `publication`, `html_attrs`, `operation`, `consonantal_form`).

`type`, `style`, `role` and `scheme` columns keep those names; they are not renamed to `kind` (existing `kind` columns stay). Columns that exist today in the `django_topics_*` tables keep their names (`slug`, `en_title`, `he_title`, `lang`, `start_date`, the pool and seasonal-topic columns); columns this model adds to those tables follow the rules. Paper entity names stay. **API field names served to clients do not change:** the ORM and API layer map today's field names (`versionTitle`, `isPrimary`, `auto`, `heSectionNames`, `numSources` and so on) to the new columns.

One caveat on `language`: `EDITION.language` is Mongo `actualLanguage` (for example `de`), while the legacy API field `language` is the he/en bucket (equal to `direction`). The API field keeps its name and that meaning; it is computed, not read from `EDITION.language`.

**Public ids.** A table whose id is shown to clients or stored by them gets one `public_id` column (`text`, unique,
not null), drawn in its diagram. Migrated rows carry their Mongo ObjectId string; new rows get a generated value of the
same shape (a 24-hex ObjectId, generated rather than random so that it still sorts by creation time), so API output is
uniform: if a client needs an id for old rows it needs one for new rows too, and both use one scheme. Internal keys
(`external_resource_id` and so on) stay integers and are never shown. Links are the exception in the other direction: they get no
`public_id`, and the API serves the integer `link_id` as `_id` (below). Tables whose Mongo id is never exposed get no such
column, and no table keeps a Mongo id for any other reason.

| Table                              | Where the id is exposed or held today                                                                                                                                                                               |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `NOTE`                             | `_id` in the notes API and the user's notes list (`sefaria/client/wrapper.py:138`, `reader/views.py:3091`); note updates are posted by `_id` (`reader/views.py:3034`); `layers.note_ids` (Mongo); `history.note_id` |
| `GLOBAL_NOTIFICATION`              | `_id` in the updates API (`sefaria/model/notification.py:135`, `:141`); per-user `notifications.global_id` (Mongo)                                                                                                  |
| `EDITION_WORK` (one Mongo version) | `"id"` in `version_status_api` (`reader/views.py:3173`)                                                                                                                                                             |
| `REF_TOPIC_LINK`                   | `"id"` and the pagination cursor of the topic-prompts admin API (`sefaria/helper/topic_prompts_admin.py:75`, `:185`); the cursor needs ids that sort by creation, which generated ObjectIds do                      |

History rows refer to notes by these same values (`CHANGE_LOG.entity_key`), so legacy and new history agree. Links are
not in the table: the related and text APIs show a link's `_id` (`sefaria/client/wrapper.py:39`), but the only client use
is to send it back to delete the link (`static/js/TextList.jsx:204`, `/api/links/<_id>`) and nothing stores it, so the API
serves the integer `link_id` there. Legacy link history rows keep the Mongo id they were written with, as historical text.
No history row id, topic id, term id or webpage id was found in API output (code search of `reader/`, `api/`,
`sefaria/model/`, `sefaria/helper/` and `sefaria/client/`).

## 1. Overview

```mermaid
erDiagram
    CATEGORY ||--o{ CATEGORY : parent
    CATEGORY ||--o{ WORK : contains
    TERM_SCHEME ||--o{ TERM : groups
    TERM ||--o{ TITLE : has
    WORK ||--o{ TITLE : has
    NODE ||--o{ TITLE : has
    JAGGED_ARRAY_NODE ||--|{ NODE_LEVEL : "levels"
    SECTION_NAME ||--o{ NODE_LEVEL : names
    WORK ||--o{ WORK_AUTHOR : "written by"
    TOPIC ||--o{ WORK_AUTHOR : writes
    WORK ||--o{ WORK_BASE_TEXT : "depends on"
    WORK ||--o{ STRUCTURE : has
    STRUCTURE ||--o{ NODE : contains
    NODE ||--o{ NODE : parent
    NODE ||--o| SCHEMA_NODE : "is a"
    NODE ||--o| JAGGED_ARRAY_NODE : "is a"
    NODE ||--o| DERIVED_JAGGED_ARRAY_NODE : "is a"
    NODE ||--o| REFERENCE_NODE : "is a"
    NODE ||--o| DICTIONARY_NODE : "is a"
    NODE ||--o{ MATCH_TEMPLATE : "matched by"
    NODE ||--o{ REF_CONTEXT_MUTATION : has
    LINKER_TERM ||--o{ MATCH_TEMPLATE : "used in"
    LEXICON ||--o{ DICTIONARY_NODE : "served by"
    LEXICON ||--o{ LEXICON_ENTRY : has
    CHUNK ||--o| LEXICON_ENTRY : "entry content"

    WORK ||--o{ CHUNK : owns
    CHUNK ||--o{ PLACEMENT : "placed as"
    NODE ||--o{ PLACEMENT : holds
    EDITION ||--o{ EDITION_WORK : covers
    WORK ||--o{ EDITION_WORK : "has text in"
    CHUNK ||--o{ CHUNK_EDITION : has
    EDITION ||--o{ CHUNK_EDITION : provides
    STRING ||--o{ CHUNK_EDITION : "listed in"
    STRING ||--o{ STRING_STYLE : styled
    STRING ||--o{ STRING_FOOTNOTE : "has footnotes"
    STRING ||--o{ STRING_MARKER : "has anchors"
    CHUNK_EDITION ||--o{ CHUNK_EDITION_HISTORY : "changed in"

    ANCHOR }o--o| CHUNK : "start / end"
    ANCHOR }o--o| NODE : "whole node"
    ANCHOR ||--o| PASSAGE : names
    LINK_TYPE ||--o{ LINK : classifies
    LINK ||--|{ LINK_END : has
    LINK_END ||--o| LINK_END_DETAIL : "rarely has"
    LINK_END }o--o| CHUNK : "single location"
    LINK_END }o--o| ANCHOR : "range or node"

    EXTERNAL_RESOURCE ||--|{ RESOURCE_TARGET : has
    RESOURCE_TARGET }o--o| CHUNK : "single location"
    RESOURCE_TARGET }o--o| ANCHOR : "range or node"
    EXTERNAL_RESOURCE ||--o| WEBPAGE : "is a"
    EXTERNAL_RESOURCE ||--o| MANUSCRIPT_PAGE : "is a"
    EXTERNAL_RESOURCE ||--o| MEDIA : "is a"
    EXTERNAL_RESOURCE ||--o| REF_TOPIC_LINK : "is a"
    EXTERNAL_RESOURCE ||--o| NOTE : "is a"
    EXTERNAL_RESOURCE ||--o| GUIDE : "is a"
    WEBSITE ||--o{ WEBPAGE : hosts
    MANUSCRIPT ||--o{ MANUSCRIPT_PAGE : has

    TOPIC ||--o{ TOPIC_TITLE : has
    TOPIC ||--o| PERSON_TOPIC : "is a"
    TOPIC ||--o{ TOPIC_LINK : "from / to"
    TOPIC ||--o{ REF_TOPIC_LINK : "tagged on"
    TOPIC_LINK_TYPE ||--o{ TOPIC_LINK : classifies
    TOPIC_LINK_TYPE ||--o{ REF_TOPIC_LINK : classifies
    TOPIC_DATA_SOURCE ||--o{ TOPIC_LINK : "comes from"
    TOPIC_DATA_SOURCE ||--o{ REF_TOPIC_LINK : "comes from"
    TOPIC_POOL ||--o{ TOPIC_POOL_MEMBER : has
    TOPIC ||--o{ TOPIC_POOL_MEMBER : "member of"

    CALENDAR_ENTRY }o--o| CHUNK : "single location"
    CALENDAR_ENTRY }o--o| ANCHOR : "range or node"
    USER_HISTORY }o--o| CHUNK : "start / end"
    USER_LAST_PLACE }o--|| WORK : "last place in"
    USER_LAST_PLACE }o--|| CHUNK : "at"
    WORK ||--o{ GLOBAL_NOTIFICATION : announced
    EDITION ||--o{ GLOBAL_NOTIFICATION : announced
    WORD_FORM ||--o{ WORD_FORM_LOOKUP : has
    LEXICON_ENTRY ||--o{ WORD_FORM_LOOKUP : "found by"

    WORK ||--o{ ADDRESS_ALIAS : "old addresses"
    NODE ||--o{ TEXT_AVAILABILITY : summarised
    CHUNK ||--o| CHUNK_STAT : ranked
    TOPIC ||--o| TOPIC_STAT : counted

    classDef extended stroke:#b58900,stroke-width:4px
    classDef added stroke:#1a7f37,stroke-width:4px
    classDef later stroke:#1d4ed8,stroke-width:4px
    classDef existing stroke:#6d28d9,stroke-width:4px
    classDef derived stroke:#6b7280,stroke-width:4px
    class WORK,STRUCTURE,NODE,JAGGED_ARRAY_NODE,DERIVED_JAGGED_ARRAY_NODE,REFERENCE_NODE,EDITION,STRING,ANCHOR,LINK,LINK_END,EXTERNAL_RESOURCE,RESOURCE_TARGET extended
    class CATEGORY,TERM,TERM_SCHEME,SECTION_NAME,NODE_LEVEL,TITLE,WORK_AUTHOR,WORK_BASE_TEXT,DICTIONARY_NODE,MATCH_TEMPLATE,REF_CONTEXT_MUTATION,LINKER_TERM,LEXICON,LEXICON_ENTRY,EDITION_WORK,STRING_STYLE,STRING_FOOTNOTE,STRING_MARKER,CHUNK_EDITION_HISTORY,PASSAGE,LINK_TYPE,LINK_END_DETAIL,WEBPAGE,WEBSITE,MANUSCRIPT,MANUSCRIPT_PAGE,MEDIA,REF_TOPIC_LINK,NOTE,GUIDE,ADDRESS_ALIAS,TOPIC_TITLE,PERSON_TOPIC,TOPIC_LINK,TOPIC_LINK_TYPE,TOPIC_DATA_SOURCE added
    class TOPIC,TOPIC_POOL,TOPIC_POOL_MEMBER existing
    class CALENDAR_ENTRY,USER_HISTORY,USER_LAST_PLACE,GLOBAL_NOTIFICATION,WORD_FORM,WORD_FORM_LOOKUP later
    class TEXT_AVAILABILITY,CHUNK_STAT,TOPIC_STAT derived
```

`CHANGE_LOG` (section 4.3) and `TERM_TRANSLATION` (section 2) have no relationships and are not repeated here. Smaller topic tables (alt ids, external
links, descriptions, link-type scopes, topic of the day, seasonal topics) are drawn only in section 6.2.

## 2. Works, categories, terms, titles

Source: `index` (top-level fields), `category`, `term`, `term_scheme`, and the `sectionNames` of jagged-array nodes.

```mermaid
erDiagram
    CATEGORY {
        int category_id PK
        int parent_id FK "null at the root"
        int term_id FK "title comes from the term (1265 of 1266)"
        int position "order"
        bool is_primary
        string search_root "13 rows"
        text description_en
        text description_he
        text short_description_en
        text short_description_he
    }

    TERM_SCHEME {
        int term_scheme_id PK
        string name UK
    }

    TERM {
        int term_id PK
        string name UK "847 rows: shared titles and scheme members (Decided 51)"
        int term_scheme_id FK "nullable; only Parasha is read"
        int anchor_id FK "the 54 parasha terms; read by ref parsing"
    }

    SECTION_NAME {
        int section_name_id PK
        string name UK "as stored today, byte for byte (86 rows)"
        string name_he "what heSectionNames returns today, empty when none"
        bool is_in_client_terms "true for the 40 that are terms today"
    }

    TERM_TRANSLATION {
        string name PK "1933 rows, former terms with no other role; titles are TITLE rows (Decided 52)"
    }

    TITLE {
        int title_id PK
        int work_id FK "exactly one owner"
        int node_id FK "exactly one owner"
        int term_id FK "exactly one owner"
        int category_id FK "exactly one owner (1 row)"
        string linker_term_slug FK "exactly one owner"
        string term_translation_name FK "exactly one owner (Decided 51)"
        string language
        string title_text
        bool is_primary
        string display_mode "only 'both', 10 rows"
    }

    WORK {
        int work_id PK
        string title UK
        int category_id FK "NEW"
        int default_structure_id FK "NEW, default_struct"
        int collective_term_id FK "NEW, collective_title"
        string dependence "NEW: Commentary, Targum, Midrash, Guides"
        string base_text_mapping "NEW, for commentaries that stay jagged-array nodes"
        int composition_year_start "NEW"
        int composition_year_end "NEW"
        bool has_error_margin "NEW, hasErrorMargin verbatim: the date is approximate (Decided 52)"
        int publication_year_start "NEW"
        int publication_year_end "NEW"
        string era "NEW"
        string composition_place_key "NEW, place stays in Mongo"
        string publication_place_key "NEW"
        text description_en "NEW"
        text description_he "NEW"
        text short_description_en "NEW"
        text short_description_he "NEW"
        text dedication_en "NEW, 19 rows"
        text dedication_he "NEW"
        bool is_cited "NEW"
        bool is_hidden "NEW"
        numeric category_position "NEW, order[0]"
        string corpus "NEW, 188 rows"
        bool is_complete_he "NEW, vstate flag"
        bool is_complete_en "NEW, vstate flag"
        jsonb editorial_flags "NEW, 5 dashboard-only vstate flags"
        string_array empty_date_fields "NEW, compDate / pubDate stored as [] (3 works, Decided 51)"
    }

    WORK_AUTHOR {
        int work_id PK, FK
        int topic_id PK, FK "author topic, section 6.2"
        int position
    }

    WORK_BASE_TEXT {
        int work_id PK, FK
        int base_work_id PK, FK
        int position
        string written_title "NEW, the title as Mongo writes it when not the work's (9 rows, Decided 51)"
    }

    CATEGORY ||--o{ CATEGORY : parent
    CATEGORY ||--o{ WORK : contains
    TERM_SCHEME ||--o{ TERM : groups
    TERM_TRANSLATION ||--o{ TITLE : has
    TERM ||--o{ CATEGORY : titles
    TERM ||--o{ WORK : "collective title"
    TERM ||--o{ TITLE : has
    WORK ||--o{ TITLE : has
    CATEGORY ||--o{ TITLE : has
    SECTION_NAME ||--o{ NODE_LEVEL : names
    WORK ||--o{ WORK_AUTHOR : "written by"
    TOPIC ||--o{ WORK_AUTHOR : writes
    WORK ||--o{ WORK_BASE_TEXT : "depends on"

    classDef extended stroke:#b58900,stroke-width:4px
    classDef added stroke:#1a7f37,stroke-width:4px
    classDef existing stroke:#6d28d9,stroke-width:4px
    class WORK extended
    class CATEGORY,TERM,TERM_SCHEME,SECTION_NAME,TERM_TRANSLATION,NODE_LEVEL,TITLE,WORK_AUTHOR,WORK_BASE_TEXT added
    class TOPIC existing
```

Notes:

- A work's titles live once, on `WORK`. Today the title is stored three times (`title`, `schema.key`, root node primary title); they agree in all 6,613 indexes.
- A node, category, or work with a shared title points to a `TERM` and has no `TITLE` rows of its own. No node has both today.

Notes on terms (decided; measured on the fresh dump; counts by my own query):

- **Today's 2,781 terms do four different jobs**, and only one of them is a shared title. 386 terms are category titles, 196 are shared node titles (schemas and alt structures) and 403 are collective titles; together 727 distinct terms. 91 more belong to a scheme and to nothing else (toc_categories 20, Tag Category 18, search_filter_categories 15, commentary_works 14, section_names 14, Holidays 8, and 2 whose scheme is a URL). 30 more are used only as a section name. The remaining 1,933 have no structural role at all. (Counting the section names of alt-structure leaves too, as in the review count, gives 95 section names, 43 of them terms, and 90 scheme-only terms; the totals agree.)
- **`TERM` keeps only shared titles and scheme members:** 727 + 91 = 818 rows, plus (Decided 51) the 29 scheme members that are also section names (scheme `section_names` 25, `toc_categories` 4), which first lived only as `SECTION_NAME` rows and so lost their scheme and alternate titles: 847 rows. `Sheilta`, the one section-name term with no scheme, stays a `SECTION_NAME` row.
- **Section names get their own table.** `SECTION_NAME` holds each distinct `sectionNames` string of a jagged-array node: 86 in the schemas (another 9, such as `Aliyah`, `Chapters`, `Pages` and `Room`, occur only on alt-structure leaves, whose section names are not migrated, section 3). 40 of the 86 are terms today; 46 are not. Each level of a jagged-array node points at one row (`NODE_LEVEL`, section 3). `name_he` is exactly what `heSectionNames` returns today (`hebrew_term()`, `sefaria/utils/hebrew.py:687`: the term's Hebrew, else an index title's Hebrew, else empty). So it is empty for 45 of the 46 non-terms; the exception is `Hadran`, which gets `הדרן` from the index of that name.
- **Names that are both a section name and a title term** (10 in the schemas: Comment, Halakhah, Liturgy, Midrash, Mishnah, Piyyut, Prayer, Talmud, Torah, Tosefta; 12 counting alt leaves, adding Chapters and Tikkun): each is one term row today, so the section name and the title give the same Hebrew by construction. None differ.
- **Dirty section names are migrated verbatim** (each is its own `SECTION_NAME` row), so `sectionNames` and `heSectionNames` in API output stay identical. Counts are jagged-array levels in the schemas: `paragraph` 95, `comment` 58, `'Paragraph'` (with the quotes) 53, `'Comment'` 51, `siman` 19, `Pararaph` 15, `chapter` 11, `'Epistle'` 2, and 1 each of `section`, `verse`, `Segment ` and `Volume ` and `Chapter ` (trailing space), `[Chapter`, and the empty string. Cleaning them is a separate content change; mapping each to its evident name (`Paragraph`, `Comment`, `Siman`, `Chapter`, `Section`, `Verse`, `Segment`, `Volume`, `Epistle`) would change exactly those levels' `sectionNames` strings and turn their `heSectionNames` from empty into the Hebrew of the target (for example `פסקה`, `פירוש`, `סימן`, `פרק`); `Epistle` and the empty string have no Hebrew either way.
- **The 1,933 terms with no structural role are not dead; they become `TERM_TRANSLATION`,** a plain name-to-translation list. Evidence:
  - Where they came from: none has a scheme; 626 carry a topic-seeding `category` (Society 184, Philosophy 81, Tanakh 75, Religion 74, Education 25, Law 24, Authors 24, ...) and 652 `good_to_promote`. They are the old sheet-tag and topic seed vocabulary.
  - 1,664 of them equal a topic's primary English title (1,896 equal some English title of a topic), and 942 of those topics have sheets. Sheet search builds its topic filters from `topics_en` and labels them in Hebrew only through this dictionary: `Sefaria.terms[b.key].he` in `static/js/sefaria/search.js:578`. For 323 of the 1,664 the term's Hebrew differs from the topic's (or the topic has no primary Hebrew title), so the topic table cannot simply replace them.
  - The client looks up arbitrary strings through the same dictionary: `Sefaria.hebrewTerm` (`static/js/sefaria/sefaria.js:4059`) and, through `hebrewTranslation` (`:4101`), every non-keyed `Sefaria._()` string. Two of the 1,933 are UI literals passed that way (`Daf Yomi`, `Example`), and 17 equal index titles (for example `Daniel`, `Esther`, `Kuzari`), where the term answers before the index fallback.
  - None equals a current category name, and no server caller (`hebrew_term()`, `library.get_term()`, `Term().load`, `django_topics`) was found that would receive one of them from real data, apart from the generic `hebrew_term()` fallback.
  - Not checked: collection names (excluded from term lookup in sheet search) and sheet tags in the sheets themselves (sheets are not in the fresh dump).
- **The client payload does not change (decided).** Every page is served the whole term list as `Sefaria.terms` (`sefaria/system/context_processors.py:119`, `library.get_simple_term_mapping_json()` in `sefaria/model/text.py:5726`, `templates/js/data.js:9`), which the client copies into `Sefaria._translateTerms`. Python builds the same `{name: {en, he}}` mapping as the union of `TERM` primary titles, `SECTION_NAME` rows with `is_in_client_terms`, and `TERM_TRANSLATION`, cached as today; `hebrew_term()` reads the same mapping. The sets overlap only in the 10 names that are both a title term and a section name, where the values are identical; the union has exactly today's 2,781 keys (818 + 30 + 1,933) with today's values. The 46 section names that are not terms stay out of it, because adding them (mostly with empty Hebrew) would change what `hebrewTerm` returns for them.
- **Term attributes, checked in code** (`sefaria/`, `reader/`, `api/`, `django_topics/`, `static/js/`; scripts excluded):
  - `good_to_promote` (744 terms): never read on a term (only declared, `sefaria/model/schema.py:258`). Dropped.
  - `order` (89: Parasha 54, Tag Category 23, he-month 12): never read. Dropped, with the scheme position.
  - `description`: no data. Dropped.
  - `ref` (54 parasha terms): **still read.** Ref parsing resolves a parasha name to its range through it (`sefaria/model/text.py:5712-5715` builds the map, `:2584-2589` uses it), and the full title list includes these titles (`:5950`). Kept as `anchor_id`.
  - `category` (823 terms): **dropped** (decided). Its one reader, `Term().load({"category": "Torah Portions", ...})` for the Chok LeYisrael calendar item (`sefaria/utils/calendars.py:399`), is replaced by a query on `scheme = "Parasha"` in step 4; that gives the same result for every parasha name in the `parshiot` calendar (63 names, the same 9 holiday readings missing either way).
  - `scheme`: **still read**, only for the value `Parasha` (`sefaria/model/autospell.py:219`, `sefaria/helper/text.py:663`, the validation at `sefaria/model/schema.py:907-908`). It is written by `sefaria/helper/category.py:51`, `:146` (`toc_categories`) and the Workflowy import tool (`sefaria/helper/text.py:873-887`), and cascaded on rename (`sefaria/model/dependencies.py:198`).
  - `TERM_SCHEME` documents (3: Parasha, he-month, Tag Category): read only by the Workflowy tool's existence check (`sefaria/helper/text.py:874`). No calendar or parasha list reads them; the parasha lists use the scheme string on the term. Kept as a small lookup so `term_scheme_id` is a real key.
- Authors are now a real foreign key to `TOPIC`, since topics move (section 6.2).
- `hasErrorMargin` is stored (`WORK.has_error_margin`, null when Mongo has none; Decided 52). It is editorial ("the composition date is approximate", shown as "c." before the date), not derived: "the composition date is a range" disagrees with it for 20 works (18 ranges without it, 2 single dates with it), which the works loader reports (`has_error_margin_differs_from_derivation`, info).
- Not migrated: `order[1]` (never read), index-level `lexiconName` (duplicated on the dictionary node), category `path`, `lastPath`, `depth` (derived from the tree).

## 3. Structures, nodes, dictionaries

Source: `index.schema`, `index.alt_structs`, `non_unique_terms`, `lexicon`, `lexicon_entry`.

```mermaid
erDiagram
    STRUCTURE {
        int structure_id PK
        int work_id FK
        string name "null for the schema; the alt struct name otherwise"
        string kind "NEW: complete or organizational"
        bool is_canonical "NEW: the structure legacy refs address (today's schema)"
        bool is_hidden_in_nav "NEW, exclude_structs"
        int position "NEW"
    }

    NODE {
        int node_id PK
        int structure_id FK
        int parent_id FK
        int position
        string kind "schema, jagged_array, derived, reference, dictionary"
        string node_key "NEW, unique among siblings"
        bool is_default "NEW, 1159 schema + 88 alt nodes"
        int term_id FK "NEW, shared title"
        int numeric_equivalent "NEW, linker"
        string referenceability "NEW, linker: true, false or optional"
        bool is_segment_level_dibbur_hamatchil "NEW, resolve children by dibbur hamatchil"
    }

    SCHEMA_NODE {
        int node_id PK, FK
    }

    JAGGED_ARRAY_NODE {
        int node_id PK, FK
        int depth
        string_array dibbur_hamatchil_regexes "NEW, splits the dibbur hamatchil from HTML input"
        int toc_zoom "NEW, UI hint"
        jsonb index_offsets_by_depth "NEW, Mongo's offsets verbatim (Decided 37), null when none"
        int_array lengths "NEW, Mongo's lengths verbatim, checked against the text (Decided 51)"
        int ref_lookup_first_work_id FK "NEW, 37 Bavli roots: the Mishnah work whose ref pattern is tried first"
    }

    DERIVED_JAGGED_ARRAY_NODE {
        int node_id PK, FK
        int target_jagged_array_node_id FK
        int additional_depth "its added levels are NODE_LEVEL rows"
    }

    NODE_LEVEL {
        int node_id PK, FK "a jagged-array or derived node"
        int level PK "0 is the outermost"
        string address_type "Integer, Talmud, Perek..."
        int section_name_id FK
        bool is_referenceable "NEW, linker"
    }

    SECTION_NAME {
        int section_name_id PK
    }

    REFERENCE_NODE {
        int node_id PK, FK
        int target_structure_id FK "may belong to another work"
        int target_node_id FK "NEW, the node the written ref names (Decided 52)"
        int_array start_address "NEW, the written start, at its depth; null for a whole node (Decided 52)"
        int_array end_address "NEW, the written end, same length (Decided 52)"
        int start_chunk_id FK "resolved range, derived; null when it has no text"
        int end_chunk_id FK "resolved range, derived; null when it has no text"
        int address_number "NEW, explicit number among numbered siblings"
        string child_address_type "NEW, set on a parent of numbered children"
        bool has_base_section_list "NEW, list the base sections inside the range"
        string_array section_names "NEW, the leaf's sectionNames verbatim (Decided 51)"
        jsonb child_numbering "NEW, startingAddress / addresses / skipped_addresses verbatim (Decided 51)"
    }

    DICTIONARY_NODE {
        int node_id PK, FK
        int lexicon_id FK
        jsonb headword_map "NEW, Mongo headwordMap verbatim, checked (Decided 51)"
        string first_word "NEW, checked against entry order (Decided 51)"
        string last_word "NEW, checked against entry order (Decided 51)"
    }

    LEXICON {
        int lexicon_id PK
        string name UK
        int work_id FK "null for Strong's and Halachic Terminology"
        int edition_id FK "the edition entries are served under"
        jsonb metadata "language, to_language, source, attribution, text_categories..."
    }

    LEXICON_ENTRY {
        int lexicon_entry_id PK
        int first_chunk_id FK "unique; segment 1 of the entry; null for Strong's and Halachic Terminology"
        int segment_count "written by the renderer; null when there is no chunk"
        int lexicon_id FK
        string headword "as stored, homograph superscripts included"
        string ref_headword "the headword as refs use it; unique per lexicon; null when there is no chunk"
        jsonb content "senses tree and the remaining fields"
    }

    LINKER_TERM {
        string slug PK
    }

    MATCH_TEMPLATE {
        int match_template_id PK
        int node_id FK "exactly one owner"
        int category_id FK "exactly one owner (9 rows)"
        int passage_id FK "exactly one owner"
        int position
        string match_scope "alone, any, or null"
        string_array term_slugs "checked by trigger against LINKER_TERM"
    }

    REF_CONTEXT_MUTATION {
        int node_id FK
        int position
        string operation "swap or add"
        string_array input_terms
        string_array output_terms
    }

    WORK ||--o{ STRUCTURE : has
    STRUCTURE ||--o{ NODE : contains
    NODE ||--o{ NODE : parent
    NODE ||--o| SCHEMA_NODE : "is a"
    NODE ||--o| JAGGED_ARRAY_NODE : "is a"
    NODE ||--o| DERIVED_JAGGED_ARRAY_NODE : "is a"
    NODE ||--o| REFERENCE_NODE : "is a"
    NODE ||--o| DICTIONARY_NODE : "is a"
    JAGGED_ARRAY_NODE ||--o{ DERIVED_JAGGED_ARRAY_NODE : extends
    JAGGED_ARRAY_NODE ||--|{ NODE_LEVEL : "levels"
    DERIVED_JAGGED_ARRAY_NODE ||--|{ NODE_LEVEL : "added levels"
    SECTION_NAME ||--o{ NODE_LEVEL : names
    STRUCTURE ||--o{ REFERENCE_NODE : targets
    NODE ||--o{ REFERENCE_NODE : targets
    LEXICON ||--o{ DICTIONARY_NODE : "served by"
    LEXICON ||--o{ LEXICON_ENTRY : has
    CHUNK ||--o| LEXICON_ENTRY : "entry content"
    NODE ||--o{ MATCH_TEMPLATE : "matched by"
    LINKER_TERM ||--o{ MATCH_TEMPLATE : "used in"
    NODE ||--o{ REF_CONTEXT_MUTATION : has

    classDef extended stroke:#b58900,stroke-width:4px
    classDef added stroke:#1a7f37,stroke-width:4px
    class STRUCTURE,NODE,JAGGED_ARRAY_NODE,DERIVED_JAGGED_ARRAY_NODE,REFERENCE_NODE extended
    class DICTIONARY_NODE,LEXICON,LEXICON_ENTRY,LINKER_TERM,MATCH_TEMPLATE,REF_CONTEXT_MUTATION,NODE_LEVEL,SECTION_NAME added
```

New tables:

- `NODE_LEVEL`: one level of a jagged-array (or derived) node: its address type, its section name (a `SECTION_NAME` row, section 2) and whether it is referenceable. It replaces the per-depth arrays `addressTypes`, `sectionNames` and `referenceableSections`.
- `DICTIONARY_NODE`: the node of a dictionary work; its entries are chunks placed under it.
- `LEXICON`: one dictionary, with the edition its entries are served as.
- `LEXICON_ENTRY`: one entry's JSON content, headword and number of segments, keyed by the entry's first chunk when it has one.
- `LINKER_TERM`, `MATCH_TEMPLATE`, `REF_CONTEXT_MUTATION`: the linker's vocabulary and the rows that hang on nodes and reference terms (about 233,000 term uses).

Notes on alternative structures:

- **A leaf is a label plus a range.** All 30,062 alt-structure leaves are `ArrayMapNode`s. The 26,942 with depth 0 become one reference node each. The 3,120 with depth 1 or 2 become a reference node whose children are reference nodes, one per `refs` item: 29,054 children, 28,977 after dropping 77 empty-string placeholders, which keep their numbers. 34 structures are a single depth-1 leaf at the root; the root becomes that reference node.
- **Numbering.** Each numbered child stores `address_number`; its parent stores `child_address_type` (Integer, Talmud, Folio or Aliyah), and the label is computed from the two. This replaces `startingAddress` (2,695 leaves), `skipped_addresses` (21) and `addresses` (11). Today ref resolution takes the child by position and ignores those fields while the table of contents applies them (inferred from code); an explicit number removes the disagreement.
- **What the editor wrote is stored (Decided 52).** Each entry is its target node and the displayed address numbers of the written start and end, at the depth they were written: `Psalms 1-41` is `[1]`..`[41]` (whole chapters), `Genesis 1:1-6:8` is `[1, 1]`..`[6, 8]`, a whole node has no addresses (98 schema nodes, 77 jagged-array nodes). The ref text is not stored: the face formats the addresses in normal form. The chunk range (`start_chunk_id`, `end_chunk_id`) is derived: the first and last chunk with text inside the addresses (null for the 232 entries whose range has no text, problem `alt_range_without_text`), and it carries the two range rulings below. The loader checks it against the addresses (`alt_addresses_differ_from_range`, info: on the local dump 1,903 entries, all explained by those rulings).
- **Both ends are stored.** Children are mostly ordered but not always contiguous or disjoint: 5,717 adjacent pairs share a boundary segment, 126 have a gap, 17 go backwards. An explicit start and end per child keeps all of them.
- **Start-only leaves.** 61 depth-2 leaves (Likkutei Torah, Torah Ohr; 1,711 items) list only start points. Decided (49): each child ends just before the next child starts, and the last ends at the leaf's end. Since Decided 52 the child's addresses are its written segment (start = end) and only its resolved chunk range runs to the computed end, which is computed by address (from the child's address up to the next child's start address), so a child whose own segment has no text still has its range.
- **Targets.** 26 leaves (all in one structure, Notes by Rabbi Yehoshua Hartman on Ner Mitzvah) point into another work, so the target structure is stored per node. Every entry names its target node; 175 name a whole node (98 schema nodes of complex texts, 77 jagged-array nodes) and have no addresses.
- **`has_base_section_list`.** 8,037 leaves list the base text's sections inside their range. Those 147,605 sections are computed at read time, as today, not stored.
- **Moved to `NODE`:** `default`, shared title, `numeric_equivalent`, `referenceability` (the 54 leaves with `isMapReferenceable: false` become `referenceability = false`; the 34 root leaves with `referenceableSections: [false]` set it on their numbered children), `isSegmentLevelDiburHamatchil` (4,891 alt leaves and 3,032 schema nodes) and match templates (12,642 alt nodes).
- **Removed from alt leaves:** `depth` (derived: 0 without items, else the number of section names), leaf-level `addressTypes` (the items' type is `child_address_type`; the second level of a start-only leaf is the target's segment type), `isMapReferenceable`, `lengths`, `diburHamatchilRegexes`; the vestigial `addressTypes` / `startingAddress` of depth-0 leaves. **Kept verbatim (Decided 51):** `sectionNames` (`REFERENCE_NODE.section_names`) and the numbering encoding `startingAddress` / `addresses` / `skipped_addresses` (`REFERENCE_NODE.child_numbering`; the children's `address_number` holds the resulting numbers).

Notes on dictionaries (details in [`reports/lexicon_entries.md`](reports/lexicon_entries.md)):

- **Lexicons.** The fresh dump has 11 lexicons: 9 attached to an index and 2 that are not (Strong's and Halachic Terminology). The ninth attached one, Ben Yehuda Dictionary (22,248 entries), was not in the earlier snapshot, on which the report and the figures for the other 8 (99,447 entries) were measured.
- **An entry is a section; its rendered strings are its segments.** Today a dictionary ref has a trailing sub-address: `Jastrow, אב 1` is segment 1 of the entry `אב`, and `Jastrow, אב` is the whole entry. To keep old refs resolving identically, each entry is placed under its dictionary node with indices (entry position, segment number), and each segment is a `CHUNK`. In the 8 lexicons of the earlier snapshot every entry renders to one string, so it has one chunk, and every link end at an entry names segment 1 or no segment. Ben Yehuda does not: its renderer returns one segment per definition paragraph, 2,712 entries have 2 to 53 segments (29,967 segments in all), and 26,926 of the 129,151 link ends at Ben Yehuda name segment 2 or later or a range (measured on the fresh dump). `LEXICON_ENTRY.first_chunk_id` names segment 1; the other segments are found through their placements.
- **Segments are stored (decided).** The number of segments of an entry cannot be read from its JSON without running the Python renderer, yet it defines which refs exist, so it is stored: every segment of every entry is a `CHUNK` with a placement, and `LEXICON_ENTRY.segment_count` records how many there are. Both are written by the renderer, at migration and on every entry save, under the invariant _number of chunks placed under the entry = `segment_count` = `len(as_strings())`_. A save that changes the count adds or removes trailing chunks in the same transaction; removing a chunk that link ends point at follows the usual rule for deleted text.
- **Position is stored and authoritative.** Entry order is lexical in intent but cannot be computed: no headword sort reproduces the editors' order (under a codepoint sort 32,502 of 32,512 Jastrow positions differ; a vowel-stripped sort also fails), because entries are grouped by roots. The position is taken from `rid` order, which is complete and unique in all 9 attached lexicons (checked as increasing in the 8 of the earlier snapshot; not checked for Ben Yehuda). In Klein the `prev_hw`/`next_hw` chain disagrees with `rid` at 2 entries and cycles; `rid` order is used.
- **The ref is still the headword.** `ref_headword` is the headword exactly as refs use it, unique in all 9 attached lexicons, so `Jastrow, א ² 1` resolves through it to a chunk. The 14 headwords with commas and forms such as `(זִימְרָא` are kept byte for byte.
- **Homograph numbers (decided).** No ref and no slug changes for any lexicon, Jastrow included: every existing ref keeps resolving, and the slug keeps the superscript byte for byte. Stripping affects only rendered display strings. Headwords may end in a superscript homograph number. Fresh dump: Jastrow 807 (always preceded by a space, as in `א ²`), BDB 2,143, BDB Aramaic 77, Krupnik 247, Animadversions 1; no other lexicon has any. The slug keeps them, since refs carry them. Rendering handles them per lexicon, and today it is not uniform: in Python, Jastrow strips a space plus ² to ⁶ (`sefaria/model/lexicon.py:412`), BDB strips every superscript (`lexicon.py:458`), Krupnik strips ², ³ and ⁴ (`lexicon.py:691`), and Sefer HaShorashim's classes keep them. In the browser only the BDB branch strips them (`static/js/LexiconBox.jsx:241`). In the fresh dump the Python rules already remove every superscript that occurs in Jastrow, BDB and Krupnik (Krupnik has only ², ³ and ⁴), so making the stripping uniform (one shared rule: drop a trailing superscript and the space before it) changes display output in exactly two places: (1) the 1 Animadversions headword in the segment text served by the text API; (2) the 807 Jastrow headwords with a homograph number, as shown in the word-lookup popup (the default client branch on web and in the mobile app, which therefore both get the rule). That is simple, so it is done, and the parity tests list those two as expected differences. If it turns out not to be simple, the render functions reproduce today's per-lexicon behaviour instead.
- **Two render paths, both in use.** Entry text is not stored as a `STRING`; `content` is `jsonb` with per-lexicon validation (shapes differ: Kovetz uses Hebrew section headings as keys, 1,153 Krupnik entries are a bare string, BDB nests 6 levels, Ben Yehuda holds a list of HTML paragraphs).

| Path                    | Code                                                                                                                                                                                                                                                                                                                                                                                                              | Who renders                                                                                                                                                                                                                                                                                                       | Lexicons                                                                                                                                                                                                                                                                                | What the model must supply                                                                                                                                                                                                              |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Text: entry as segments | `DictionaryEntryNode.get_text()` calls `as_strings()` (`sefaria/model/schema.py:1842`). Per lexicon: base `DictionaryEntry.as_strings` (`lexicon.py:326`, used by Jastrow, Klein, Sefer HaShorashim, Animadversions), `BDBEntry` (`:526`, BDB and BDB Aramaic), `KovetzYesodotEntry` (`:549`), `BenYehudaDictionaryEntry` (`:578`), `KrupnikEntry` (`:756`); headword overrides at `:391`, `:409`, `:457`, `:709` | Server, Python; one render function per lexicon                                                                                                                                                                                                                                                                   | The 9 attached lexicons. Serves the text APIs, the reader, search indexing, word counts, and the lexicon editor's history diff (`api/lexicon_admin_views.py:35`)                                                                                                                        | The entry JSON (`content` plus headword and top-level fields such as `alt_headwords`, `morphology`, `occurrences`, `brackets`); the function returns the segment strings. Strong's and Halachic Terminology are never rendered this way |
| Word lookup: raw entry  | `dictionary_api` (`reader/views.py:3778`) calls `LexiconLookupAggregator.lexicon_lookup` (`lexicon.py:871`) and returns `LexiconEntry.contents()` (`lexicon.py:293`, called at `reader/views.py:3798`): the stored document plus `parent_lexicon_details`, the lexicon document                                                                                                                                   | Client. Web: `LexiconEntry` in `static/js/LexiconBox.jsx:220`, with a BDB branch (`renderBDBEntrySenses`, `:323`, for lexicon names matching `/^BDB.*?Dict/`: BDB and BDB Aramaic) and a default branch (`renderLexiconEntrySenses`, `:290`) for the rest. Mobile mirrors it (`Mobile/LexiconBox.js:129`, `:195`) | Lexicons reachable from `word_form`: Jastrow, Klein, BDB, BDB Aramaic, Ben Yehuda, Strong's (default branch, since its name lacks "Dict") and Halachic Terminology. Sefer HaShorashim, Animadversions, Kovetz and Krupnik have no word forms and are reached only through the text path | The entry document in today's JSON shape and the lexicon document, rebuilt from `LEXICON_ENTRY` and `LEXICON.metadata`. This is an API contract read by web and mobile, so the shape must not change                                    |

- **Strong's and Halachic Terminology (decided).** BDB Augmented Strong (8,674 entries) and Halachic Terminology (126) are attached to no index and are not refs today: they are reachable only through word lookup, never through the text API. They are lexicon entries with no chunk (`first_chunk_id` and `ref_headword` null). They also have duplicate headwords (646 in Strong's, 1 in Halachic), so word-form lookups point at `lexicon_entry_id`: 30,425 Strong's lookups match more than one entry by headword.
- Text availability and search read dictionary nodes from `LEXICON_ENTRY`, since their chunks have no `CHUNK_EDITION` rows.

Other notes:

- **Mishnah pattern first.** `JAGGED_ARRAY_NODE.ref_lookup_first_work_id` replaces Mongo `checkFirst`, a dict `{en, he}` of Mishnah titles on 37 root nodes, all Bavli tractates: the Mishnah tractate whose ref pattern is tried before the Bavli one when a ref is parsed (`sefaria/model/schema.py:1321`, `:1468`; `sefaria/model/text.py:2614-2635`). `en` and `he` always name the same work, so one foreign key to `WORK` holds it. One value does not resolve today (Taanit, section 10).
- **Jagged-array nodes with children.** 43 nodes in 6 works are both. `NODE.parent_id` may point to a node of any kind, so they migrate as they are.
- **Not migrated:** the `Sheet` index and its `SheetLibraryNode` (sheets stay in Mongo; the node stays a code-level special case); `StringNode` (no data); entry `rid`, `prev_hw`, `next_hw` (replaced by the placement). Node `lengths` and dictionary `firstWord`, `lastWord`, `headwordMap` are stored and checked against their derivation (Decided 51).

## 4. Text

### 4.1 Chunks, editions, strings

Source: `texts`.

```mermaid
erDiagram
    CHUNK {
        int chunk_id PK
        int work_id FK
    }

    PLACEMENT {
        int placement_id PK
        int chunk_id FK
        int structure_id FK
        int node_id FK
        int_array address_numbers
        bigint ordinal
    }

    EDITION {
        int edition_id PK
        string edition_key UK "NEW, the identity key: actualLanguage|versionTitle[|work=...|family=...]"
        string title "versionTitle; not unique: generic titles split into several editions"
        string language "actualLanguage"
        string language_family_name "NEW, null = derived from language; 4 not derivable"
        string title_he "NEW"
        string short_title "NEW"
        string short_title_he "NEW"
        string direction "NEW, rtl or ltr"
        string license "NEW"
        string origin_url "NEW, versionSource"
        string origin_url_he "NEW, 63 versions"
        string purchase_url "NEW"
        string purchase_image_url "NEW"
        text description "NEW"
        text description_he "NEW"
        bool is_digitized_by_sefaria "NEW"
        string dibbur_hamatchil_close "NEW, text closing the bold dibbur hamatchil; null uses the default"
        string dibbur_hamatchil_separator "NEW, text after the bold; null uses the default"
    }

    EDITION_WORK {
        int edition_id PK, FK
        int work_id PK, FK
        text public_id UK "the Mongo version id; shown by version_status_api"
        bool is_primary_edition "at least one per work"
        numeric priority "site setting"
        bool is_locked "site setting, status = locked"
        bool is_original_language "the work's language of composition, not a translation; API isSource; differs per work"
        string creation_method "8 versions"
        bool has_manual_citation_links
        string origin_url "override, null means the edition value"
        string purchase_url "override"
        string purchase_image_url "override"
        text description "override"
        text description_he "override"
        string title_he "override"
        string license "override"
        bool is_digitized_by_sefaria "override"
        string short_title "override"
        string origin_url_he "override"
        string short_title_he "override"
        string dibbur_hamatchil_close "override of the edition's pair for this work, set with the separator; null inherits"
        string dibbur_hamatchil_separator "override, set with the close; null inherits"
    }

    CHUNK_EDITION {
        int chunk_id PK, FK
        int edition_id PK, FK
        int_array string_ids
        string string_separator
    }

    STRING {
        int string_id PK
        string plain_text "NEW meaning: plain text without markup; the body when dh is set"
        text dibbur_hamatchil "NEW, dibbur hamatchil as plain text; null when not split"
        text raw_html "NEW, fallback when markup does not round-trip"
    }

    WORK ||--o{ CHUNK : owns
    CHUNK ||--o{ PLACEMENT : "placed as"
    NODE ||--o{ PLACEMENT : holds
    EDITION ||--o{ EDITION_WORK : covers
    WORK ||--o{ EDITION_WORK : "has text in"
    CHUNK ||--o{ CHUNK_EDITION : has
    EDITION ||--o{ CHUNK_EDITION : provides
    STRING ||--o{ CHUNK_EDITION : "listed in"

    classDef extended stroke:#b58900,stroke-width:4px
    classDef added stroke:#1a7f37,stroke-width:4px
    class EDITION,STRING extended
    class EDITION_WORK added
```

New table:

- `EDITION_WORK`: one row per edition per work it covers; holds the site settings and the values that may differ per work.

Notes:

- **Edition identity (decided, Decided 49).** An edition is identified by `EDITION.edition_key`, decided by the rules of [`reports/edition_identity_decisions.md`](reports/edition_identity_decisions.md) section 2, run inside the migration: 3,884 groups on the local dump under the CSV's rules, fewer with Sefaria Community Translation as one edition per language (see the load report for the count). Fields that differ per book by design (`is_primary_edition`, `priority`, `status`, `isSource` (`is_original_language`), `method`, `hasManuallyWrappedRefs`) live on `EDITION_WORK`; `isSource` differs within one edition (Mishnah Yomit: 63 true, 64 false). It is stored as `is_original_language`: true when the version is in the language the work was composed in, that is, not a translation (`sefaria/model/text.py:1406`; the default is `actualLanguage == "he"`, `text.py:1519`). 7,477 versions are true (Hebrew 7,257, English 150, German 67) and 4,295 false; the API field stays `isSource`. Every edition-level field can be overridden per book (11 override columns); the edition holds a value only when most of its books share it.
- **Primary versions.** At least one per work, not unique: 659 works have two or more. The 4 works with none are migrated as they are and reported for an editor.
- **Version order.** Today versions are sorted by priority and then by Mongo `_id`, that is by creation, and the tie-break decides the default version and the merged text. That tie-break is arbitrary and is not conserved (decided). Versions are ordered by priority, then `is_primary_edition`, then edition title, so the order is deterministic. Where two versions of one work and language tie on priority today, the default version or merged text can differ from Mongo; the parity tests list those cases as expected differences, and a real preference is expressed by setting `priority`.
- **Legacy `language` (he/en bucket)** is not stored; it equals `direction` in every version. The APIs keep accepting and returning it.
- **Expected sizes:** 3.49 million text chunks plus 99,447 dictionary-entry chunks (plus 29,967 Ben Yehuda segment chunks in the fresh dump), 5.09 million chunk-editions, at most 5.09 million segment strings (4.80 million distinct texts; strings are not merged automatically) plus about 535,000 note-body strings.
- **Not migrated:** `languageFamilyName` (derived from language), `formatAsPoetry`, `versionUrl`, `extendedNotes*` (no data), empty placeholders in `chapter` (1.1 million empty lists, 82,596 empty strings, 2,939 whitespace-only strings, 10 zeros), and the 2 orphan versions, whose indexes were deleted ([`reports/orphan_versions.md`](reports/orphan_versions.md)).

### 4.2 Inline markup and dibbur hamatchil

Source: the HTML inside `texts.chapter`, `dibur_hamatchils`. Details in
[`reports/inline_markup.md`](reports/inline_markup.md).

```mermaid
erDiagram
    STRING_STYLE {
        bigint string_style_id PK
        int string_id FK
        int char_start
        int char_end "equals char_start for line_break and image"
        int position "document order"
        int depth "nesting level"
        string style "semantic: bold, italic, direction, css_class, raw_run..."
        jsonb html_attrs "image src and alt; dir value; the verbatim class of a css_class row"
        string tag_raw "source tag when not the canonical one, e.g. strong, em, B"
        string html_attrs_raw "source attribute text when not canonical; the source run for raw_run"
        bool is_unclosed "tag never closed in the source"
    }

    STRING_FOOTNOTE {
        bigint string_footnote_id PK
        int string_id FK
        int char_start
        int position
        int depth
        string marker_label "stored as written, often not a digit"
        int body_string_id FK "the note text, a STRING of its own; null for a marker only"
        string html_attrs_raw "source attributes when not canonical, e.g. class endFootnote"
    }

    STRING_MARKER {
        bigint string_marker_id PK
        int string_id FK
        int char_start
        int char_end "equals char_start for a point"
        int position
        int depth
        string kind "commentator, page_break, citation"
        int target_chunk_id FK "citation target, at most one"
        int target_anchor_id FK "citation target, at most one"
        jsonb marker_data "commentator and order and label"
        string html_attrs_raw
    }

    STRING ||--o{ STRING_STYLE : styled
    STRING ||--o{ STRING_FOOTNOTE : "has footnotes"
    STRING ||--o| STRING_FOOTNOTE : "is body of"
    STRING ||--o{ STRING_MARKER : "has anchors"
    STRING_MARKER }o--o| CHUNK : "cites"
    STRING_MARKER }o--o| ANCHOR : "cites range"

    classDef extended stroke:#b58900,stroke-width:4px
    classDef added stroke:#1a7f37,stroke-width:4px
    class STRING extended
    class STRING_STYLE,STRING_FOOTNOTE,STRING_MARKER added
```

New tables:

- `STRING_STYLE`: a styled range of one string (the paper's `STRING_STYLE`), including line breaks and images as points, and runs whose source spelling must be kept (`raw_run`). It stores what the markup means, not the tag.
- `STRING_FOOTNOTE`: a footnote: a point in one string, its stored marker label, and its body as another `STRING`.
- `STRING_MARKER`: a point or range in one string that something hangs on: commentator markers, page breaks and inline citations. Not to be confused with `ANCHOR`, which is a range of chunks.

The dibbur hamatchil has no table of its own: it is the `dibbur_hamatchil` column of `STRING` (decided, below).

Notes:

- **Markup leaves the strings.** `STRING.plain_text` holds plain text. Every markup row has character offsets into one string's `plain_text`, plus `position` (document order) and `depth`, since equal ranges and empty spans are otherwise ambiguous. A note body is a string of its own with its own styles and anchors (47% of English note bodies contain markup; about 21,000 contain citations).
- **Sizes.** Styles: about 6.8 million rows (_inferred_ from the full census: tag occurrences minus footnotes, commentator markers and page breaks), less the bold runs that become `dibbur_hamatchil` (about 1.2 million). Of these, the attribute-carrying tail ([`reports/style_tail.md`](reports/style_tail.md), fresh dump, 5,209,829 strings) gives about 155,500 rows: about 118,900 named styles (`direction`, `poetry_indent`, `poetry_indent_double`, `it_text`, `instruction`), about 24,300 `css_class` rows and 11,673 bare spans; 218 garbage occurrences go to `raw_html`. Footnotes: 533,003 marker-and-body pairs plus 1,920 end-footnote markers. Anchors: 492,465 commentator markers, 11,133 page breaks (Vilna Pages 9,789; Venice Columns 1,042; Venice Pages 281; Venice Lines 21), and about 39,000 inline citations.
- **Styles store meaning, not tags (decided).** `style` names what the markup does; the renderer maps each style to one canonical tag or class. `strong` is stored as `bold` and `em` as `italic`; the source spelling is kept in `tag_raw` only where it differs from the canonical one, so the rebuild stays byte-identical. No span in the data carries a class and `dir` together. Counts are occurrences: the tag rows from the full census in [`reports/inline_markup.md`](reports/inline_markup.md) section 1.1; the class and `dir` rows from [`reports/style_tail.md`](reports/style_tail.md), which supersedes the earlier tail figures; _inferred_ counts are subtractions.
- **Only five classed styles get a name (decided).** `direction`, `poetry_indent`, `poetry_indent_double`, `it_text` and `instruction` are named because they are stable, widely used, and mean something a non-HTML renderer can act on (`dir` is native HTML; the poetry classes and `it-text` have CSS rules; `instruction` has no CSS rule but carries editorial meaning). Every other class is one generic style, `css_class`, with the class string kept verbatim in `html_attrs` and passed straight back by the renderer. The text sanitiser (`sefaria/constants/model.py`, used by `AbstractTextRecord.sanitize_text`) accepts any class value on `span`, `i`, `a` and `sup`, so new classes arrive without any code change; a generic row absorbs them with no schema or renderer change, and a class can later be promoted to a named style by a mapping change alone. `span class="underline"` is deliberately **not** mapped to `underline`: it has no CSS rule today, and mapping it would make 81 spans start underlining. A bare `<span>` with no attributes (11,673, in 30 versions; mostly Hebrew words inside English commentaries) is a `css_class` row with null `html_attrs`, which the renderer emits as `<span>`; this is the simplest form and rebuilds byte-identically. The 18 `<span class="">` are part of the garbage that goes to `raw_html`.

| Style                              | Canonical HTML                                                                         | Source forms                                                                                                                                                                                                                                                                                                                                                                                           | Count                                                                                                                                                                                                                               |
| ---------------------------------- | -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `bold`                             | `<b>`                                                                                  | `<b>`, `<strong>`                                                                                                                                                                                                                                                                                                                                                                                      | 4,069,952 `b` + 40,582 `strong` (about 1.2 million `b` become `dibbur_hamatchil`)                                                                                                                                                   |
| `italic`                           | `<i>`                                                                                  | `<i>` with no class or data attributes, `<em>`                                                                                                                                                                                                                                                                                                                                                         | about 901,000 _inferred_ (`i` 1,948,787 minus footnote bodies, commentator markers, page breaks and instructions) + 16,968 `em`                                                                                                     |
| `small`                            | `<small>`                                                                              | `<small>`                                                                                                                                                                                                                                                                                                                                                                                              | 906,942                                                                                                                                                                                                                             |
| `big`                              | `<big>`                                                                                | `<big>`                                                                                                                                                                                                                                                                                                                                                                                                | 131,563                                                                                                                                                                                                                             |
| `underline`                        | `<u>`                                                                                  | `<u>` only                                                                                                                                                                                                                                                                                                                                                                                             | 2,012                                                                                                                                                                                                                               |
| `superscript`                      | `<sup>`                                                                                | `<sup>` with no footnote class                                                                                                                                                                                                                                                                                                                                                                         | 8,511 _inferred_ (`sup` 545,903 minus 535,472 footnote markers and 1,920 end footnotes)                                                                                                                                             |
| `subscript`                        | `<sub>`                                                                                | `<sub>`                                                                                                                                                                                                                                                                                                                                                                                                | 395                                                                                                                                                                                                                                 |
| `line_break`                       | `<br>`                                                                                 | `<br>`, `<br/>` (49)                                                                                                                                                                                                                                                                                                                                                                                   | 565,951 rows in the full census ([`reports/markup_census.md`](reports/markup_census.md)); the 598,508 `<br>` tags include about 30,000 inside dibbur hamatchil separators, which are stored in the edition's separator, not as rows |
| `image`                            | `<img>`                                                                                | `<img src alt class>`; attributes in `html_attrs`                                                                                                                                                                                                                                                                                                                                                      | 2,704                                                                                                                                                                                                                               |
| `instruction`                      | `<i class="instruction">`                                                              | same                                                                                                                                                                                                                                                                                                                                                                                                   | 8,064                                                                                                                                                                                                                               |
| `poetry_indent`                    | `<span class="poetry indentAll">`                                                      | same                                                                                                                                                                                                                                                                                                                                                                                                   | 26,243                                                                                                                                                                                                                              |
| `poetry_indent_double`             | `<span class="poetry indentAllDouble">`                                                | same                                                                                                                                                                                                                                                                                                                                                                                                   | 3,785                                                                                                                                                                                                                               |
| `it_text`                          | `<span class="it-text">` (kept as the span class, byte-identical; semantically italic) | same                                                                                                                                                                                                                                                                                                                                                                                                   | 4,008                                                                                                                                                                                                                               |
| `direction`                        | `<span dir="rtl">` or `dir="ltr"`, value in `html_attrs`                               | `span` (and 16 `a`) with `dir`                                                                                                                                                                                                                                                                                                                                                                         | 76,828 (`rtl` 73,727, `ltr` 3,079, plus `a dir` and broken-quote forms)                                                                                                                                                             |
| `css_class`                        | the source tag with `class` from `html_attrs`, verbatim                                | every other class: `font1` 11,844; `mam-*` 6,952 (`mam-spi-samekh` 1,982, `mam-spi-pe` 1,570, `mam-kq-q` 1,054, `mam-kq-k` 1,053, `mam-kq` 1,045, `mam-kq-trivial` 130, `mam-implicit-maqaf` 109, `mam-spi-invnun` 9); `mediumGrey` 3,289; `H`, `R`, `N` 877; `grey` 762; `rtl` 252; `underline` 81; `ref-link-color-1/2/3` 36; `gemarra-regular` 12; `info-text` 12; bare `poetry` 4; and single hits | about 24,300                                                                                                                                                                                                                        |
| `css_class` with null `html_attrs` | `<span>`                                                                               | bare `<span>` with no attributes                                                                                                                                                                                                                                                                                                                                                                       | 11,673                                                                                                                                                                                                                              |
| `raw_run`                          | none: the source run is emitted from `html_attrs_raw`                                  | `&nbsp;` 22,041, `&lrm;` 21,686, `&thinsp;` 2,791, raw `&` in 848 segments, `&#x003E;` 1                                                                                                                                                                                                                                                                                                               | about 46,500 runs _inferred_                                                                                                                                                                                                        |

Garbage (218 occurrences: prose in angle brackets, misspelt footnote classes such as `footnote"`, `<span class="">`, `<span style=...>` with Hebrew quote marks, paste residue) goes to the `raw_html` fallback.
Not styles: `sup class="footnote-marker"` with `i class="footnote"` (footnotes), `sup class="endFootnote"` (footnote markers without a body), `a` with `data-ref` (citation anchors), `i data-commentator` and `i data-overlay` (anchors).

- **Entity overrides are styles (decided).** What used to be `STRING.text_overrides` (a range of the plain text whose source form is not the canonical encoding, such as `&nbsp;` or `&lrm;`) is a `STRING_STYLE` row with style `raw_run`, the range over the plain text, and the source run in `html_attrs_raw`. `STRING` no longer has a JSON column.
- **Footnote labels are stored.** A label equals the note's ordinal within its segment in only 14% of English and 7% of Hebrew notes (numbering runs across the chapter), and 26% of Hebrew labels are not digits. 2,629 bodies have no marker and 2,252 markers have no body; the missing side is null. 369 notes nested inside a note body are stored recursively.
- **End footnotes (decided).** The census counts 1,920 `sup class="endFootnote"` markers, all in the English version "Tanakh: The Holy Scriptures, published by JPS" (39 books, for example Isaiah 253 and Psalms 229), each a marker with no body. They are `STRING_FOOTNOTE` rows with a null `body_string_id` and `class="endFootnote"` in `html_attrs_raw`, so there is no `kind` column and they rebuild exactly. Section 10 suggests a content clean-up.
- **Linker data stays as it is (decided).** The linker's spans (`marked_up_text_chunks`, 3,139,438 spans) and `linker_output` are linker data only. They stay in Mongo with their current offsets, which count characters of the rendered HTML, and are not modelled. The consequence: the HTML rendered from a string must stay byte-identical to today's, or those offsets stop pointing at the right text. The round-trip measurement supports this (next point: 99.990% of sampled strings rebuild byte-identically from the columns, and `raw_html` keeps the rest exact), with one gap: it has not been tested against the sanitised API output. The 514,761 character offsets on ref-topic links do not depend on this: they are converted to plain-text offsets at migration (section 6.2). When a string is edited, its spans go stale exactly as they do today.
- **Exact rebuild.** `tag_raw`, `html_attrs_raw`, `is_unclosed` and the `raw_run` styles hold what a canonical rebuild would lose (`strong` and `em`, single-quoted attributes, uppercase tags, unclosed tags, `&nbsp;` and similar entities). Measured on a stratified sample of 427,674 non-empty strings: 99.744% rebuild byte-identical from canonical columns only, 99.990% with the extra columns, and 41 strings (0.0096%) need `raw_html`. The earlier census estimated about 1,700 strings (0.033% of 5.09 million) needing `raw_html`, plus the 218 garbage occurrences of the style tail. The built parser's full census ([`reports/markup_census.md`](reports/markup_census.md), 5,127,247 non-empty strings) gives the real figure: 1,290 `raw_html` fallbacks (0.0252%), every other string round-trips exactly. Reasons: `stray_close_tag` 478, `misnested_close_tag` 383, `unknown_tag` 107, `nonstandard_close_tag` 89, `malformed_tag` 67, `footnote_variant` 47, `unclosed_footnote` 27, `bad_attributes` 22, `footnote_label_markup` 21, `empty_class` 19, `unsupported_attribute_combination` 18, `unknown_attribute` 11, `unclosed_marker` 1; another 548 footnote bodies fall back inside otherwise structured strings. The sample rate is lower because the sample is stratified, not weighted by corpus size; plan for the census figure. Not yet tested against the sanitised API output.

**Dibbur hamatchil (decided): its own text on the `STRING` row.**

- **Storage.** `STRING.dibbur_hamatchil` holds the dibbur hamatchil as plain text with no markup, and `STRING.plain_text` holds only the body. Python renders a split string as `<b>` + `dibbur_hamatchil` + close + `</b>` + separator + the body with its markup. There is no `STRING_DH` table and no range.
- **The separator has two parts.** In the data the punctuation at the end of the dibbur hamatchil sits inside the bold (`<b>אבל.</b> `), and the text after `</b>` is usually a space. So the separator is a pair: `dibbur_hamatchil_close`, the text inside the bold after the dibbur hamatchil (for example `.`, `:`, `,`, a space, or empty), and `dibbur_hamatchil_separator`, the text after `</b>` (for example one space, `<br>`, or empty). The library default is the most common pair, `.` and one space (616,067 of 1,550,850 bold-start commentary segments, 39.7%); `EDITION.dibbur_hamatchil_close` and `EDITION.dibbur_hamatchil_separator` override it. The stored `dibbur_hamatchil` excludes the close text.
- **The fit criterion is byte-identical rebuild.** A string is split only when rendering `dibbur_hamatchil`, close, separator and body reproduces its original HTML exactly. Linker span offsets (above) depend on that. Everything else stays unsplit: `dibbur_hamatchil` is null, `plain_text` holds the whole string, and the bold opening is an ordinary `bold` style, exactly as for any other string.
- **Offsets.** For split strings the offsets of `STRING_STYLE`, `STRING_FOOTNOTE` and `STRING_MARKER` count characters of the body (`plain_text`), not of the rendered string.
- **Markup inside the dibbur hamatchil: such strings stay unsplit.** Since `dibbur_hamatchil` is plain text, a bold opening that contains any other tag, footnote or anchor cannot be split exactly. Full census: 16,615 of the 1,550,850 bold-start commentary segments (1.07%: Hebrew 7,555, English 8,795, other 265) have nested tags in the bold run. In the sample of 400 commentary versions (66,123 bold-start segments; this sample has fewer than the census rate), 140 have nested markup: 134 styles only (mostly `small`, then `i` and `u`), 6 anchors, 0 footnotes.
- **How many are split.** At most the 1,205,093 that fit their version's dominant pair (77.7%), less those of the 16,615 with nested markup that also fit: between about 1,188,000 and 1,205,093 (76.6% to 77.7%). So 345,757 to 362,372 bold-start segments (22.3% to 23.4%) stay unsplit. Also unsplit: about 32,000 segments with whitespace before the bold (Hebrew 31,959, English 137), whole-segment bold runs with no body unless the edition's separator is empty (13,703), and every string outside nodes with `is_segment_level_dibbur_hamatchil` (not counted).
- **The unbolded dash form: split, decided in principle, pending the index list.** About 239,000 segments (Hebrew 206,668, English 32,138, other 424) open with `text - ` and no bold. That count is _inferred_ from a pattern and may include ordinary prose with a dash. The owner ruled that they should be split too, conditional on reviewing the list of indexes it affects (being produced: `reports/dh_candidate_indexes.md`). Splitting them needs a per-edition setting saying the dibbur hamatchil is not bold; no column is added until the list is reviewed. Until then they are not split, and the linker keeps extracting their opening words with `dibbur_hamatchil_regexes`, as today. The same index list will also settle which strings count as dibbur hamatchil candidates at all: the nodes flagged `isSegmentLevelDiburHamatchil` hold 1,382,926 strings, 948,219 of them bold-start, of which the built parser splits 881,923 ([`reports/markup_census.md`](reports/markup_census.md)), against 1,550,850 bold-start segments in all commentaries.
- **Linker lookup and `dibbur_hamatchil_regexes`.** `dibur_hamatchils` (1,068,507 documents: the first five normalised words of each segment of the primary Hebrew version, rebuilt by regex) is not migrated. The linker reads `STRING.dibbur_hamatchil` of the primary Hebrew edition where it is set and applies the node's `dibbur_hamatchil_regexes` to the rendered string where it is not, which is what today's rebuild does for every string (a query, or an expression index if that is too slow). `dibbur_hamatchil_regexes` also split the dibbur hamatchil out of HTML posted to the editing API; the split is kept only if it passes the fit criterion, otherwise the string is stored unsplit.
- **What the data says about the separator.** In commentaries (6,875 versions, 2,582,858 non-empty segments), 1,550,850 segments open with a bold run. The usual form is a period, colon or comma inside the bold followed by a space (Hebrew: 593,262 segments end the bold with a period followed by a space), not " - " (about 12,000 Hebrew and 850 English segments). The fit, per version against that version's dominant pair, is 77.7% (Hebrew 77.2%, English 78.5%). The pair is stored per edition while the fit was measured per version (one edition in one work); an edition spanning works with different dominant pairs would fit somewhat less (not measured). Whether to normalise every separator to one library-wide form is an open decision (section 9).

### 4.3 History

Source: `history`.

```mermaid
erDiagram
    CHUNK_EDITION_HISTORY {
        bigint chunk_edition_history_id PK
        int chunk_id FK
        int edition_id FK
        int_array string_ids "null on legacy rows"
        timestamp valid_from
        timestamp valid_to "null while current"
        int user_id
        string operation "add, edit or revert; today's rev_type"
        string change_method
        text message
        text legacy_revert_patch "legacy rows only"
    }

    CHANGE_LOG {
        bigint change_log_id PK
        string entity_type "index, link, note, category, term, topic, lexicon entry..."
        string entity_key "public_id where the entity has one, else row id; title on legacy rows"
        int user_id
        timestamp changed_at
        string operation "add, edit or delete"
        string change_method
        jsonb old_values
        jsonb new_values
    }

    CHUNK_EDITION ||--o{ CHUNK_EDITION_HISTORY : "changed in"

    classDef added stroke:#1a7f37,stroke-width:4px
    class CHUNK_EDITION_HISTORY,CHANGE_LOG added
```

New tables:

- `CHUNK_EDITION_HISTORY`: each list of strings a chunk-edition has held, with when, by whom and how.
- `CHANGE_LOG`: one generic audit row per change to anything other than text.

**History design (decided).** In plain terms:

- `CHUNK_EDITION_HISTORY` keeps every earlier state of a piece of text in one edition: which strings it showed, from when until when, who changed it, and whether that was an add, edit or revert. The current text is the row whose `valid_to` is empty.
- `CHANGE_LOG` keeps one row per change to anything else (an index, link, note, category, term, topic, lexicon entry, version metadata): what changed, who, when, whether it was added, edited or deleted, and the old and new values.
- Today's history output (the activity feed, `get_activity` and `collapse_activity` in `sefaria/history.py`; per-text history, `text_history`; the contributor summary of `texts_history_api`, `reader/views.py:4020`; leaderboards) is rebuilt by reading both tables in time order and formatting each row into today's shape: the ref string from the chunk's placement, the version title and language from the edition, `rev_type` from the entity type and operation. A text diff is computed from two string lists when shown. Legacy rows keep their original fields.

Notes:

- **Strings are immutable** (the paper's third option). An edit writes a new `STRING` with its markup rows and repoints the chunk-edition; a fix that should reach every chunk-edition sharing a string is an explicit step.
- **Revert** writes a new history row with an earlier row's `string_ids` and repoints the chunk-edition. No diffs are stored (a diff is computed from two strings when shown) and there are no revision numbers.
- `revision` is a per-text counter that older history rows carry and the current revert code still reads, but that nothing writes any more (none of the 844 local text-history rows has it).
- **Legacy text history** (`add text` and `edit text` rows, keyed by ref string, version title and he/en bucket) is imported as legacy rows: chunk and edition resolved, `string_ids` null, the revert patch kept. `diff_html` is dropped. 844 rows locally; production volume unknown.
- **Everything else** (index, link, note, category, term, topic, lexicon entry, version metadata, sheet publication) goes to `CHANGE_LOG`. Legacy rows import as they are; the ref strings inside them are historical text and are not re-anchored, and renames stop rewriting them.

## 5. Links, anchors, passages

Source: `links`, `passage`, `legacy_ref_data`.

```mermaid
erDiagram
    ANCHOR {
        int anchor_id PK
        int structure_id FK
        int start_chunk_id FK "either start/end/interval or node_id"
        int end_chunk_id FK "either start/end/interval or node_id"
        int8range ordinal_range "either start/end/interval or node_id"
        int node_id FK "either start/end/interval or node_id"
        string kind "NEW: range, section, node"
    }

    PASSAGE {
        int passage_id PK
        int anchor_id FK
        string type "Sugya, Mishnah, biblical-story"
        string source_name
    }

    LINK_TYPE {
        int link_type_id PK
        string slug UK "20 values after the merges below; 27 spellings today"
    }

    LINK {
        int link_id PK
        int link_type_id FK "nullable: null is a plain citation link"
        bool is_auto_generated "NEW"
        string generated_by "NEW, key for bulk delete and rebuild"
        int found_in_edition_id FK "NEW, the edition whose text the citation was found in; today's source_text_oid; provenance, not a link end"
        numeric score "NEW"
        bool is_inline_citation "NEW"
        jsonb inline_marker "NEW"
        string display_rule "NEW, ranges across structures (paper s.11)"
    }

    LINK_END {
        int link_end_id PK "NEW"
        int link_id FK
        int position "NEW, 0 or 1, keeps today's order"
        string role "nullable; no source data"
        int chunk_id FK "exactly one of chunk_id / anchor_id"
        int anchor_id FK "exactly one of chunk_id / anchor_id"
    }

    LINK_END_DETAIL {
        int link_end_id PK, FK
        int edition_id FK
        int start_offset
        int end_offset
        string offset_unit "char or word"
        string edition_selector "essay links: ALL, NONE, or a title"
        string display_text_en
        string display_text_he
    }

    ADDRESS_ALIAS {
        int work_id FK
        string old_address
        string new_address
    }

    ANCHOR }o--o| CHUNK : "start / end"
    ANCHOR }o--o| NODE : "whole node"
    ANCHOR ||--o| PASSAGE : names
    LINK_TYPE ||--o{ LINK : classifies
    LINK ||--|{ LINK_END : has
    LINK_END ||--o| LINK_END_DETAIL : "rarely has"
    LINK_END }o--o| CHUNK : "single location"
    LINK_END }o--o| ANCHOR : "range or node"
    WORK ||--o{ ADDRESS_ALIAS : "old addresses"

    classDef extended stroke:#b58900,stroke-width:4px
    classDef added stroke:#1a7f37,stroke-width:4px
    class ANCHOR,LINK,LINK_END extended
    class PASSAGE,LINK_TYPE,LINK_END_DETAIL,ADDRESS_ALIAS added
```

Notes:

- **Dictionary ends are chunk ends.** The 508,922 link ends (5%) at a dictionary entry in the earlier snapshot point at the entry's chunk. The fresh dump adds 129,151 ends at Ben Yehuda entries, of which 26,926 name segment 2 or later or a range (section 3).
- **Link ids (decided).** The link `_id` appears in API output (for example `/api/texts/...?commentary=1`), but the only client use is to send it back to delete the link (`static/js/TextList.jsx:204`, `/api/links/<_id>`), and nothing stores it. So `LINK` has no `public_id`: the API serves the integer `link_id` as `_id`, and the parity tests ignore `_id` on links.
- **Link types (decided).** Today's 27 spellings of `type` become 20 values plus null, by these merges only. A merged-away spelling is mapped to the kept value on save as well, so the add-connection box (which posts `ein mishpat`, `static/js/ConnectionsPanel.jsx:1911`) and import scripts keep working. API output changes for the merged rows; the parity tests list that as expected. Counts are on the fresh dump (5,192,857 links).

| Today (count)                                                                     | After migration                                                                                                                                                                          |
| --------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `""` (2,172,023), `none` (1,928)                                                  | null: a plain citation link                                                                                                                                                              |
| `ein mishpat / ner mitsvah` (118,802), `ein mishpat` (21,554)                     | `ein mishpat / ner mitsvah`                                                                                                                                                              |
| `quotation` (28,338), `quotation_auto` (11,557), `quotation_auto_tanakh` (12,596) | `quotation` (the `is_auto_generated` column already says whether it was generated)                                                                                                       |
| `related` (18,184), `related passage` (16,347)                                    | `related`                                                                                                                                                                                |
| `super_commentary` (15,382), `super commentary` (9,504)                           | `super_commentary`                                                                                                                                                                       |
| all other values                                                                  | unchanged: commentary 2,273,122; reference 381,175; mesorat hashas 46,072; targum 34,728; sifrei mitzvot 14,071; midrash 9,182; essay 3,466; mishnah in talmud 2,390; and the ones below |

Not yet decided, so left as they are for now: `dibur_hamatchil` (1,651) and seven small values (`allusion` 751, `liturgy` 13, `ellucidation` 12, `parshanut` 5, `explication` 2, `summary` 1, `law` 1).

- **Where a citation was found.** `found_in_edition_id` records the edition whose text a citation was found in (today's `source_text_oid`). `add_links_from_text` (`sefaria/helper/link.py:393`) uses it so that editing one version rebuilds only the links found in that version. It is provenance, not a link end, so `LINK` keeps no separate work column.
- **Commentary links.** About 833,000 links are generated from base-text mappings. Commentaries whose addresses line up with their base text become derived nodes in the cutover and their generated links are removed; the rest stay jagged-array nodes with their links.
- **`role` has no source data.** Mongo sorts the two refs alphabetically on save, so ends carry no direction. `position` preserves today's order so API output stays identical; `role` stays null until someone assigns it.
- **Uniqueness.** Today a unique index on the sorted ref pair prevents duplicates. Here a unique key over the link's two ordered targets does the same; the "precise link" rule (reject a link when a more specific one exists) stays in application code.
- **Sizes:** 5.07 million links, 10.14 million link ends, about 30,000 end-detail rows. About 14% of links have at least one end that needs an anchor.
- **Not migrated:** `expandedRefs0/1` and `availableLangs` (replaced by chunk ids and intervals, or computed), `is_first_comment*` (66 legacy rows), `highlightedWords` (no data), passage `ref_list` (derived from the anchor), and the **link** field `anchorText` (decided; notes keep their own `anchorText` as `NOTE.highlighted_text`): the model calls it "largely deprecated" (`sefaria/model/link.py:37`), the reader API does not send it (`sefaria/client/wrapper.py:50`, commented out), and it is non-empty on only 469 links (the field exists on 1,002,667, almost all empty strings).

## 6. External resources and topics

### 6.1 External resources

Source: `webpages`, `webpages_long_urls`, `websites`, `manuscripts`, `manuscript_pages`, `media`, `topic_links` (class `refTopic`), `notes`, `guide`.

```mermaid
erDiagram
    EXTERNAL_RESOURCE {
        int external_resource_id PK
        string kind "NEW: webpage, manuscript_page, media, ref_topic_link, note, guide"
    }

    RESOURCE_TARGET {
        int resource_target_id PK "NEW"
        int external_resource_id FK
        string resource_kind "NEW, copy of EXTERNAL_RESOURCE.kind, for the indexes"
        int position "NEW"
        int chunk_id FK "exactly one of chunk, anchor, sheet or unresolved_ref"
        int anchor_id FK "exactly one of chunk, anchor, sheet or unresolved_ref"
        int sheet_id "NEW, Sheet N and Sheet N:M targets"
        int sheet_node_number "NEW, with sheet_id; null for a whole sheet"
        string unresolved_ref "NEW, unparseable ref kept as written"
        int edition_id FK "NEW, when the target is edition-specific"
        int start_offset "NEW, topic mentions: offset into STRING.plain_text"
        int end_offset "NEW, offset into STRING.plain_text; API converts back to HTML offsets"
        string matched_text "NEW"
        numeric start_seconds "NEW, media: fractional seconds into the audio file; API start_time; strings in Mongo, cast at migration"
        numeric end_seconds "NEW, media: fractional seconds; API end_time; cast at migration"
        string role "NEW, e.g. cited commentary in a guide"
    }

    WEBSITE {
        int website_id PK
        string name
        string_array domains
        bool is_allowlisted
        bool is_linker_installed
        jsonb policy "bad_urls, normalization_rules, branding, selectors"
        timestamp updated_at "Mongo lastUpdated"
    }

    WEBPAGE {
        int external_resource_id PK, FK
        int website_id FK
        text url UK
        string title
        text description
        timestamp updated_at
        int linker_hits
        string_array authors
        string type "article or null"
        jsonb article_source
    }

    MANUSCRIPT {
        int manuscript_id PK
        string slug UK
        string title
        string title_he
        string source_name
        text description
        text description_he
        string license
    }

    MANUSCRIPT_PAGE {
        int external_resource_id PK, FK
        int manuscript_id FK
        string page_key "unique with manuscript_id"
        string image_url
        string thumbnail_url
    }

    MEDIA {
        int external_resource_id PK, FK
        string media_url
        string media_type "free-text genre, only Torah Reading today; not sent to clients"
        string source_name "API source"
        string source_name_he "API source_he"
        string source_site_url "API source_site"
        string license
        text description
        text description_he
    }

    NOTE {
        int external_resource_id PK, FK
        text public_id UK "served as _id"
        int owner_user_id
        bool is_public
        string type
        string title
        text body
        text highlighted_text "nullable; Mongo anchorText, the quoted fragment the note is attached to; API anchorText"
    }

    GUIDE {
        int external_resource_id PK, FK
        jsonb questions
    }

    EXTERNAL_RESOURCE ||--|{ RESOURCE_TARGET : has
    RESOURCE_TARGET }o--o| CHUNK : "single location"
    RESOURCE_TARGET }o--o| ANCHOR : "range or node"
    EXTERNAL_RESOURCE ||--o| WEBPAGE : "is a"
    EXTERNAL_RESOURCE ||--o| MANUSCRIPT_PAGE : "is a"
    EXTERNAL_RESOURCE ||--o| MEDIA : "is a"
    EXTERNAL_RESOURCE ||--o| REF_TOPIC_LINK : "is a"
    EXTERNAL_RESOURCE ||--o| NOTE : "is a"
    EXTERNAL_RESOURCE ||--o| GUIDE : "is a"
    WEBSITE ||--o{ WEBPAGE : hosts
    MANUSCRIPT ||--o{ MANUSCRIPT_PAGE : has

    classDef extended stroke:#b58900,stroke-width:4px
    classDef added stroke:#1a7f37,stroke-width:4px
    class EXTERNAL_RESOURCE,RESOURCE_TARGET extended
    class WEBSITE,WEBPAGE,MANUSCRIPT,MANUSCRIPT_PAGE,MEDIA,REF_TOPIC_LINK,NOTE,GUIDE added
```

New tables: one subtype table per resource kind (`WEBPAGE`, `MANUSCRIPT_PAGE`, `MEDIA`, `REF_TOPIC_LINK`, `NOTE`, `GUIDE`), plus `WEBSITE` and `MANUSCRIPT`, which group webpages and manuscript pages. `REF_TOPIC_LINK` is drawn with its attributes in section 6.2.

Notes:

- The paper's `url` and `description` move to the subtype tables, following the same base-table pattern as `NODE`: one `EXTERNAL_RESOURCE` row per resource so `RESOURCE_TARGET` has a real foreign key, and one subtype table per kind.
- **Sizes:** 1.48 million webpages with about 22.8 million target rows (extrapolated from a sample), 788,111 ref-topic links (fresh dump; section 6.2), 114,792 notes (earlier export, re-exported from production; 114,791 in the current local database), 16,149 manuscript pages, 378 media files with 5,846 targets, 106 guides. Media start and end times are fractional seconds into the audio file, stored as strings in Mongo (`"0"`, `"15.723624"`); all 5,846 per-ref values cast to numbers without error, and the API keeps the keys `start_time`/`end_time` (`sefaria/model/media.py:44-45`); `MEDIA.media_type` is a free-text genre (only "Torah Reading" today; an older importer wrote "audio") that clients never receive.
- **Targets that are not library text (decided).** A target of the form `Sheet N` or `Sheet N:M` gets `sheet_id` and `sheet_node_number` and no chunk or anchor; sheets themselves stay in Mongo. This covers 1,467 notes (`Sheet N:M`, earlier export) and 102,397 ref-topic links (`Sheet N`, never a node, fresh dump).
- **Unparseable refs (decided for notes).** About 90 distinct note refs do not parse, and 6 notes have a boolean `ref` (earlier export); they keep the original string in `unresolved_ref`, with no target, and are reported. Proposed: the same rule for the 72 ref-topic links (21 distinct refs) that do not parse (section 10).
- **Highlighted text.** `NOTE.highlighted_text` is Mongo `notes.anchorText`, the quoted fragment the note is attached to (optional, `sefaria/model/note.py:32`). The current local database has it on 5,163 of 114,791 notes, non-empty on 395. The private notes API serves it as `anchorText` (`sefaria/client/wrapper.py:141`); only the legacy s1 editor (`static/js/s1/editor.js`) uses it.
- **Note ids.** Notes carry `public_id`: the notes API returns it and takes it on update, and `layers.note_ids` (legacy, 0 rows locally) and note history refer to it.
- **Not migrated:** `expandedRefs` / `expanded_refs` on every resource (derived), webpage `whitelisted` (derived from the site), `webpages_long_urls` as a collection (it exists only because of Mongo's index key limit; its rows merge into `WEBPAGE`).

### 6.2 Topics

Source: `topics`, `topic_links` (both classes), `topic_link_types`, `topic_data_sources`, and the existing Postgres tables of
`django_topics`. Code: `sefaria/model/topic.py` (`Topic` :199, `PersonTopic` :753, `AuthorTopic` :836, `TopicLinkHelper`
:1027, `IntraTopicLink` :1060, `RefTopicLink` :1180, `TopicLinkType` :1343, `TopicDataSource` :1383) and
`django_topics/models/`. All counts in this section are from the fresh dump. The topic graph moves in the main migration,
with the ref-topic links: once those move, keeping the rest of the graph in Mongo would mean writing one logical change
to two stores.

```mermaid
erDiagram
    TOPIC {
        int topic_id PK "NEW, replaces slug as the key"
        string slug UK "40659 rows; text, so over-long slugs load"
        string subclass "NEW: null, person (1772) or author (530)"
        text description_en "NEW, 2518"
        text description_he "NEW, 2517"
        text category_description_en "NEW, 17; one-line blurb on the topic category card"
        text category_description_he "NEW, 17"
        bool is_description_published "NEW, 2050"
        bool is_top_level "NEW, 229; Mongo isTopLevelDisplay"
        numeric display_position "NEW, 785"
        bool is_displayed "NEW, 170, all false"
        bool is_ambiguous "NEW, 114"
        bool is_promotable "NEW, 700"
        string data_source_slug "NEW, 1319, all sefaria; API dataSource"
        string parasha_name "NEW, 71, name in the parshiot calendar"
        int parasha_anchor_id FK "NEW, 71, replaces ref en, he and url"
        string portal_slug "NEW, 2, portals stay in Mongo"
        string image_url "NEW, 745"
        string image_caption_en "NEW, 745"
        string image_caption_he "NEW, 745"
        string secondary_image_url "NEW, 190"
        jsonb extra_properties "NEW: source, dedup_needed, bonayich, properties of non-person topics"
        jsonb external_links "NEW: wiki, Jewish Encyclopedia and NLI links, {kind: {url, data_source_slug}}"
    }

    TOPIC_TITLE {
        int topic_title_id PK
        int topic_id FK
        string language "en 41172, he 19275"
        string title_text
        bool is_primary
        bool is_transliteration "1122"
        string disambiguation "1153"
        bool is_from_term "79"
    }

    TOPIC_ALT_ID {
        int topic_id PK, FK
        string scheme PK "_temp_id, _old_slug, old-person-key, wikidata, rav_rabi, bfo, _temp_toc_id"
        string value "rav_rabi is a bool today"
    }

    PERSON_TOPIC {
        int topic_id PK, FK "person and author topics"
        int birth_year "429"
        int death_year "424"
        bool birth_year_is_approx "328"
        bool death_year_is_approx "327"
        string birth_place_key "378, place stays in Mongo"
        string death_place_key "337"
        string era "513"
        string generation "262"
        string sex "498"
        text bio_en "433"
        text bio_he "308"
        jsonb property_sources "data source of each property"
    }

    TOPIC_LINK_TYPE {
        int topic_link_type_id PK
        string slug UK "37 rows"
        string inverse_slug UK
        string display_name_en
        string display_name_he
        string inverse_display_name_en
        string inverse_display_name_he
        string plural_display_name_en "14"
        string plural_display_name_he
        string inverse_plural_display_name_en "12"
        string inverse_plural_display_name_he
        bool is_displayed
        bool is_inverse_displayed
        bool is_group_related "15"
        bool is_inverse_group_related "13"
        text dev_description "0 rows, allowed by code"
        jsonb alt_ids "bfo, 3 rows, both directions"
        jsonb scope "topics allowed at each end: {from: [slug], to: [slug]} (validFrom, validTo)"
    }

    TOPIC_DATA_SOURCE {
        int topic_data_source_id PK
        string slug UK "11 rows"
        string display_name_en
        string display_name_he
        string url "0 rows, allowed by code"
        text description "0 rows, allowed by code"
    }

    TOPIC_LINK {
        int topic_link_id PK "31572 rows"
        int from_topic_id FK
        int to_topic_id FK
        int topic_link_type_id FK
        int topic_data_source_id FK
        string generated_by "17727"
        bool is_judgement_call "0 rows, allowed by code"
        jsonb ranking_scores "derived: tfidf, fromTfidf, toTfidf, linksInCommon"
    }

    REF_TOPIC_LINK {
        int external_resource_id PK, FK "788111 rows, target in RESOURCE_TARGET"
        text public_id UK "shown by the topic-prompts admin API"
        int topic_id FK "toTopic"
        int topic_link_type_id FK "mention 494514, about 292686, popular-writing-of 911"
        int topic_data_source_id FK
        string generated_by "117726"
        bool is_judgement_call "27"
        int unambiguous_topic_id FK "45219"
        int curated_rank_en "15782"
        int curated_rank_he "2178"
        numeric editorial_position "907"
        numeric user_votes "19432; 6029 are averages such as 3.5"
        int original_start_char "NEW, Mongo charLevelData.startChar, kept only when not converted"
        int original_end_char "NEW, Mongo charLevelData.endChar, kept only when not converted"
        jsonb ranking_scores "derived: tfidf, pr, comp_date, order_id; sheet links: views, relevance..."
    }

    REF_TOPIC_LINK_DESCRIPTION {
        int external_resource_id PK, FK
        string language PK "en 15654, he 1580"
        string title
        text learning_prompt "API prompt"
        string ai_draft_title "API ai_title"
        text ai_draft_learning_prompt "API ai_prompt"
        text ai_draft_context "API ai_context"
        bool is_published "en only"
        string review_state "en only: reviewed, edited, not reviewed"
    }

    TOPIC_POOL {
        int pool_id PK
        string name UK "library, sheets, torah_tab, general_en, general_he"
    }

    TOPIC_POOL_MEMBER {
        int topic_id PK, FK
        int pool_id PK, FK
    }

    TOPIC_OF_THE_DAY {
        int id PK
        int topic_id FK
        date start_date
        string lang "en or he"
    }

    SEASONAL_TOPIC {
        int id PK
        int topic_id FK
        int secondary_topic_id FK "nullable"
        date start_date
        date display_start_date_israel
        date display_end_date_israel
        date display_start_date_diaspora
        date display_end_date_diaspora
        string display_date_prefix
        string display_date_suffix
        string lang "en or he"
    }

    TOPIC_STAT {
        int topic_id PK, FK
        int num_text_links "links to library text; API numSources"
        int num_sheet_links "links to sheets; API numSourceSheets"
    }

    TOPIC ||--o{ TOPIC_TITLE : has
    TOPIC ||--o{ TOPIC_ALT_ID : "also known as"
    TOPIC ||--o| PERSON_TOPIC : "is a"
    TOPIC }o--o| ANCHOR : "parasha range"
    TOPIC ||--o{ TOPIC_LINK : "from"
    TOPIC ||--o{ TOPIC_LINK : "to"
    TOPIC_LINK_TYPE ||--o{ TOPIC_LINK : classifies
    TOPIC_DATA_SOURCE ||--o{ TOPIC_LINK : "comes from"
    TOPIC ||--o{ REF_TOPIC_LINK : "tagged on"
    TOPIC ||--o{ REF_TOPIC_LINK : "unambiguous to"
    TOPIC_LINK_TYPE ||--o{ REF_TOPIC_LINK : classifies
    TOPIC_DATA_SOURCE ||--o{ REF_TOPIC_LINK : "comes from"
    REF_TOPIC_LINK ||--o{ REF_TOPIC_LINK_DESCRIPTION : "described by"
    EXTERNAL_RESOURCE ||--o| REF_TOPIC_LINK : "is a"
    EXTERNAL_RESOURCE ||--|{ RESOURCE_TARGET : has
    TOPIC_POOL ||--o{ TOPIC_POOL_MEMBER : has
    TOPIC ||--o{ TOPIC_POOL_MEMBER : "member of"
    TOPIC ||--o{ TOPIC_OF_THE_DAY : featured
    TOPIC ||--o{ SEASONAL_TOPIC : "in season"
    TOPIC ||--o| TOPIC_STAT : counted

    classDef extended stroke:#b58900,stroke-width:4px
    classDef added stroke:#1a7f37,stroke-width:4px
    classDef existing stroke:#6d28d9,stroke-width:4px
    classDef derived stroke:#6b7280,stroke-width:4px
    class EXTERNAL_RESOURCE,RESOURCE_TARGET,ANCHOR extended
    class TOPIC_TITLE,TOPIC_ALT_ID,PERSON_TOPIC,TOPIC_LINK_TYPE,TOPIC_DATA_SOURCE,TOPIC_LINK,REF_TOPIC_LINK,REF_TOPIC_LINK_DESCRIPTION added
    class TOPIC,TOPIC_POOL,TOPIC_POOL_MEMBER,TOPIC_OF_THE_DAY,SEASONAL_TOPIC existing
    class TOPIC_STAT derived
```

New tables:

- `TOPIC_TITLE`: one title of a topic, with its transliteration and disambiguation flags (60,447 rows). Kept apart from `TITLE`, whose rows feed ref resolution.
- `TOPIC_ALT_ID`: an identifier of the topic in another scheme (8,694 rows over 7,032 topics); `old-person-key` is looked up by `PersonTopic.get_person_by_key`, and `_old_slug` records renames (2,158).
- `PERSON_TOPIC`: the typed person properties of person and author topics (2,302). An author topic stores nothing more: it is a person topic with a `displays-under` link to `authors`, and its works come from `WORK_AUTHOR`.
- `TOPIC.external_links` (jsonb): Wikipedia, Jewish Encyclopedia and NLI links (2,953 entries), which also appear on topics that are not people (was the table `TOPIC_EXTERNAL_LINK`; owner ruling, Decided 49).
- `TOPIC_LINK`: a link between two topics (31,572 rows). `TOPIC_LINK_TYPE` (37) and `TOPIC_DATA_SOURCE` (11) classify both kinds of topic link; `TOPIC_LINK_TYPE.scope` (jsonb) holds the topics a link type is valid from and to (was the table `TOPIC_LINK_TYPE_SCOPE`).
- `REF_TOPIC_LINK`: a topic tagged on text or on a sheet. It is an external-resource subtype, so its target is a `RESOURCE_TARGET` row: a chunk for one segment, an anchor for a range (a range pointer, not a ref string), or `sheet_id` for a sheet. Character-level data (`charLevelData`: version title, language, offsets, text; 514,761 links) goes to the target's `edition_id`, `start_offset`, `end_offset` (converted to plain-text offsets) and `matched_text`.
- `REF_TOPIC_LINK_DESCRIPTION`: the editorial title and learning prompt of a link per language, with the AI drafts and review state (17,234 rows over 16,925 links).

Notes:

- **Sizes (fresh dump).** 40,659 topics; 788,111 ref-topic links, of which 685,714 point at library text (641,397 single segments, 42,574 ranges, 1,671 sections or whole nodes, 72 in 21 distinct refs that do not parse) and 102,397 at 22,623 sheets (all `Sheet N`, never a node). The earlier snapshot had 685,703, 98,081 and 31,570.
- **Relation to `django_topics` (decided: extend in place).** Postgres already has `django_topics_topic` (slug as primary key, `en_title`, `he_title`), which `Topic._pre_save` (`topic.py:276`) keeps as a mirror of each Mongo topic, plus pools (`django_topics_topicpool` and the many-to-many table), topic of the day and seasonal topics, all keyed by that slug and edited in the Django admin. That table becomes the `TOPIC` table by adding the columns above, rather than a second topic table being created and the admin tables repointed to it. It gets an integer `topic_id`, and the existing foreign keys (pools, topic of the day, seasonal topics; small tables) switch to it, because slugs change (2,158 topics carry an `_old_slug`) and about 820,000 link rows would otherwise hold the slug. `en_title` and `he_title` are dropped from the table in this model (owner ruling, Decided 49): the admin reads the primary `TOPIC_TITLE` rows instead, a step 4 change to the `django_topics` admin. The mirror write and its drift risk go away.
- **Pools.** The `library` and `sheets` pools are maintained from the links: `Topic.update_after_link_change` (`topic.py:739`) adds or removes them when a ref-topic link is saved or deleted, then recounts. With links and topics in one database this runs in the link's transaction.
- **Counters are derived.** `numSources` and `numSourceSheets` (on every topic) become `TOPIC_STAT.num_text_links` and `num_sheet_links` (API names unchanged), recomputed in the link's transaction or by query. The stored `numSources` values sum to 191,127, not to the 685,714 text links, so the recount rule must be reproduced from `recount_sources` rather than assumed (not investigated).
- **Properties.** Today `properties` holds `{value, dataSource}` pairs (7,814; 111 spell it `data_source`) and 158 bare strings (`source`, all on Ashlag glossary topics). Person properties get typed columns, with their data sources in `property_sources`; links go to `TOPIC.external_links`; the rest (`dedup_needed` 568, `bonayich` 149, `bonayich-bavli` 18, `source` 158, and the few person-like properties on topics with no subclass) go to `extra_properties`.
- **Ranking data is derived.** `order` on ref-topic links holds what scripts compute (`tfidf`, `pr`, `comp_date`, `order_id`, `numDatasource`, `availableLangs`; and, on sheet links, `views`, `dateCreated`, `relevance`, `avg_ref_pr`, `avg_topic_tfidf`, `language`, `titleLanguage`) next to editorial values (`curatedPrimacy`, `custom_order`, `user_votes`). The editorial values get columns; the computed ones stay in `ranking_scores` and are rebuilt by the scripts that make them.
- **Offsets (decided: converted to plain text).** Today `charLevelData.startChar`/`endChar` are character offsets into the segment string **including its HTML tags**, like the linker's spans. In a sample of 600 of the 514,761 links ([`reports/naming_verify.md`](reports/naming_verify.md)), 247 had a tag before the offset; for those the slice of the raw string matched the stored `text` in 197 and the tag-stripped slice in 1. 92 of the 600 (about 15%) match neither: the string was edited after the link was written, so the offsets are stale. At migration they are converted to offsets into `STRING.plain_text`; `RESOURCE_TARGET.start_offset`/`end_offset` keep their names with that meaning. When serving `charLevelData` the API converts them back to HTML offsets, so client output is unchanged. Stale offsets are migrated as they are where they can be converted, and flagged in the migration report. Unlike the linker spans, these offsets therefore no longer depend on byte-identical HTML.
- **Category descriptions.** `category_description_en`/`_he` (Mongo `categoryDescription`, API key unchanged) is a one-line blurb shown on the topic table-of-contents card instead of the description when the topic has children (`static/js/common/TopicTOCCard.jsx:15`). It is non-empty on 17 topics; 2 of them are not top-level topics, which the code does not allow (stale, section 10).
- **Not migrated:** `expandedRefs` (derived), `is_sheet` (implied by `sheet_id`), the `class` discriminator (two tables), `ref` on topics (replaced by `parasha_anchor_id`), empty `description` and `categoryDescription` objects (31,480 and 33,461; null).

### 6.3 Later steps

Source: the 12 calendar collections, `user_history`, `user_last_place` (a new collection from Sefaria-Project PR #4127, not yet merged), `global_notification`, `word_form`.

```mermaid
erDiagram
    CALENDAR_ENTRY {
        int calendar_entry_id PK
        string calendar "dafyomi, daily_rambam, parshiot..."
        date reading_date
        int position "order of refs on one date"
        string role "main, aliyah or haftara"
        int chunk_id FK "exactly one target or unresolved_ref"
        int anchor_id FK "exactly one target or unresolved_ref"
        string unresolved_ref
        string display_en
        string display_he
        jsonb calendar_fields "parasha name and other per-calendar fields"
    }

    USER_HISTORY {
        bigint user_history_id PK "with user_id, the partition key"
        int user_id PK
        int start_chunk_id FK "range pointer, no ANCHOR row"
        int end_chunk_id FK "equals start for one segment, as for every new plain read"
        int work_id FK
        int edition_en_id FK
        int edition_he_id FK
        int sheet_id "sheet rows, no chunk"
        timestamp read_at
        timestamp received_at
        bool is_saved
        bool is_unsaved "Mongo delete_saved"
        bool is_side_panel
        string language
        int num_times_read
    }

    USER_LAST_PLACE {
        int user_id PK
        int work_id PK, FK
        int chunk_id FK "the last segment read; always one chunk"
        int edition_en_id FK
        int edition_he_id FK
        timestamp read_at "the newest read wins"
        timestamp received_at
        bigint user_history_id "with user_id, the USER_HISTORY row of this read"
        string language "nullable"
    }

    GLOBAL_NOTIFICATION {
        int global_notification_id PK
        text public_id UK "served as _id; notifications.global_id"
        string type "index, version or general"
        int work_id FK
        int edition_id FK
        jsonb content
        timestamp posted_at
    }

    WORD_FORM {
        int word_form_id PK
        string form
        string consonantal_form "consonantal form"
        string generated_by
        int_array attested_chunk_ids "attested in, checked by trigger"
    }

    WORD_FORM_LOOKUP {
        int word_form_id FK
        int lexicon_entry_id FK
    }

    CALENDAR_ENTRY }o--o| CHUNK : "single location"
    CALENDAR_ENTRY }o--o| ANCHOR : "range or node"
    USER_HISTORY }o--o| CHUNK : "start / end"
    USER_HISTORY }o--o| WORK : "in work"
    USER_LAST_PLACE }o--|| WORK : "last place in"
    USER_LAST_PLACE }o--|| CHUNK : "at"
    USER_LAST_PLACE }o--o| USER_HISTORY : "from read"
    WORK ||--o{ GLOBAL_NOTIFICATION : announced
    EDITION ||--o{ GLOBAL_NOTIFICATION : announced
    WORD_FORM ||--o{ WORD_FORM_LOOKUP : has
    LEXICON_ENTRY ||--o{ WORD_FORM_LOOKUP : "found by"

    classDef later stroke:#1d4ed8,stroke-width:4px
    class CALENDAR_ENTRY,USER_HISTORY,USER_LAST_PLACE,GLOBAL_NOTIFICATION,WORD_FORM,WORD_FORM_LOOKUP later
```

New tables:

- `CALENDAR_ENTRY`: one learning-schedule reading on one date, for all 12 calendars.
- `USER_HISTORY`: one passage a user read or saved.
- `USER_LAST_PLACE`: the last segment a user read in each work, one row per user and work.
- `GLOBAL_NOTIFICATION`: a site-wide announcement, linked to the work or edition it announces.
- `WORD_FORM`: an inflected or prefixed word form used for dictionary lookup.
- `WORD_FORM_LOOKUP`: which dictionary entries a word form leads to.

Notes:

- These move after the main cutover because nothing in it depends on them. Until then they keep their ref strings and title keys in Mongo. They are drawn here with all their attributes so the model is complete.
- **Calendars: only current and future rows move (decided).** Only rows whose date is on or after the migration date are migrated, plus any row still in effect on that date (the current week's `daf_weekly` row is dated the preceding Sunday; `parshiot` is already read forward). Expired rows are not migrated and stay in Mongo. Measured on the fresh dump against 2026-11-23: 24,064 of 54,997 rows are dated on or after that day (`daily_rambam` 7,843, `halakhah_yomit` 4,250, `yerushalmi_yomi` 3,200, `arukh_hashulchan` 2,788, `daf_weekly` 1,577, `tanakh_yomi` 1,405, `daily_mishnayot` 910, `tanya_yomi` 770, `daily_rambam_three` 724, `parshiot` 400, `dafyomi` 197, `daily_tikkunei_zohar` 0, since its schedule ends on 2024-10-12); the exact number depends on the migration date. All unparseable calendar refs (21 in `daf_weekly`, 8 in `parshiot`) are in expired rows, so none remain to migrate. The calendar API accepts any date, so after the move a request for a date before the migration returns nothing. 37% of `dafyomi` refs and 74% of `parshiot` aliyot use alias spellings (measured on all rows of the earlier snapshot).
- **`user_history` moves in a separate phase, outside this migration (decided),** because it is huge and live; its design is made then. The table is drawn here for completeness, and the points below are a non-binding sketch for that phase. Production holds an estimated 641,098,374 rows (owner's estimate), against 5 local rows, so nothing about its distribution has been measured locally. It is the highest-rate write path (one upsert per passage viewed, including side-panel views), and the mobile app syncs it as ref strings and version titles, so reads still format those strings. At this size the design needs explicit choices; a sketch:
  - **Narrow row with a range pointer.** Store `start_chunk_id` and `end_chunk_id` inline instead of an `anchor_id`, so a page view never creates an `ANCHOR` row, and drop the derived copies (`ref`, `he_ref`, `context_refs`, `book`, `categories`, `authors`, `datetime`, `sheet_title`, `sheet_owner`). Version titles become edition ids.
  - **Partition by hash of `user_id`.** Every read (`/api/profile/user_history`, the mobile sync, `USER_LAST_PLACE`) is per user, and all 12 Mongo indexes on the collection start with `uid` or are single-field. Time partitioning helps only a retention policy, which does not exist today; it can be added as sub-partitions if one is adopted.
  - **Write path.** The request has already resolved the ref, so the chunk ids cost no extra parse; the upsert key becomes (user, start chunk, end chunk, editions, secondary). Its cost on Postgres at this rate must be load-tested before cutover.
  - **Backfill.** New writes go to Postgres from the switch; old rows are copied in batches by user, newest first, while reads fall back to Mongo for users not yet copied. Recommended scope: migrate every `is_saved` row, the history row behind each last place, every `user_last_place` row, and the recent history (for example the last 12 to 24 months), and leave older plain history rows in Mongo, untouched, until someone decides they are needed. The age distribution has not been measured in production; it decides how much this saves.
- **Last places and per-segment history (tracks Sefaria-Project PR #4127, open, and its follow-up #4132; recheck this part when they merge).** The PR saves every plain read at the segment at the reading line; a read of a whole section (web before scrolling, older app versions) is saved at the section's first segment (`Ref.first_segment_ref()`), which maps directly to one chunk. Bookmarks (the Save button) are unchanged. It moves the last place per book out of `user_history` into a new collection, `user_last_place`: one record per user and book, upserted on each plain read (sheet and side-panel reads are not tracked), where a late read with an older time stamp does not move it. In the model:
  - `USER_LAST_PLACE` has the primary key (`user_id`, `work_id`) and an index on (`user_id`, `read_at` descending). The upsert keeps the newest `read_at`. `chunk_id` is always a single chunk, so there is no anchor. `edition_en_id` and `edition_he_id` come from `versions`; `he_ref` and the book title are derived, not stored.
  - `user_history_id` points at the `USER_HISTORY` row of the same read. Since `USER_HISTORY` is partitioned by `user_id` and its key is (`user_history_id`, `user_id`), a real composite foreign key (`user_id`, `user_history_id`) works. It is nullable, because the backfill may leave older history rows in Mongo; the recommended scope already copies every last place's own history row.
  - `USER_HISTORY.is_last_place` is gone: the legacy `last_place` flag is superseded by `user_last_place` and is not migrated. **Precondition:** the PR's backfill of `user_last_place` from the flag has run in production before this phase (after it, #4132 removes the read fallback to the flag).
  - New plain reads are single segments (`start_chunk_id` = `end_chunk_id`); ranges and sections remain only in legacy rows and bookmarks.
  - What the relational model removes: today an index title change or a node rename or restructure must cascade into the ref strings of `user_last_place` and `user_history` (the PR adds those cascades). Rows that point at `work_id` and `chunk_id` need none. Merging user accounts keeps the newer last place per work, and deleting a user's history deletes their last places too, as in the PR.
- **`global_notification`** (707 rows) gets work and edition keys in place of title strings; five rename and delete cascades in `dependencies.py` go away. The updates API shows its id and `notifications.global_id` (Mongo) refers to it, so it carries `public_id`.
- **`word_form`** (332,720 forms, 552,095 lookups, 6.03 million single-segment refs) follows `LEXICON_ENTRY`. 19 Klein and 201 Strong's lookups point at headwords that no longer exist.

## 7. Derived tables

```mermaid
erDiagram
    TEXT_AVAILABILITY {
        int node_id PK, FK
        string language PK
        int_array available_counts "per depth"
        int edition_count
    }

    CHUNK_STAT {
        int chunk_id PK, FK
        numeric page_sheet_rank
    }

    TOPIC_STAT {
        int topic_id PK, FK
        int num_text_links "API numSources"
        int num_sheet_links "API numSourceSheets"
    }

    NODE ||--o{ TEXT_AVAILABILITY : summarised
    CHUNK ||--o| CHUNK_STAT : ranked
    TOPIC ||--o| TOPIC_STAT : counted

    classDef existing stroke:#6d28d9,stroke-width:4px
    classDef derived stroke:#6b7280,stroke-width:4px
    class TOPIC existing
    class TEXT_AVAILABILITY,CHUNK_STAT,TOPIC_STAT derived
```

- `TEXT_AVAILABILITY` is the "small summary the database maintains" that replaces `vstate.content`. Its exact shape, and whether it is a table, a materialized view, or in-memory, is a step 4 decision made from the measured queries. Per-segment availability, link counts and the first available section are computed from `CHUNK_EDITION`, `PLACEMENT` and `LINK_END`. _Decided in step 4 (Decided 53):_ the per-segment counts are the materialised view `text_availability_node` (one row per jagged-array node); the per-depth `TEXT_AVAILABILITY` table is not used.
- `CHUNK_STAT` replaces `ref_data`, which is recomputed from links and sheets.
- `TOPIC_STAT` replaces the topic counters `numSources` and `numSourceSheets` with `num_text_links` and `num_sheet_links` (section 6.2).
- The dibbur hamatchil is no longer derived; it is stored with the text (section 4.2).
- **`translations_api`** (`reader/views.py`) is a Mongo `$lookup` across `texts`, `index` and `vstate`. It becomes a join over `EDITION_WORK`, `EDITION` and `WORK`, where the completeness flags now live. A separate summary table is added only if measurement shows the join is too slow.

## 8. What stays out

Collections that move as a later step are listed in section 6.3. "Stays in Mongo" means the collection is not migrated
and is left as it is; nothing is dropped.

| Collection                                                                                                                          | Decision                        | Reason                                                                                                                                                                                                                         |
| ----------------------------------------------------------------------------------------------------------------------------------- | ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `sheets`                                                                                                                            | Stays in Mongo, string refs     | Per the paper                                                                                                                                                                                                                  |
| `groups` (sheet collections)                                                                                                        | Stays in Mongo                  | Holds sheet ids, no refs; moves with sheets if they ever move                                                                                                                                                                  |
| `following`, `profiles`, `blocking`, `messages`                                                                                     | Stay in Mongo                   | No refs. `profiles` holds version titles in `version_preferences_by_corpus`, as today                                                                                                                                          |
| `notifications` (per user)                                                                                                          | Stays in Mongo                  | No refs; per-user fan-out. `global_id` keeps pointing at the global notification's legacy id                                                                                                                                   |
| `linker_output`                                                                                                                     | Stays in Mongo                  | 3.75 million documents (7 GB) of regenerable debug output; rerun the linker if it is wanted in Postgres                                                                                                                        |
| `layers`                                                                                                                            | Stays in Mongo                  | Legacy; `note_ids` keep pointing at notes' legacy ids                                                                                                                                                                          |
| `place`, `time_period`, `portals`                                                                                                   | Stay in Mongo                   | No refs; works and person topics hold place keys, and topics hold portal slugs, as strings                                                                                                                                     |
| `linker_feedback`, `linker_dataset_examples`, `linker_editor_history`                                                               | Stay in Mongo                   | Linker tooling                                                                                                                                                                                                                 |
| `trend`, `apikeys`, `metrics`, `leaders_*`                                                                                          | Stay in Mongo                   | No refs; `metrics` and `leaders_*` still have readers                                                                                                                                                                          |
| `django_cache`                                                                                                                      | Stays in Mongo                  | Cache. Three endpoints are served only from it (section 10)                                                                                                                                                                    |
| `locks`, `index_queue`                                                                                                              | Stay as they are                | Operational, not content                                                                                                                                                                                                       |
| `semantic_search` tables (separate Postgres database)                                                                               | Stay; re-keyed later            | Rebuildable embedding cache keyed by title, version and ref                                                                                                                                                                    |
| `garden`, `garden_stop`                                                                                                             | Stay in Mongo, untouched        | Dead feature; not in the model                                                                                                                                                                                                 |
| `counts`, `summaries`, `orphaned_files`, `translation_requests`, `shared_story`, `person`, `person_rel`, `person_rel_type`, `audio` | Stay in Mongo, untouched        | Dead: no readers in code (`audio`: 0 rows and no caller outside its model, _inferred_ dead)                                                                                                                                    |
| Expired calendar rows                                                                                                               | Stay in Mongo                   | Only current and future rows move (section 6.3)                                                                                                                                                                                |
| `vstate` (content tree, `linksCount`, `first_section_ref`)                                                                          | Not migrated                    | Computed; hand-set flags move to `WORK`                                                                                                                                                                                        |
| `dibur_hamatchils`                                                                                                                  | Not migrated                    | Replaced by `STRING.dibbur_hamatchil`                                                                                                                                                                                          |
| `term`                                                                                                                              | Split                           | 818 shared-title and scheme terms to `TERM`; section names to `SECTION_NAME`; 1,933 terms with no structural role to `TERM_TRANSLATION` (section 2). `good_to_promote`, `order`, `description` and `category` are not migrated |
| `marked_up_text_chunks`                                                                                                             | Stays in Mongo, current offsets | Linker data; valid while rendered HTML stays byte-identical (section 4.2)                                                                                                                                                      |

## 9. Decisions

### Decided

1. Sheets stay in Mongo with string refs. `EDITION` has no `publisher` or `year`.
2. Dead collections (`counts`, `summaries`, `translation_requests`, `shared_story` and the others in section 8) are not migrated and not dropped; they stay in Mongo untouched.
3. `is_primary_edition` is not unique per work. The rule is at least one primary per work; the 4 works with none are reported for an editor.
4. Edition identity is separated from per-work settings through `EDITION_WORK`. The exact key is open (below).
5. Dictionary entries are text objects stored as JSON and rendered in Python by one function per lexicon. Entry order is lexical in intent but cannot be computed, so the stored position is authoritative. The headword is still the ref: the slug keeps homograph superscripts, and the renderer strips or handles them. The trailing sub-address of dictionary refs (`Jastrow, אב 1`) is preserved, so old refs resolve identically. Entries of attached lexicons are chunks.
6. Strong's and Halachic Terminology, which are attached to no index and are not refs, are lexicon entries with no chunk; word-form lookups point at entry ids.
7. An alt-structure leaf is a label plus a range pointer. Depth 1 and 2 leaves are expanded into child reference nodes at migration.
8. Inline markup leaves the strings: `STRING_STYLE`, `STRING_FOOTNOTE`, `STRING_MARKER`, with a `raw_html` fallback.
9. The dibbur hamatchil is stored with the text as its own plain-text column, `STRING.dibbur_hamatchil`, with the body in `STRING.plain_text`, and removed from the derived tables.
10. External resources move with everything else; there is no phase 2. Notes, webpages, manuscripts and pages, media, guides and ref-topic links are in the main model.
11. The topic graph moves in the main migration: topics, topic-to-topic links, ref-topic links (including those to sheets), link types and data sources. Topic writes no longer span two stores.
12. Commentaries become derived nodes in the same production cutover. Two local passes are fine: migrate them as jagged-array nodes, then convert those that line up with their base text.
13. Jerusalem Talmud pages are migrated as they are today and reworked after the migration (item 32).
14. Text history moves to Postgres.
15. Match templates and context mutations stay rows hanging on `NODE`, because they reference terms.
16. `translations_api` becomes a join; a summary table only if measurement shows a need.
17. Tables that migrate after the main cutover are still part of the model and are drawn with all their attributes (blue): calendars, global notifications, `word_form`, and `user_history`.
18. Calendars move as a later step, but only rows current or future at migration time; expired rows are not migrated.
19. Gardens are dead. `garden` and `garden_stop` stay in Mongo and are not in the model.
20. Refs that point at a sheet (`Sheet N`, `Sheet N:M`) get a nullable sheet id and sheet node and no range. Sheets themselves stay out.
21. Unparseable note refs keep the original string in `unresolved_ref`, with no target, and are reported.
22. Ids shown to or held by clients use one scheme for old and new rows: a `public_id` column (text, unique, not null) on `NOTE`, `GLOBAL_NOTIFICATION`, `EDITION_WORK` and `REF_TOPIC_LINK`. Migrated rows carry their Mongo ObjectId string; new rows get a generated ObjectId. Version order never reads the id. No other table keeps a Mongo id.
23. The 2 orphan versions, whose indexes were deleted, are not migrated.
24. Twin indexes other than Tosefta (the same work held as two indexes) are left as later, optional work.
25. Every segment of every dictionary entry is a stored chunk, and `LEXICON_ENTRY.segment_count` is stored. The renderer writes both at migration and on every entry save: chunks placed under the entry = `segment_count` = `len(as_strings())`. This covers Ben Yehuda's multi-segment entries.
26. No dictionary ref or slug changes, for any lexicon, Jastrow included; slugs keep homograph superscripts and every existing ref keeps resolving. One stripping rule applies to rendered display strings only, with two visible differences: the 1 Animadversions headword in text-API output, and the 807 Jastrow headwords in the word-lookup popup (web and mobile). If that proves not simple, today's per-lexicon display behaviour is reproduced instead.
27. Linker data stays as it is: `marked_up_text_chunks` and `linker_output` stay in Mongo with their offsets and are not modelled. Rendered HTML must therefore stay byte-identical, which the round-trip numbers support, with `raw_html` as the fallback.
28. The dibbur hamatchil separator is a library-wide default with a per-edition override. Strings that do not fit are not split (`dibbur_hamatchil` null): 22.3% of bold-start commentary segments. This is the baseline; normalising the text itself is open (below).
29. History: text history in `CHUNK_EDITION_HISTORY` (immutable strings; each prior state of a chunk-edition with its time range, user and operation; revert points back; no stored diffs or revision numbers; legacy rows imported), and everything else in one generic `CHANGE_LOG` (section 4.3).
30. The topic table is `django_topics_topic`, extended in place with an integer key that the pool, topic-of-the-day and seasonal-topic tables switch to.
31. `user_history` moves in a completely separate phase, outside this migration, and is designed then; the notes in section 6.3 are a non-binding sketch.
32. The Tosefta merge and the Jerusalem Talmud page rework both happen after the migration, as their own step (possibly released to production together with it, but separate work). At migration the 33 Tosefta Vilna/Lieberman pairs are separate works. See "After the migration" below.
33. Section names are split from title terms: a `SECTION_NAME` table (86 rows, stored verbatim with today's Hebrew), and each jagged-array level (`NODE_LEVEL`) points at one row.
34. `TERM` keeps only shared titles (category titles, shared node titles in schemas and alt structures, collective titles) and scheme members: 818 of today's 2,781 terms.
35. Term attributes that nothing reads are dropped: `good_to_promote`, `order` (and the scheme position), `description`. `ref` stays (ref parsing reads it). `category` is dropped too (item 48).
36. The client term payload is unchanged: Python builds the same `{name: {en, he}}` mapping from `TERM`, the section names that are terms today, and `TERM_TRANSLATION` (the 1,933 terms with no structural role, which sheet-search topic filters and generic UI lookups still read), cached as today, with no client change.
37. Index offsets are stored on the node. `index_offsets_by_depth` (93 nodes in 3 works: Zohar, Sulam on Zohar, Talmud Eser HaSefirot) shifts the displayed numbers of sections or segments inside a node while the stored arrays stay zero-based. `PLACEMENT.address_numbers` holds the shown numbers and `ordinal` holds the order, and the nullable jsonb column `JAGGED_ARRAY_NODE.index_offsets_by_depth` holds the offsets exactly as MongoDB has them (null when the node has none), so the text APIs return positional arrays plus the node's own offsets and the clients number segments from them. Writes that address a segment by array position translate through the stored offsets.
    _History._ First decided (2026-11-26, early): the offsets are not stored; Python rebuilds them from the first placed address of each section. Changed (owner ruling, same day) after the resolver work showed the rule is unsafe: nothing records which nodes have offsets, about 2,500 nodes start above 1 only because their first segments are empty (the rule would invent offsets for them), and on a real offset node an empty first segment makes the derived offset wrong. The node now says what its offset is. The rebuild function (`text_model.repository.addresses.rebuild_index_offsets_by_depth`) stays as a consistency check: the texts loader records `index_offsets_rebuild_differs` (info, never fatal) when the stored offsets and the offsets rebuilt from the placements disagree; on the local dump all 93 agree.
38. The dibbur hamatchil is a nullable plain-text `STRING.dibbur_hamatchil`; `STRING.plain_text` holds the body, and markup offsets count characters of the body. The separator is a pair (text closing the bold, text after it), a library default with an edition override. A string is split only if rendering bold `dibbur_hamatchil` + close + separator + body reproduces it byte for byte; strings with markup inside the bold and all non-fitting strings stay unsplit, and so does the unbolded dash form until item 48's index review. `STRING_DH` is removed.
39. `STRING_STYLE` stores a semantic `style` (bold, italic, small, line_break, image, poetry_indent, the `mam_*` family and so on), mapped by the renderer to one canonical tag or class; `strong`, `em` and other source spellings are kept only in `tag_raw` / `html_attrs_raw` when they differ.
40. Entity overrides (`text_overrides`) become `STRING_STYLE` rows of style `raw_run`, with the source run in `html_attrs_raw`; `STRING` has no JSON column.
41. End footnotes are `STRING_FOOTNOTE` rows with a null body and their class in `html_attrs_raw`; there is no `kind` column, and the key is `string_footnote_id`.
42. Classed styles: only `direction`, `poetry_indent`, `poetry_indent_double`, `it_text` (rendered as its span class) and `instruction` are named. Every other class is one generic `css_class` style with the class kept verbatim and passed straight back (so new classes need no change; promotion to a named style is a mapping change). `span.underline` is not mapped to `underline`. A bare `<span>` is a `css_class` row with null `html_attrs`. The 218 garbage occurrences go to `raw_html`.
43. Links: link types are merged at migration from 27 spellings to 20 values plus null (`""` and `none` to null; the two `ein mishpat` spellings, the three `quotation` spellings, `related`/`related passage`, and the two `super commentary` spellings each to one value; `dibur_hamatchil` and seven small values are not yet decided). `LINK` has no `public_id`; the API serves the integer `link_id` as `_id`. `source_edition_id` becomes `found_in_edition_id` and `source_work_id` is removed. `anchorText` is not migrated.
44. Naming: booleans start with `is_`/`has_`; language columns end in `_en`/`_he` and `lang` is `language`; `position` (among siblings), `ordinal` (global sort) and `priority` (only `EDITION_WORK`) are the order words; keys are `<full_table_name>_id`, instants end in `_at`, abbreviations are spelled out. Specific renames include `LEXICON_ENTRY.first_chunk_id` and `ref_headword`, the table `STRING_MARKER` (was `STRING_ANCHOR`), `CHANGE_LOG.entity_key`, `RESOURCE_TARGET.sheet_node_number`, `NODE.referenceability` and `NODE_LEVEL.is_referenceable`, `STRING.plain_text`, `TITLE.title_text` and `NOTE.body`. The proposal to rename `type`, `style`, `role` and `scheme` columns to `kind` was rejected: `type` is the word the code and the API already use. Columns that already exist in `django_topics_*`, the paper's entity names and the semantics still being verified keep their names, and API field names do not change (the ORM/API layer maps them).
45. Verified names: `EDITION_WORK.is_original_language` (was `is_source`; API `isSource`), `MEDIA.source_name`, `source_name_he` and `source_site_url` (API `source`, `source_he`, `source_site`). `TOPIC.category_description_*` and `MEDIA.media_type` keep their names. Ref-topic link offsets were measured to count raw HTML (converted to plain text, item 46); `RESOURCE_TARGET.start_offset`/`end_offset` keep their names. Media times are cast from strings at migration.
46. Ref-topic link offsets are converted at migration from HTML offsets to offsets into `STRING.plain_text`; `start_offset`/`end_offset` keep their names with that meaning, the API converts back to HTML offsets when serving `charLevelData` (client output unchanged), and stale offsets (about 15% of a 600-link sample) are migrated as they are where convertible and flagged in the migration report. Also renamed, as new columns under the naming conventions: `TOPIC_STAT.num_text_links` and `num_sheet_links`, `REF_TOPIC_LINK_DESCRIPTION.learning_prompt`, `ai_draft_learning_prompt`, `ai_draft_title` and `ai_draft_context`, and `TOPIC.data_source_slug` and the `data_source_slug` key of `TOPIC.external_links`; API field names (`numSources`, `prompt`, `ai_prompt`, `dataSource` and so on) stay as today.
47. Following Sefaria-Project PR #4127 (open; follow-up #4132; recheck when they merge), the last place per work is its own table, `USER_LAST_PLACE` (primary key user and work; one chunk; newest `read_at` wins; composite reference to the `USER_HISTORY` row of the read), migrated in the same separate phase as `USER_HISTORY`. `USER_HISTORY.is_last_place` is dropped, on the precondition that the PR's backfill has run in production. New plain reads are single segments. The title and node-restructure cascades the PR adds over these refs are not needed, because rows point at `work_id` and `chunk_id`.
48. `TERM.category` is dropped; its one reader (`sefaria/utils/calendars.py:399`, the Torah Portions query) is replaced by `scheme = "Parasha"` in step 4. Boolean renames: `TOPIC_LINK_TYPE.is_inverse_displayed` and `is_inverse_group_related`, `USER_HISTORY.is_unsaved` (Mongo `delete_saved`), `TOPIC.is_top_level` (Mongo `isTopLevelDisplay`). The unbolded dash-form dibbur hamatchil is to be split too, decided in principle and pending the list of affected indexes; there is no per-edition "not bold" setting (Decided 49).

49. Owner rulings of 2026-11-26:
    - **Links whose end has no text** (a segment that is empty in every version) are dropped and reported; `LINK_END` has no ref-as-written column, and a link end must name an existing chunk or anchor (`chunk_id` / `anchor_id` foreign keys, exactly one of them by CHECK), so such a link cannot be stored. Duplicate links keep one row (the keep rule of the links loader); a duplicate webpage URL keeps the newest document; odd link offsets are kept and flagged; the small undecided link types stay as they are.
    - **Edition identity** is decided inside the migration by the rules of [`reports/edition_identity_decisions.md`](reports/edition_identity_decisions.md) section 2 (`text_model/migration/editions.py`): a named publication is one edition; generic titles (platform, placeholder, language-only, credit-line, bare place-and-year) split per work or per work family, joined by a shared specific source URL; near-duplicate titles are not merged. **Sefaria Community Translation is one edition per (title, language)** (7 multi-work editions), not one per book. On a new dump, a multi-work group not covered by a rule and not among the groups reviewed for the local dump is reported and split per work until an editor decides. The decisions CSV is an optional override input. `EDITION.edition_key` (unique, not null) holds the identity key; `(title, language)` is not unique. `EDITION.language_family_name` holds Mongo `languageFamilyName` only where it differs from the derivation (null = derived; 4 versions).
    - **Edition values:** an edition holds a field's value when more than half of its works share it (compared after noise normalisation; the 516 source-URL spelling normalisations are accepted), otherwise null; every book whose value differs carries it as an `EDITION_WORK` override (`''` = explicit no value). Override columns: `origin_url`, `purchase_url`, `purchase_image_url`, `description`, `description_he`, `title_he`, `license`, `is_digitized_by_sefaria`, `short_title`, `origin_url_he`, `short_title_he`. Every override is listed for review in `reports/edition_overrides.md` / `.csv`. **`digitizedBySefaria`: a missing value stays missing**: the edition holds the flag only when none of its books lacks one; otherwise the edition value is null and each book with a value carries it as an override, so a book without one inherits null (API rendering unchanged).
    - **German Mishnah** ("Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de]"): all 63 translation tractates carry the talmud.de URL (a deliberate change of the 11 that cited the NLI record), the 65 commentary works keep the NLI record; a named rule in code, its changes listed in the load report.
    - **Ref-topic links** whose topic does not exist (311) are dropped and reported; `REF_TOPIC_LINK.topic_id` stays not null. **`REF_TOPIC_LINK.user_votes` is numeric** and holds the 6,029 fractional averages.
    - **`WEBSITE.updated_at`** holds Mongo `lastUpdated`.
    - **Start-only alt-structure leaves** (61 depth-2 leaves, 1,711 items): each item ends one segment before the next item's start, the last at the leaf's end; leaves whose items exceed the leaf are flagged; the start stays the item's own chunk (the contents-page target). `REFERENCE_NODE` now requires both ends for a range.
    - **Topics:** `TOPIC_EXTERNAL_LINK` becomes `TOPIC.external_links` (jsonb) and `TOPIC_LINK_TYPE_SCOPE` becomes `TOPIC_LINK_TYPE.scope` (jsonb); both tables are dropped. `TOPIC.en_title` / `he_title` are dropped (the admin reads the primary `TOPIC_TITLE`, a step 4 change). The slug is text, so over-long slugs load; an empty slug is skipped and reported. The integer `topic_id`, `TOPIC_TITLE` and `TOPIC_ALT_ID` stay.
    - **Links whose found-in version no longer exists:** the edition is recovered where it can be done confidently (a history record of the version, the source work having one version, or exactly one version of the source work having text at every source end); the rest keep `found_in_edition_id` null and are reported ([`reports/found_in_recovery.md`](reports/found_in_recovery.md)).
    - **Dibbur hamatchil:** no per-edition "not bold" setting; separators are not rewritten (open decision 3 closes as option (a)).
50. Owner rulings of 2026-11-26 (second round):
    - **Dibbur hamatchil candidates widened.** Candidates are the strings under nodes flagged `is_segment_level_dibbur_hamatchil`, plus every string of an unflagged commentary whose strings mostly open with bold (bold-start share at least 0.50, dash-form share under 0.20: bucket B of [`reports/dh_candidate_indexes.md`](reports/dh_candidate_indexes.md)). "Is a commentary" is decided from the index: `dependence` Commentary, a non-empty `base_text_titles` (not for Targum), or a category path element naming commentary ("... Commentary ...", "Rishonim on", "Acharonim on", "Mefarshim"). This moves 8 indexes from bucket C to B (Midrash Lekach Tov and four of its parts, Reshimot Shiurim on Sanhedrin, David Zvi Hoffmann on Exodus, Lechem Shamayim's introduction).
    - **Dash form split in bucket D only, rendered bold.** In the dash-majority indexes (dash-form share at least 0.50 and bold-start share under 0.20 of the index's candidate strings), `text - body` is split: `text` is the dibbur hamatchil, the original separator (`-`, `–`, ...) becomes the separator, with an empty close, of the pair in force for that book, so the body is unchanged, and the DH renders inside `<b>`...`</b>` like every other DH. This deliberately changes the rendered string for those strings ("experiment, may be revised"); it is one switch (`DASH_DH_SPLIT` in `text_model/migration/dh_candidates.py`), and the round-trip check counts it as a named expected difference.
    - **Original offsets of ref-topic links.** `REF_TOPIC_LINK.original_start_char` / `original_end_char` keep Mongo's HTML offsets for every link whose offsets could not be converted to plain-text offsets (in a footnote, inside markup, no string, out of range, invalid, in the dibbur hamatchil); converted offsets stay in `RESOURCE_TARGET`. Fixing those classes is later work.
    - **Named sections in alt structures cover the whole section** (rule `FIRST_SEGMENT_SECTION_LEAVES` in `text_model/migration/refnodes.py`, one switch). When every depth-0 leaf of one alt structure that points into a depth-2 schema node is the first segment of a different top-level section (`X n:1`), at least 2 such leaves naming at least 80% of the node's sections, each leaf ends at its section's last chunk; its start stays the leaf's own chunk (= the section's start), so `wholeRef` is recoverable, and each widened group is flagged `alt_first_segment_leaves_cover_section`. This applies to Seder HaDorot (Tanaim and Amoraim, Authors, Compositions: 7,308 leaves, 110 ends extended) and Sefer Puah (Volumes: 16 nodes, 102 leaves, 102 ends extended); 3 small commentaries also qualify with no change (one-segment sections). Not to Tosafot Rabbi Akiva Eiger on Mishnah: its nodes are depth 3 and the leaves name single comments. Survey: [`reports/alt_struct_named_sections.md`](reports/alt_struct_named_sections.md).
    - **Numeric section addresses stay.** Named sections are reference nodes over the numeric level; the names do not replace the numbers as addresses (existing refs such as `Seder HaDorot, Tanaim and Amoraim 12:2` must keep resolving).
    - **Title-only commentaries stay out of the dibbur hamatchil candidates** (Chasidut works titled "... on Torah", Midrash Lekach Tov on Ruth): the title is not evidence. **The 55 Alshich on Five Megillot strings** that no longer split after the widening are accepted. * **The dibbur hamatchil form is per book inside an edition.** `EDITION_WORK.dibbur_hamatchil_close` / `_separator` override the edition's pair for one work (both set or both null, CHECK `edition_work_dh_pair_both_or_neither`; null inherits, as for the other overrides). The edition holds its majority pair over all its books' candidate strings; a book whose own most common pair differs carries it as an override. The pair in force is resolved in one place and one order, book override, then edition, then the library default (`.`, one space): `EditionRules.for_work` and `resolve_dh_pair` in `text_model/markup/model.py`, used by the loader's split, by `render` and by the round-trip check. The pair is not stored per string: a split string keeps only `dibbur_hamatchil` and its `plain_text` body, and the HTML is rebuilt with the pair in force. So changing an edition's or a book's pair later changes the rendered HTML of every string already split under it (new close and separator, same DH and body, plain-text offsets unaffected), and does not split strings that were left whole; re-splitting needs a re-parse. Such a change is a content change and should be made deliberately. Result of the reload: 1,824 book overrides in 63 editions; DH splits 1,342,889 -> 1,559,046 (+219,852 in overridden books, -3,695 where a book's own majority pair excludes strings that matched the edition's pair); the 55 Alshich strings split again; dash splits 169,014.

51. Owner rulings of 2026-11-27 (exact reproduction of today's index, term and category output on Postgres). The pattern is **stored, and checked against its derivation**: where derived data is kept for exactness or speed, it is stored as MongoDB has it and the loader records an info-level problem with its own code wherever the value derived from the relational data disagrees.
    - **Node `lengths`: stored** (`JAGGED_ARRAY_NODE.lengths`, nullable `int[]`). Reason: it drives ref validation ("Genesis ends at Chapter 50"; `/Genesis.99` must be 404) and the `length`/`lengths` fields of text responses, and today's value is not what the text gives for 2,755 of 5,585 nodes (stray text, e.g. Mishnah Bava Metzia `[10, 101]` while the William Davidson English edition has 17 segments at section 73). Check: `lengths_differ_from_text` (refnodes unit `lengths_check`); report [`reports/lengths_vs_text.md`](reports/lengths_vs_text.md) / `.csv`.
    - **Dictionary `headwordMap`, `firstWord`, `lastWord`: stored** (`DICTIONARY_NODE.headword_map` jsonb, `first_word`, `last_word`). Reason: no rule reproduces all nine maps from the entries (below), and boot no longer spends about 0.8 s deriving first and last words. The true rule, measured: in the 4 lexicons whose `rid` carries a per-letter prefix (Klein, Jastrow, Animadversions, Sefer HaShorashim; `A…`, `B…`), the map is the first entry of each `rid` letter group (exact for all 4; the "first headword per letter" rule fails there because some entries are filed under another letter, e.g. Jastrow `בֵּי אֱלִישָׁפָט` is `A01881`). In the other 5 (one `rid` prefix for the whole lexicon) it is the bare-letter entry when one exists, else the first entry of the letter's section in position order: exact for BDB, Krupnik and Ben Yehuda; BDB Aramaic (`שׂ`/`שׁ`) and Kovetz Yesodot (5 letters naming the 2nd or 3rd entry of the section) follow no rule found. `rid` is not migrated, so the check (`headword_map_differs_from_entries`, from positions) flags 4 lexicons; `firstWord` is the first entry in all 9, `lastWord` the last in 7 (`last_word_differs_from_entries`: BDB, BDB Aramaic).
    - **Alternative-structure refs: the written form is not stored** (superseded by Decided 52: the target node and the written addresses are stored, the chunk range is derived). The range (start and end chunk) is the data; `wholeRef` and `refs` are rebuilt in segment form, and the parity suites accept a different string covering the same chunks (rule `alt_ref_same_text`). Kept verbatim because the clients read them and they are not derivable: the leaf's `sectionNames` (`REFERENCE_NODE.section_names`) and its numbering encoding (`REFERENCE_NODE.child_numbering`: `startingAddress`, `addresses`, `skipped_addresses`; the mobile app numbers `addresses` and `startingAddress` leaves differently, so re-encoding would shift its labels). Derived: a leaf's `depth` (0 without items, else the number of section names), the second address type of the 61 start-only leaves (the target's segment level) and their items as start points. Not migrated, accepted by rule: the vestigial `addressTypes` / `startingAddress` of depth-0 leaves (section 10).
    - **Term titles: all kept, in order.** Term translations keep every title as `TITLE` rows (new owner column `TITLE.term_translation_name`; `name_en` / `name_he` were kept as its primary titles until Decided 52 dropped them); section-name terms with a scheme are `TERM` rows (above). The scheme of the 3 terms whose scheme is a URL is nulled (section 10). `TERM_SCHEME` has 10 rows against Mongo's 3: the 7 scheme values without a document are created (section 10); the only reader of the collection is the Workflowy import's `create_term_scheme` (`sefaria/helper/text.py:873`), which creates a scheme when none exists; for these 7 names it would now find one instead (and then hits a latent bug: it keeps the name string and later reads `.name`). The import writes, which Postgres does not serve yet; to be revisited with the write slice.
    - **Index order: no position is stored.** Postgres returns index records in table-of-contents order (each category's own TOC key along the path, then `order[0]`, then the title), so ties among table-of-contents siblings are broken by title; of the derived tie-breaks measured on the Mongo data (title; composition date; base-text position; combinations) title reproduces the most sibling lists (1,238 of 1,269, against 1,235 to 1,237). The same document order also decides orders outside the table of contents that today follow Mongo's storage order (the `/api/index/titles` list, completions with equal scores); TOC order reproduces more of them than plain title order, and the rest is reported (open question). The parity suites accept a different order only inside groups of siblings whose sort keys tie (rule `toc_sibling_tie_order`), and any order of the virtual-book list; Decided 52 extends this to the title list and to name completions.
    - **Empty versus missing values are accepted, after checking the clients** (web `static/js`, the mobile app, Reader Next): `base_text_mapping` null or `''`, `era` null, `authors` `[]` or absent, `isSegmentLevelDiburHamatchil` false, `includeSections` false (the web and Reader Next tables of contents treat false and absent differently, but only on leaves with items, and no leaf with `includeSections: false` has items) and the string `"true"`, empty `match_templates`, alt-leaf `refs` `[]` / `''`, `nodeType` absent versus the class name, title `primary: false`, `order[1]`, and float versus integer `depth` / `toc_zoom` (equal after JSON decoding). Reproduced instead, because the mobile About box shows `c.NaN` for an empty `compDate`: the empty `compDate` / `pubDate` lists (`WORK.empty_date_fields`, 3 works).
    - **Loader losses: kept as Mongo has them** unless this document recorded a normalisation and no client depends on the stored form: `dependence` case variants (7, kept: every client compares `"Commentary"` with exact case), `base_text_mapping` `commentary_increment_base_text_depth` (Biur Halacha, kept), the 9 `base_text_titles` that name a work by an alternative or underscored title (kept: resolved to the work, the written form in `WORK_BASE_TEXT.written_title`; they feed the table of contents' `base_text_order` and `collectiveTitle`). Normalised as recorded: `default_struct` naming no structure (4 works, section 10; every client checks the name against the alt structures), Taanit's `checkFirst` (sections 3 and 10: the behaviour fix), `hasErrorMargin` (section 2: derived as "compDate is a range"; disagrees for 20 works, `has_error_margin_differs_from_derivation`, which changes the "c." of their composition date string; superseded by Decided 52: stored), `referenceableSections` entries beyond the depth (70 nodes, all a trailing `true`; one `NODE_LEVEL` row per level, no reader changes).
    - **A structures rerun always reruns refnodes**: the structures loader rewrites every node subtype row of a work, `REFERENCE_NODE` included, which only refnodes writes back. `load_text_model` adds `refnodes` after `structures` (after `texts` when both run), clears its checkpoints so `--resume` cannot skip it, and says so in the end-of-run summary.

52. Owner rulings of 2026-11-27, second round. Three parts of Decided 51 are replaced, because exact reproduction showed their premises false:
    - **Alternative-structure entries store what was written.** _Earlier ruling (Decided 51):_ only the start and end chunk were kept; `wholeRef` and `refs` were rebuilt in segment form as presentation, and the parity suites accepted any string covering the same chunks. _Why it changed:_ (a) the level of a ref was lost: `Psalms 1-41` (whole chapters) came back as `Psalms 1:1-41:14`, which changes `is_section_level`, navigation and context refs, and made 3,080 of the 8,037 table-of-contents leaves that list their base sections expand to other section lists; (b) the 233 entries whose range has no text could not be stored at all, so their `wholeRef` / `refs` were null in 37 works (Zohar, Pele Yoetz, Rashi on Bava Batra...). _Now:_ what the editor wrote is the data and the chunk range is derived. `REFERENCE_NODE.target_node_id` (required) is the node the ref names and `start_address` / `end_address` (nullable `int[]`) are the displayed address numbers of its start and end, at the depth the ref was written (`[1]`..`[41]` for `Psalms 1-41`; null for a whole node: 98 schema and 77 jagged-array nodes); no ref text is stored. `start_chunk_id` / `end_chunk_id` stay as the resolved range: the first and last chunk with text inside the addresses, null when there is none (232 entries; the 233rd, a start-only item, gets a range from the next chunk), so all 59,039 entries are rows. The two range rulings live in the derived range only: start-only items (Decided 49) keep their written segment as addresses and get the computed range (now computed by address, up to the next item's start address); named-section leaves (Decided 50) keep their written first segment and get the widened range. The loader checks every range against its addresses (`alt_addresses_differ_from_range`, info: 1,691 `start_only_item`, 212 `named_section_widened`, 0 unexplained). The face formats the addresses (`format_ref`, Sefaria's normal form) and reads no placement (that lookup was 0.59 s of boot). The resolver (`alt_refs`, `alt_node_addresses`) reads the target node and the addresses, the end extended to the resolved end chunk where a ruling widened it. The parity rule `alt_ref_same_text` is tightened to the written spellings of the same Ref: the new string must be exactly `Ref(recorded).normal()` (3,518 values in the index documents: a range end repeating its section, `Genesis 2:4-2:19`, 2,217; another title of the node, `Psalm 119:1-96`, 762; a comma before the address, 251; a period, 134; a range of one address, `155-155`, 63; an en dash, 6; a trailing space, 1; two of these at once, 84); the rule `alt_named_section_widened` is no longer needed. A source ref whose spelling should be normalised is a content change in the data, outside the migration.
    - **`hasErrorMargin` is stored.** _Earlier (section 2 and Decided 51):_ not migrated, derived as "the composition date is a range". _Why it changed:_ the premise is false for 20 works (18 ranges without it, 2 single dates with it), and it decides the "c." shown before their composition date; it is editorial ("the date is approximate"). _Now:_ `WORK.has_error_margin`, nullable boolean, loaded as Mongo has it (5,034 true, the rest absent), emitted by the face; the info problem `has_error_margin_differs_from_derivation` stays.
    - **`TERM_TRANSLATION` has no title columns.** `name_en` / `name_he` duplicated the primary `TITLE` rows owned by `term_translation_name` (Decided 51) and are dropped; the primary titles are read from `TITLE`, as for topics (no title mirror, Decided 49).
    - **Order ties outside the table of contents.** The ruling stands: no stored position, and Postgres orders index documents deterministically (table-of-contents order, then title). The parity suites accept, besides the table-of-contents ties (Decided 51): the `/api/index/titles` list in any order with identical contents (rule `title_list_any_order`), and `/api/name` completions in another order only among items that tie under the autocompleter's own sort key, recomputed on the backend under test (rule `completion_tie_order`; where the limit cuts a tie group, other members of the group). One `/api/name` case is not a tie: the autocompleter's TF-IDF weights depend on the order titles are trained in (`TfidfScorer.train_tokens` computes a token's idf from the number of documents seen at its last occurrence), so document order changes scores, not only ties (`/api/name/Gen?type=ref`: idf of `genevah` 6.94 on Mongo, 9.54 on Postgres). Open question.

53. Step 4, domains `version`, `text` and `availability` (2026-11-27; measurements in schema-reference.md section 9):
    - **Availability is a materialised view**, `text_availability_node` (migration 0009): per jagged-array node, its
      placed addresses and the number of `ltr` and `rtl` editions with text at each. Measured against computing per
      read (10x slower on navigation: 118 ms against 13 ms for next and previous of Genesis 1; spills to disk for big
      books) and an in-process structure (417 MB per worker, 6.8 s at boot). Created `WITH NO DATA` so an
      unrefreshed database fails loudly; refreshed after every `texts` load (10 s). The write slice refreshes it
      concurrently after text writes or turns it into a table maintained per node (section 7 and schema-reference.md
      say what the write path must do). The section 7 table `TEXT_AVAILABILITY` (counts per depth) is not used.
    - **Two placement indexes**, `(node_id, address_numbers)` and `(structure_id, ordinal)` (migration 0010), for a
      section of text and "which editions have text here" (up to 47x faster on big nodes) and for reading order
      (the table of contents' first sections: 1.5 s to 0.37 s).
    - **Text is read by address range, never by slicing a whole version.** A version's metadata comes from EDITION and
      EDITION_WORK; its text is built only when read: the projected sections of `Ref.part_projection()` for all the
      versions of one query at once, or the whole version when a caller reads `chapter`. The version state is computed
      from the view with VersionState's own code; `linksCount` is links data and is counted from the link set (MongoDB,
      links domain) when it is read.
    - **MongoDB's stored version state is not reproduced.** Where it is out of date with its own text, or counts empty
      placeholders and whitespace-only strings, Postgres serves what the text holds; the parity suites accept exactly
      that, proved by recomputing a case with MongoDB's stored state (`reports/availability_check.md` classifies it per
      work).

54. Loader losses closed after the text reads (2026-11-27), under the standing principles (keep what MongoDB has;
    nothing silent):
    - **Strings where a section belongs are kept.** Library-wide census (11,770 versions, every jagged-array node): one
      version holds strings above its node's segment level, Keter Malkhut "Tikkun Midot HaNefesh, Jerusalem 1996"
      (39 strings, 3,604 words, `chapter` = 39 strings on a depth-2 node). MongoDB serves them in every whole-version
      read (`Version.chapter`, the version download and export, word counts) and in no ref read (`TextChunk` gives
      `[]` / `''`, `$elemMatch` conditions do not match a string). Each is a `PLACEMENT` at its own address padded to
      the node's depth with `0` (`refs.SECTION_STRING_PAD`; displayed numbers start at 1, and every address of a node
      keeps one length, which `text_availability_node` needs): `Keter Malkhut 4` is `[4, 0]`. No schema change.
      Readers: whole-version and slice reads put the string at its position (`raw_indices` stops at the 0);
      `$elemMatch` conditions skip it; availability counts it as MongoDB's `JaggedIntArray._add` does (only where no
      version has text below it); ref resolution (`addresses`, `refs.RefResolver`), alt-structure ranges, the lengths
      check, the first section of the table of contents and the round-trip check skip it (`0 <> ALL(address_numbers)`).
      The strings are never dibbur hamatchil candidates. Problems: `string_above_segment_level_kept` (info, 39) and
      `string_above_segment_level_alone` (warning, 0: such a string with no text below it in any version, where
      MongoDB's first section would be the node itself). A string as the whole content of a node (address `[]`) stays
      `string_above_segment_level` (error; none in the data).
    - **Content under a key the schema does not name is not migrated** and is flagged with its full text
      (`content_key_not_in_schema`, error): English Explanation of Mishnah Makhshirin, "Mishnah Yomit by Dr. Joshua
      Kulp", key `intro`, 4 strings (an earlier draft of the Introduction node's text). No ref reaches it; MongoDB
      shows it only in the whole-version JSON download and the bulk export (open question, section 9).
    - **A key two sibling nodes share holds one content**, which MongoDB serves for both nodes; it is placed once,
      under the first node, and read back by key path for both (verified on both backends for the 7 works). Info
      problem `duplicate_key_content_shared` (79 version x node pairs; was the error `duplicate_key_content_skipped`).
    - **Depth-0 alt leaves keep `startingAddress` and `addressTypes`** (supersedes section 10's "vestigial, not
      migrated" for these two fields and the parity rule `alt_depth0_vestigial`): `contents()` derives the leaf's
      `offset` from them (83 leaves, Mikdash Melekh and 5 other works) and passes `startingAddress` through when
      `includeSections` expands the leaf (38 leaves, Piskei Recanati, Sefer HaTerumah). Stored verbatim in
      `REFERENCE_NODE.child_numbering` (jsonb, as for numbered leaves) and emitted by the face. The leaf-level `refs`
      of depth-0 leaves stay not migrated.
    - **The `refs` and `offset` of `includeSections` leaves are derived from the version state** (Decided 53): no
      stored value differs; MongoDB's stale state explains every difference, proved leaf by leaf
      (`scripts/relational_text_model/alt_refs_state_check.py`, entries in
      `sefaria/tests/parity/expected_alt_refs_recount.json`).
    - **Linker spans on split dash-form strings are re-based at read time** (Postgres only, `wrap_all_entities`,
      `text_content.apply_linker_spans`): the spans count characters of MongoDB's `dh - body`; the rendering adds
      `<b>` (3 characters before the DH) and `</b>` (4 after it), so a span after the DH moves by 7 and one inside it
      by 3, applied with MongoDB's own guard and tags (the `data-range` attribute keeps MongoDB's offsets). A span
      across the end of the DH is applied as MongoDB applies it, and that string then renders without the bold (2
      spans). A rendered `<b>dh</b> - body` can also be a bold DH with a dash separator stored as such in MongoDB
      (1,003 split strings; the rows do not say which): the spans decide (re-based only when some span matches the
      dash form and none matches the rendering; no segment matches both).

55. Step 4, domain `links` (2026-11-27; indexes and measurements in schema-reference.md section 9, timings in
    `reports/links_read_timings.md`):
    - **A link is found through what its end points at**, not through MongoDB's stored `expandedRefs`: a chunk of the
      ref, a range or section anchor of the ref's structure whose ordinal range overlaps the ref's, a node anchor on the
      ref's node or an ancestor. The stated range is the truth. Library-wide census (`reports/links_expanded_refs.md`):
      10,314 loaded links have stored `expandedRefs` that differ from the expansion of their refs today; against what
      Postgres serves, 15,785 (link, segment) lookups gain a link (9,404 ends; 7,271 of them are one dictionary, A
      Dictionary of the Talmud, whose stored segment refs are in another Unicode form than the ref Sefaria builds, so
      MongoDB never finds them by segment) and 39,843 lose one (11,657 ends; mostly segments the stored list names that
      have no text any more). `61a622f087f574a17ca6a8ca` (Jerusalem Talmud Eruvin 7:1:2-10:4) is one of 1,247 ends whose
      stored list misses segments of the stated range. Not reproduced; the parity oracle accepts exactly these links.
    - **Mongo-shaped documents for the existing classes** (`text_model/repository/links.py`): `refs` from the ends
      (ranges clamped to text, a whole daf or section range written as its first and last segment), `expandedRefs`
      and `availableLangs` computed (not stored), `type` the merged slug (`''` for none), `_id` the integer link id,
      `source_text_oid` the found-in edition's version in one of the link's works, `charLevelData` offsets converted
      back from plain text to positions in the rendered string. `anchorText`, `highlightedWords` and the
      `is_first_comment` fields are not served; the table of contents and `Index.get_first_ref_in_base_text` compute the
      first comment with the flagging script's own rule for every pair of a commentary on several base texts (MongoDB's
      61 flags are a stale snapshot: Chizkuni/Deuteronomy has a flag that differs, Ein Ayah/Shabbat none, and for both
      MongoDB's own `get_first_ref_in_linkset` gives today what Postgres gives).
    - **Queries served**: `LinkSet(ref)`, load by id, and at the call sites that sent MongoDB queries on `refs`
      explicit functions (`get_first_ref_in_linkset`, `get_link_counts`, `get_book_category_linkset`, the v1 texts
      API's inline-citation test, the dependency count of `check_index_dependencies_api`). Any other query shape raises
      `UnsupportedQuery` (inventory in the links module and the step 4 report): the modtools CSV export
      (`get_csv_links_by_refs`), `get_category_*_linkset`, `LinkSet()` over everything (pagesheetrank), garden, clean.
      The raw links export (`export_links`) refuses on Postgres. Writes (save, delete, the autolinkers and rebuilds,
      CSV import/removal, the index cascades, language availability updates) raise `PostgresWriteNotImplemented`
      before anything runs. (Writes: closed by Decided 61. The readers named here: served or confirmed working by
      Decided 64, except `LinkSet()` without a limit.)
    - **Data losses found** (loader, reported, not changed): the 9,804 `charLevelData` ends whose version title names no
      migrated version have no edition, so `versionTitle`/`language` cannot be served; 2,230 char offsets the loader
      could not convert were kept as HTML offsets in a column of plain-text offsets with nothing marking them (problem
      log `char_offsets_*`, `char_level_text_missing`), so the read path converts them again (wrong for those;
      closed by Decided 57: marked, served as stored); the `language` stored next to an essay link's `ALL`
      selector ('en' or 'ALL') is not kept (served as 'en').

56. Step 4, domains `topics` (with the external resources of slice 6) and `lexicon` (slice 7) (2026-11-28; index and
    measurements in schema-reference.md section 9, "Indexes chosen in step 4 (topics, resources, lexicon)"):
    - **Faces.** `Topic` (and its person/author subclasses), `TopicSet`, `IntraTopicLink`, `RefTopicLink`,
      `TopicLinkType`, `TopicDataSource` and their sets read `text_model/repository/topics.py`; `WebPage`, `WebSite`,
      `Manuscript`, `ManuscriptPage`, `Media`, `Guide`, `Passage` read `resources.py`; `Lexicon`, `LexiconEntry` (the
      subclass is still chosen by `parent_lexicon`) read `lexicon.py`. Each serves only the query shapes the code base
      sends (inventory in the module docstrings); any other raises `UnsupportedQuery`, every write
      `PostgresWriteNotImplemented` before any hook (also `Topic.set_slug` / `merge`, the topic batch jobs and
      `update_authors_data`, which write MongoDB directly).
    - **A ref finds its ref-topic links, manuscript pages, media and guides through their targets** (as links do): a
      chunk of the ref, a range or section anchor overlapping its ordinals, a node anchor containing it, or an
      unresolved target whose written ref matches. The stored segment lists (`expandedRefs`, `expanded_refs`,
      `ref_list`) are computed from the targets. Ref-topic link `charLevelData` offsets are converted back to positions
      in the rendered HTML (one offset map per string); offsets not converted at load are served as the stored
      `original_start_char` / `original_end_char`.
    - **Not served from Postgres: `word_form`.** `WordForm` stays on MongoDB under every backend (explicit,
      `storage_domain = None`); the entries its lookups name come from Postgres. Since 2026-12-10 WORD_FORM /
      WORD_FORM_LOOKUP are loaded (domain `word_forms`, migration `0023` adds `word_form_lookup.is_primary` and the
      indexes on `form` and `consonantal_form`) and read by the new `/api/tm/words` only (new-apis.md, Lexicon). Entry `rid` is not served; `prev_hw` / `next_hw` are the neighbours by
      position.
    - **MongoDB's order of an index scan is mimicked** where call sites depend on it (`get_media_for_ref` takes the
      last document's metadata; stable sorts of topic lists keep tie order): documents found by stored segment refs
      come by their smallest matching ref, then id.
    - **Expected differences** are proved by a recompute oracle (`sefaria/tests/parity/topic_oracle.py`, oracle
      `topics_decided_differences`, which also covers resources and lexicon), each rule named with its reason and the
      count it covered; plus the reviewed entries for the orphan records the library probe sees only on MongoDB (2
      versions, 99 stale version-state titles).
    - **Data losses found** (loader, reported, not changed): the 311 ref-topic links whose topic is no topic (T1;
      `recommend_topics` for `Genesis` raises `AttributeError` on MongoDB because of them and returns a clean result
      on Postgres); intra-topic link ends naming no topic loaded as null (79); an empty `order.curatedPrimacy` (`{}`,
      69 links) is not kept; `charLevelData` editions not found (5,909: no `versionTitle`/`language`); a topic's empty
      `description` / `categoryDescription` cannot be told from an absent one (served as `{}`, MongoDB's majority form:
      31,480 of 38,141; 6,661 have no field); one topic with an empty slug was not migrated; one intra-topic link
      end named by an old slug (`law`) points at its topic (`laws`), which MongoDB skips, so the topic table of
      contents lists `laws` once more.
    - **Order that is not data, made visible.** The topic table of contents and the autocompleter are built from the
      order MongoDB's index scans return topics and `displays-under` links (insertion order, which Postgres does not
      keep: 19 of 41 parents differ from Mongo id order); it decides ties among equal `displayOrder`, under which
      parent a topic listed twice is expanded, and which of two topics with the same title the completion trie keeps.
      The oracle proves these by rebuilding both with MongoDB's order.

57. Step 4, read performance round 1 (2026-11-28; measurements in `reports/read_performance_round1.md`):
    - **The version state of each work is stored as derived data**, `work_availability_state` (migration 0015): the
      `content` and `first_section_ref` of its VersionState document as VersionState's own code computes them from
      `text_availability_node` (Decided 53), one `json` row per work (10 MB for the library). A state read is one row
      instead of rebuilding the document on every request (Genesis 5.8 → 0.6 ms, Mishnah Berurah 60 → 5 ms; v3
      `Berakhot.2a` Mobile −70%). Written by `manage.py refresh_text_availability` (the whole library in 60 s; the end of
      every `texts`, `markup` or `structures` load runs it after refreshing the view); `--check` recomputes every work
      and flags each row that differs as `availability_state_differs` (0 on the local database). A work without a row
      is computed from the view on read, so a missed refresh costs speed, never content; a stale row is what the check
      finds. Chosen over reading only the needed nodes from the view (2.4–4.3 ms for one leaf: the view's arrays are
      decoded whole) and over a per-process cache (cold for the long tail of works in every worker, and cross-process
      invalidation). **The write path must**: after any change to `chunk_edition` rows, placements, an edition's
      `direction`, or a work's structure, recompute the view rows of the nodes concerned (or refresh the view) and then
      rewrite the stored row of each work concerned in the same unit of work (6–60 ms per work).
    - **Char offsets the loader could not convert are marked and kept as stored** (owner's standing ruling, as for
      topic links): `link_end_detail.offsets_not_converted` (migration 0016), true for the 2,230 ends of the problem
      log (`char_offsets_inside_markup` 2,004, `_out_of_range` 87, `_in_dibbur_hamatchil` 35, `char_level_text_missing`
      104; filled from the log by a targeted update, and by the loader on a reload). The read path serves those offsets
      unconverted, MongoDB's own; the parity rule `char_offsets_not_converted_at_load` is removed (exact agreement).
    - **The face's connection runs with `max_parallel_workers_per_gather = 0`**, applied to every face statement: it
      removes a 2 ms parallel-worker launch on reads of large nodes (Mishnah Berurah 1, plain strings: −77%) and
      changed no measured text read; the link statements did not need parallel plans once the link read path was
      reduced (round 1 item 5).
      It also runs with `jit = off`: the planner expects hundreds of thousands of rows of the statements that walk an
      anchor's placements, and PostgreSQL compiled them on every run (10 ms for 0.4 ms of reading, one or more
      times in each `/api/links` and `/api/related`).
    - **`anchor (ordinal_range)` GiST dropped** (migration 0017): every query on ordinal ranges also names the structure
      and uses `anchor (structure_id, ordinal_range)`; plans identical with and without it.
    - **A link read with text reads its sections in bulk** (`get_links` with text on Postgres:
      `versions.prefetched_sections`): one statement for the cells of every linked section and only the strings a
      merge of each direction takes at the linked positions, instead of one `TextChunk` per section and language
      (Genesis 1:1: 11,408 → 674 statements); output identical (verified per ref and by the parity suites).

58. Step 4, writes, first half (2026-11-28; slice 8a-8d: index, versions, text, history; links, topic links,
    resources, lexicon and batch jobs are the next round). Code: `text_model/repository/write_*.py`; the model classes
    keep their names and behaviour and dispatch their storage step (`AbstractMongoRecord._write_postgres` /
    `_delete_postgres`); MongoDB is never written on Postgres (no dual write).
    - **One unit of work per logical write** (`write_unit`): an `Index`, `Version`, `TextChunk`, `VersionState` or
      `History` save or delete, or a whole schema helper, is one transaction holding its rows and every derived row
      (below); nested writes join it. While it is open the read face reads through its connection, so what the write
      reads back (the library rebuilding the index, a ref parsed for an alternative structure) sees its own rows. The
      tracker keeps today's order: the text save is one unit, the history record written by `log_text` the next
      (as MongoDB writes the history after the text; a crash between them leaves the text saved and no history row,
      as on MongoDB).
    - **The loader is the write path's rule book.** An index save runs the loader's per-work units
      (`works.load_works`, `load_base_texts`, `structures.load_work`, `refnodes.load_work`) on the saved document
      through a stand-in for MongoDB (`write_loader.DocMongo`); a text save walks the content with the loader's
      `texts.version_segments`, places it with `texts.shown_address`, decides candidacy with `texts.node_candidacy`
      and the stored `dh_candidate_index`, parses with `strings.StringBatch` under the pair in force (`dh_rules`), and
      resolves citations with `refnodes.resolve_citation_targets`. These were extracted from the loader without
      changing it (693 `text_model/tests` pass).
    - **Version -> edition rule.** A new version (or one whose versionTitle, language or direction changes) is placed
      by the loader's `group_versions` run over its (versionTitle, language) group as Postgres holds it plus this
      version: an existing edition with the resulting key is joined, else one is created (`|version=<id>` for a second
      version of one work under one key, `|direction=<d>` when the edition's direction differs). Existing editions are
      never regrouped by a write. Edition values: a one-work edition holds the version's own values; in a shared
      edition a differing value (after `editions.canon`) is this work's override (`''` = explicit no value), and the
      shared edition is never edited by one work. A version leaving a shared edition takes its chunk-editions and its
      history with it. An edition with no work left is deleted only when nothing names it (history, link details,
      topic-link targets, lexicons), so a deleted version's history stays readable.
    - **Text is a diff of cells.** Only cells (chunk-editions) whose HTML changed are written; strings are immutable
      (new STRING rows, the chunk-edition repointed). `TextChunk.save` reads and writes only its top-level section of
      its node. A string that does not round-trip is stored as `raw_html` and recorded in the problem log
      (`fallback_<reason>`, domain `write`), silently for the user. Whitespace-only strings, content deeper than its
      node and content under a key the schema does not name are not stored, as at load (problems recorded).
    - **Shape.** A new address gets a chunk and a placement (a vacated placement's chunk is reused); ordinals of the
      node are renumbered by the loader's rule and the anchors of the structure follow their start and end chunks.
      An address left without text in every edition loses its placement and chunk, unless something names the chunk
      (its history, a link, a citation): the placement then stays, _vacated_ (no chunk-edition), so the chunk keeps
      its ref. Readers that mean "with text" skip vacated placements (`availability.first_placements`,
      `write_text.WriteRefResolver`); after writes a fresh load would not have them (an open question).
    - **History** (Decided 29). A tracked change opens a CHUNK_EDITION_HISTORY row with the chunk-edition's current
      `string_ids` (`[]` when emptied) and closes the previous one; a hidden `baseline` row keeps the state before the
      first tracked change no row holds (text loaded from MongoDB, or an untracked save), so every change has a
      predecessor. Other records are CHANGE_LOG rows by the loader's mapping (`history.change_log_row`). `HistorySet`
      reads both back as today's documents (`diff_html` and `revert_patch` computed from the two string lists,
      `revision` = the row id). Text history of chunks that lose their placement for good (a deleted work, a removed
      node, a merged segment) becomes CHANGE_LOG rows of entity type `text` keyed by the ref, diff and patch computed
      first, so it stays findable by ref as on MongoDB. "None text" (modify_bulk_text without `type`) is stored as
      `edit` (the operation CHECK); expected difference.
    - **Revert** works on the new history: `/api/revert/.../{rev}` takes the history row id (the `revision` of the
      documents), and `text_at_revision` returns the text that row recorded (legacy rows: MongoDB's patch chain). On
      MongoDB revert crashes (`revision` is never written; pinned by `wp_revert_positions_test`).
    - **Positions into an edited string** (owner ruling): link-end detail and topic-link / resource-target offsets
      into the old string are moved when the marked words occur exactly once in the new plain text, else kept and
      recorded as stale (problem `char_offsets_stale_after_edit`); never deleted. No column marks the row itself: a
      record-level flag needs a schema change (open question). Offsets the loader kept unconverted are stale whenever
      their text changes.
    - **Follow by key.** A rename re-keys the id map (work, structures, nodes, per-work edition keys); versions,
      history, version state, links, topic links and manuscript pages point at ids, so the MongoDB cascades for them
      are no-ops on Postgres; notes, sheets, user history, notifications and linker spans stay in MongoDB and their
      cascades still run. Schema helpers move text with the node (`write_library.structure_change`: content moves,
      re-addressing, and the join of a node made shallower), so chunk identity, and what points at chunks, survives.
    - **Derived data in the unit.** `work_availability_state` of every touched work, from the base tables with
      VersionState's own code; `text_availability_node`: the rows of the touched works' nodes rewritten in the unit
      (a table since Decided 59; as a materialised view it was refreshed whole, about 13 s per write). Also
      `chunk_edition_html` (the rendered cell), citation targets, alternative-structure ranges (refnodes rerun on
      index saves), anchor ranges. Stored `lengths` change only with an index save, as today.
    - **Version state is always fresh on Postgres.** MongoDB's stored state goes stale until `count_segments` or a
      refresh (`count_after=0`, a deleted version); on Postgres it is derived data kept right by every write, so those
      two characterizations are expected differences. VersionState saves write the hand-set flags (WORK columns).
    - **Concurrency.** Writers of one work are serialised by `SELECT ... FOR UPDATE` on its WORK row for the whole
      unit (ordinals, placements, chunk creation at an address, the history chain); names without a row yet (a new
      title, an edition key) by transaction-scoped advisory locks; `edition_key`, `work.title`, the id map's key and
      `chunk_edition_history_one_current` are the backstops; anchors keep the loaders' advisory lock.

59. `text_availability_node` is a table, maintained per work (2026-12-02; migration `0019`). It was a materialised
    view (Decided 53), which can only be refreshed whole: about 13 s on the local library inside every text write.
    Same name, columns and rows, so readers are unchanged. A write rewrites the rows of the jagged-array nodes of the
    works whose placements or chunk-editions it changed, inside its unit
    (`text_model.repository.availability.rebuild_node_rows`: 2 statements); a load rewrites every row at the end of
    its run; a row goes with its node (`ON DELETE CASCADE`). Derived data, stored and checked against its derivation:
    `manage.py refresh_text_availability --check` reports every node whose row differs from what the base tables give
    (0 on the local library after the write tests). The setting `TEXT_WRITE_AVAILABILITY_VIEW` is gone. What the view
    gave and the table does not: an unpopulated view raised on read; an empty table reads as "no text", so the check
    belongs after every load (the loader's end-of-run step rewrites the table itself).

60. Stale positions are marked on the row (2026-12-02; migration `0020`): `link_end_detail.offsets_stale` and
    `resource_target.offsets_stale`. A text write moves a position when its marked words occur exactly once in the new
    text; otherwise the offsets stay as they were and the row is marked (before, only the problem log said so). A
    marked row stays marked until something re-anchors it; it is never deleted. Reads are unchanged. The loader's
    lengths check counts only placements with text (a placement a write vacated is not text of its node).

61. Step 4, writes, second half, links (2026-12-03; `text_model/repository/write_links.py`). `Link.save`,
    `Link.delete`, `LinkSet.delete`, the tracker's link calls, the autolinkers and the rebuild and CSV helpers write
    Postgres; MongoDB is not written.
    - **A saved link gets the rows a loaded one gets.** The save runs the loader's own functions on the one document
      (`prepare_link`, `build_details`, `convert_char_offsets`, link types), in one unit of work, inside a savepoint.
      An update keeps the link id.
    - **Queries of the write path.** `Link().load` / `LinkSet` queries that name refs (exact, `$all`, `$in`, the
      clause of `Ref.ref_regex_query()`, a regex anchored at a title), an id, a generator or a source version find
      candidate links through the chunks and anchors and are then filtered by MongoDB's own conditions on the
      rebuilt documents. A query that names none of these is refused (`UnsupportedQuery`).
    - **An end at one segment without text gets a chunk placed there without text.** MongoDB links a commentary to a
      base segment before the base text exists; the link must be found when the text comes. A range, section or node
      with no text at all is refused (`InputError`): it has no chunks to span.
    - **Two links cannot have the same two targets** (`link_end_unique_targets`): a save or an update that would
      make a second one raises `DuplicateRecordError` (MongoDB checks new links only and lets an update create an
      exact duplicate).
    - **Not stored:** `anchorText` and `highlightedWords` (as at load, section 5): a saved link reads back without
      them.
    - **Cascades.** An index delete deletes the links with an end in the work. An index rename needs nothing for the
      links (ends point at chunks and anchors); the refs kept as text in the CHANGE_LOG rows of links and notes are
      rewritten, and so is the title a commentary wrote for its base text (`work_base_text.written_title`).
    - **Link ids are integers** (section 5): the delete API and `load_by_id` take the digits.
    - Also fixed with this round: a removed node's text history is archived with the refs taken before the nodes are
      rewritten; a history query by a ref below a node (`^<title>, <node>`) finds its work.

62. Step 4, writes, second half, topics (2026-12-03; `text_model/repository/write_topics.py`). Saves and deletes of
    `Topic` (with `PersonTopic` and `AuthorTopic`), `IntraTopicLink`, `RefTopicLink`, `TopicLinkType` and
    `TopicDataSource`, and the helpers and APIs built on them (`update_topic`, `topic_change_category`,
    `edit_topic_source`, `update_order_of_topic_sources`, `delete_ref_topic_link`, the image helpers, `Topic.merge`,
    `set_slug`, the cascade of a description change into links), write Postgres; MongoDB is not written.
    - **A saved row equals a loaded row.** Every save runs the loaders' mappers on the one document (`map_topic`,
      `map_topic_link`, `map_link_type`, `map_data_source`, `split_order`, `map_description`, the `charLevelData`
      conversion, `resource_lib.target_of` / `target_row`), inside a savepoint. An update keeps the id
      (`topic_id`, `topic_link_id`, the ref-topic link's `public_id`).
    - **Units of work.** A ref-topic link with its topic's recount, a topic delete with its cascade, a merge and a
      slug change are each one transaction (on MongoDB they are several record writes).
    - **Derived data is stored, and checked against its derivation.** TOPIC_STAT and the `library` / `sheets` pool
      memberships are rewritten for the link's topic by every ref-topic link write, with the loader's statement
      (section 6.2, "Counters are derived" and "Pools"); a new topic gets 0 and 0. A topic save does not write the
      counters, so every topic reads `numSources` and `numSourceSheets`, and a value set on the object is not kept.
      `manage.py check_topic_stats` compares both with the links (0 differences on the local library, 3 s).
    - **The `django_topics` app is not switched yet.** Its own tables (the default database, keyed by slug) are what
      `Topic.get_pools` and the admin read, so the model still writes them as on MongoDB (the slug mirror in
      `_pre_save`, `add_pool` / `remove_pool`, the slug update, the delete). The text model's copy of the pool table
      is the derived data above. Switching the app to these tables (Decided 30, 49) removes the second write.
    - **A slug change needs no cascade in Postgres**: links, pools, work authors, topics of the day and seasonal
      topics point at `topic_id`. `Topic.merge(old_slug)` therefore finds no link to re-save, and links are not
      validated again by a rename (on MongoDB a link that no longer validates is deleted by it). The collections
      that stay in MongoDB (sheets, linker spans) are cascaded as before. A merge of two topics moves the other
      topic's links through the model and repoints its WORK_AUTHOR rows.
    - **Targets.** A ref-topic link at one segment without text gets a chunk placed there without text (as a link
      end, Decided 61); a section, range or node without any text is kept as the ref as written (`unresolved_ref`),
      as at load, and is found by its topic only (MongoDB stores no `expandedRefs` for it either).
    - **Queries of the write path** go through the read face unchanged (a topic by slug, title or alternative id;
      links by their topics, their id or a ref; link types and data sources whole) and are filtered by MongoDB's own
      conditions on the rebuilt documents. One addition: an intra-topic link is found by its id.
    - **Index cascades.** A rename needs nothing for targets that are chunks or anchors; the refs kept as written
      are rewritten (`rename_unresolved_refs`). A delete deletes the links whose target lies in the work, through
      the model as MongoDB does (so their topics are recounted and leave their pools): they are found by their rows
      (`ref_link_ids_of_work`: chunks, anchors, refs as written), because the versions are deleted before this
      cascade runs and a work without text finds nothing by ref. `write_library.delete_work` then deletes any that
      are left (`delete_ref_links_into`), with their topics' derived rows.
    - **Deletes that MongoDB leaves dangling.** A link type that links use cannot be deleted (`InputError`; the
      foreign key is required). A deleted data source leaves its links without one (null). A topic deleted without
      its cascade takes its ref-topic links with it and leaves intra-topic link ends and `unambiguousToTopic` null.
    - **Loader rules a save follows** (a saved link reads back as a loaded one): an empty `order` or an empty
      `curatedPrimacy` is not stored; description keys outside the known ones and an `unambiguousToTopic` that is
      no topic are not stored (recorded, domain `write`); a slug is not looked up as an `_old_slug`.
    - **Still refused** (`PostgresWriteNotImplemented`): the batch jobs that write the collections directly
      (`generate_all_topic_links_from_sheets`, `recalculate_secondary_topic_data`, `add_num_sources_to_topics`,
      `calculate_popular_writings_for_authors`, `update_authors_data`) and bulk set deletes. Closed by Decided 64.

63. Step 4, writes, second half: external resources, lexicon, terms and categories (2026-12-03;
    `text_model/repository/write_resources.py`, `write_lexicon.py`, `write_terms.py`). Saves and deletes of `WebPage`,
    `WebSite`, `Manuscript`, `ManuscriptPage`, `Media`, `Guide`, `Passage`, `Lexicon`, `LexiconEntry` (and its
    per-lexicon subclasses), `Term`, `TermScheme`, `NonUniqueTerm` and `Category`, and the helpers and endpoints built
    on them (the linker's `add_or_update_from_linker` / `/api/linker-track`, `sefaria/helper/category.py`,
    `change_lexicon_headword`, `/api/terms`, `/api/category`, `/api/lexicon-entry`), write Postgres; MongoDB is not
    written. `WordForm` stays on MongoDB (its tables are empty).
    - **A saved record gets the rows a loaded one gets.** Each save runs the loader's own mapper on the one document
      (`resources.map_webpage` / `map_website` / `map_manuscript` / `map_manuscript_page` / `map_media` / `map_guide`,
      `resource_lib.target_of` / `target_row`, the passage rules of `links.load_passages`, `works.title_rows`,
      `structures.entry_segments`), in one unit of work; a record keeps its id on an update.
    - **Targets.** A ref of a resource is resolved as a link end is (`write_text.WriteRefResolver`): a chunk, a range,
      section or node anchor; a segment without text gets a chunk placed there without text (Decided 61); any other ref
      that has no text is kept as written (`unresolved_ref`), as at load. A passage is its anchor: a ref without text
      is refused (`InputError`), and a second passage of the same range is refused (`DuplicateRecordError`,
      `passage.anchor_id` is unique; MongoDB stores both).
    - **Derived fields are computed on read, not stored**: `expandedRefs` / `expanded_refs` / `ref_list`, webpage
      `whitelisted`, website `num_webpages` (counted when asked for). **`webpage.website_id` is derived and stored**:
      set by the loader's `SiteMatcher` at every page save, matched again for the pages of a website's domains when a
      website is saved or deleted (`write_resources.rematch_webpages`), and checked against its derivation by
      `write_resources.webpage_website_differences`.
    - **Unique keys answer as the classes mean them to**: a second webpage of a URL, a second manuscript of a slug, a
      second page of a manuscript with the same `page_id` raise `DuplicateRecordError` (MongoDB: the unique index on
      manuscript pages raises pymongo's `DuplicateKeyError`, because the class's own check queries a field that does
      not exist). A URL longer than 1,000 characters is a webpage like any other (no `webpages_long_urls`).
    - **An index delete**: the targets of webpages, manuscript pages, media and guides into the work keep their ref as
      written (`unresolved_ref`), so the resource stays, as on MongoDB (which has no cascade for them), and so do the
      loaded copies of the notes' targets (notes are still read and written in MongoDB); the passages anchored in
      the work are deleted with it (a passage cannot outlive its anchor; MongoDB keeps a passage whose `full_ref` no
      longer parses); a lexicon whose dictionary node is in the work stays without its work, its entries without
      chunks (what a load gives a lexicon whose index is missing); a term whose `ref` points into the work loses
      it. `write_library.delete_work` still refuses when anything else points into the work. An index rename needs
      nothing: targets,
      passages and dictionary entries point at chunks, anchors and nodes (MongoDB cascades into manuscript pages only;
      its webpages, media, guides and passages keep the old title).
    - **Manuscript pages point at their manuscript by id**: a slug change needs no cascade; a manuscript delete deletes
      its pages (the model's cascade, run through the model).
    - **Media.** `Media.save` cannot store a record of the shape the library holds on either backend (`_normalize`
      passes the list of refs to `Ref()`); the storage step is written and tested on its own.
    - **Lexicon entries: the position replaces `rid`, `prev_hw` and `next_hw`.** A new entry of a dictionary read as a
      text (a lexicon with a dictionary node) is placed right after the entry its `prev_hw` names, else right before
      the one its `next_hw` names, else at the end; the entries after it move one position on (their chunks keep
      their ids) and the node's ordinals are renumbered. The neighbours served for every entry are the entries at the
      positions next to it, so they are right after an insert, a delete or a rename without anybody rewriting them.
      `rid` is not stored, so on Postgres the entry classes that require it accept an entry without one. A headword
      change keeps the entry's chunks. The number of chunks follows `len(as_strings())` (Decided 25). Deleting an
      entry whose chunks a link or a resource names is refused (`InputError`). An entry needs its lexicon (foreign
      key; MongoDB stores an entry naming any lexicon), and a deleted lexicon takes its entries with it (MongoDB
      leaves them); a lexicon a dictionary node names cannot be deleted.
    - **Where a term lives decides what a save writes** (section 2): a term with a scheme, or one a category, a node
      or a collective title names, is a TERM (titles, scheme, the anchor of its `ref`); a term without either is a
      TERM_TRANSLATION (its `ref` is not kept); a term whose name is a section name, without a scheme, is that
      SECTION_NAME row (English name, Hebrew primary title; other titles are not kept, as at load). A save moves the
      term when its role changes: a category, node or collective title that starts to name a term translation makes
      it a TERM (`write_terms.ensure_term`, also from every index save), and a TERM left without scheme and without
      anything naming it becomes a term translation. A scheme a term names is created when it has no record (the
      loader's `term_scheme_created`). `order`, `category`, `description`, `good_to_promote` are not stored
      (Decided 35, 48), nor are title keys other than `text`, `lang`, `primary` and `presentation` (as at load).
    - **Renames follow by key.** Categories, nodes and works point at a term by id, so a renamed term renames every
      category path, shared node title and collective title that uses it, and the cached index records and the table
      of contents are rebuilt after the commit (MongoDB has no cascade for a term's name: the records keep the old
      name and stop finding their term). Terms point at their scheme by id.
    - **Category paths are derived from the tree** (`parent_id` and the category's own name): renaming or moving a
      category moves everything below it at once, and the paths of the indexes below it. The MongoDB cascades that
      rewrite the paths of sub-categories and indexes (`process_category_path_change`, the helpers of
      `sefaria/helper/category.py`) then find nothing left to change; the helpers now save the shallowest category
      first, so a parent is in place before its children are saved under the new path. The id map's `category` keys
      (paths, which index saves use to find a work's category) are re-keyed after every category write. A category
      needs its parent (MongoDB stores any path); a second category of the same path is refused also on an update.
    - **Refused where MongoDB leaves a dangling name** (`InputError`): deleting a term a category, node or work
      names; a term scheme that still has terms; a linker term a match template names; a category that still has
      categories or works.
    - **Still not written on Postgres**: `clean_webpages` and `webpages_stats` (they read every webpage with query
      shapes the face does not serve: `UnsupportedQuery`); `dedupe_identical_urls` has nothing to do (a URL is unique).
      Closed by Decided 64.

64. Step 4, the last refusals and the code that went around the model classes (2026-12-04; call sites, cron jobs and
    the mobile exporter in [`reports/direct_mongo_and_jobs.md`](reports/direct_mongo_and_jobs.md)). With this, every
    job of the code base that maintains text-model data runs on Postgres, and no application code reads or writes a
    text-model collection of MongoDB when its domain is served by Postgres.
    - **A job whose whole purpose is to recompute derived data is that data's refresh.**
      `add_num_sources_to_topics` is `write_topics.refresh_all_derived` (TOPIC_STAT of every topic from the links);
      `webpages_stats` writes nothing (a website's `num_webpages` is derived) and counts in the database;
      `remove_old_counts` has nothing to do (a version state is a row of its work).
    - **Bulk writes are one unit of work, and keep derived data right.** `Set.delete(bulk_delete=True)` of the topic
      sets and the jobs that delete links by a query (`update_authors_data`) are the faces' `delete_many`: the rows
      the query finds are deleted without the model's notifications, as on MongoDB, and the counters and pools of the
      ref-topic links' topics are rewritten in the same transaction (MongoDB leaves them as they were). A topic
      deleted in bulk takes its ref-topic links with it (Decided 62). `recalculate_secondary_topic_data` stores its
      result in one unit (`write_topics.replace_secondary_topic_data`): the sheet links replaced, each `order`
      rewritten by id through the loader's `split_order`, new links written as a save writes them, and the derived
      rows of every topic rewritten. MongoDB's job deletes the sheet links one by one (each delete recounts its
      topic) and inserts the new ones raw, which leaves `numSourceSheets` at 0 and the topics out of the `sheets`
      pool until a later link save; on Postgres both are right when the job ends, and the `django_topics` app's own
      `sheets` pool is brought in line with them. A new link whose topic or link type does not exist is skipped and
      recorded (`bulk_link_not_stored`); MongoDB inserts it dangling.
    - **`generate_all_topic_links_from_sheets` never wrote anything**; its refusal was removed.
      `calculate_popular_writings_for_authors` and `update_authors_data` run through the model classes; the page
      ranks still come from MongoDB's `ref_data` (CHUNK_STAT is not filled: open).
    - **`LegacyTextChunk.save` is `TextChunk.save`** for the same ref, version title and direction (the legacy
      language is the direction; a version it creates gets the legacy code as its language).
    - **`migrate_to_complex_structure` changes the work in place.** MongoDB builds a second index, copies the text
      into it section by section, rewrites every ref, deletes the old index and renames the new one. On Postgres the
      index is saved with the new schema and each placement of the old node moves to the node and address its
      section is mapped to (`write_library.parked_text` / `place_parked_text`: the new prefix, as many 1s as the new
      node is deeper, then the rest of the old address; a mapped range of segments is counted from 1), in one unit
      of work. The chunks keep their identity, so versions with all their fields, text, text history, flags, links,
      topic links and resources follow by key; only records that stay in MongoDB (notes, user history, sheets,
      linker spans) have their ref strings rewritten, from each chunk's old ref to its new one (the old structure is
      known to the library under an alias title, in the process only, while those strings are read). Stricter than
      MongoDB: an index with alternative structures is refused (their refs name the old structure; MongoDB leaves
      them unparseable), a mapped range must be segments of one section, a mapping that puts two segments at one
      place is refused, and a node with index offsets is refused. Text no mapping names is removed with its history
      archived by ref (MongoDB does not copy it either).
    - **Raw document rewrites become model writes or are refused.** `modify_many_texts_and_make_report` saves one
      version at a time through the model without notifications (only changed cells are written);
      `LinkerIndexConverter.save_index` with `fast_unsafe_saving` is `Index.save(override_dependencies=True)`;
      the topic-prompt editor's compare-and-set is `write_topics.set_description_if_unchanged` (the link row locked,
      one description row written). `resize_text` is refused (it rewrites a document shape no index has; the
      model-based `change_node_structure` does the change), and so is `make_leaderboard` (server-side JavaScript,
      gone from pymongo 4 as well).
    - **History written outside `History.save`**: a sheet publication is a CHANGE_LOG row and unpublishing deletes
      it; a user merge reassigns CHANGE_LOG and CHUNK_EDITION_HISTORY rows.
    - **Readers of whole collections page or stream.** `LinkSet()` is counted and read in pages of `limit` in link
      id order (the page rank job), and `export_links` streams batches in that order (MongoDB sorts by the first ref
      as a string; the order decides only which numbered file a link is in); `LinkSet()` without a limit stays
      refused. `WebPageSet()` is counted and paged in the statement. The texts export reads the face's version
      documents one work at a time. `clean_webpages` finds its pages on (id, url, title) rows with the model's own
      patterns and deletes them through the model; `webpages_long_urls` does not exist (Decided 63).
      `get_category_category_linkset` is answered by the links' ends and counted without building documents.
    - **Fixed on MongoDB as a side effect**: `texts_history_api` called `len()` on a cursor and raised; it reads a
      list on both backends now.
    - **Mobile offline export** (the exporter of the MobileContentServer repository, run for five books on both
      backends with every MongoDB write blocked): 627 of 630 text files are identical; the differences are decided
      ones except two that no rule names: links whose end is a whole section, daf or book are attached to every
      segment of it (their end is served as a range of segments, which the exporter no longer skips; +36% link
      entries on the sample), and a version MongoDB holds without `versionSource` shows `versionSource: null`. Both
      are open questions in the report.

65. Step 4, read performance round 2 (2026-12-04; measurements in `reports/step5_postgres_vs_mongo.md`). What was
    computed on every read and can be derived once is stored, kept by the write path and checked against its
    derivation; statements that did more than the read needed were reduced. No table of the model changed.
    - **The rendered string of every chunk-edition is stored** (`chunk_edition_html`, migration 0011; 5,124,078
      rows, 3.0 GB): the HTML that `markup.render` gives for its strings with the dibbur hamatchil pair in force. It
      began as the plain-string experiment holding MongoDB's strings; its 169,014 rows that held MongoDB's dash form
      of a dibbur hamatchil were rewritten with the rendering (Decided 50, ruling E), so every row equals the
      rendering. Text reads serve it (a section: 1 statement instead of 5; a whole book: 1 instead of 11–12); the
      setting is `TEXT_RENDERED_CACHE` (default on; `0`: render every string from its pieces on read; it replaces
      `TEXT_PLAIN_STRINGS_EXPERIMENT`). **A chunk-edition without a row is rendered from its pieces on read**, so a
      missing row costs speed, never content; the read joins CHUNK_EDITION to find them, which costs about 0.1 ms
      on a section and 20–30% on a whole book against trusting the table (measured; kept for the guarantee). While a
      parity oracle replaces the renderer, reads render from the pieces. **Kept by:** every text write (the cells
      it writes, in its unit of work); a version that moves to an edition with a different pair (its strings are
      rendered again); the foreign key to CHUNK_EDITION (ON DELETE CASCADE; ON UPDATE CASCADE since migration
      0021, so a row follows a chunk-edition that moves to another edition); the end of a `texts` or `markup` load.
      **Checked by** `manage.py check_rendered_text` (every chunk-edition rendered and compared, 5 minutes for the
      library; `--repair` rewrites what differs or is missing).
    - **Character offsets are stored as they are served.** LINK_END_DETAIL and RESOURCE_TARGET hold offsets into the
      plain text (Decided 46); MongoDB's documents hold offsets into the HTML string, and the read path converted
      each one on every read by rendering the string and parsing it again (80% of the time of a topic page with
      3,000 marked sources). The converted values are stored next to their source (migration 0022):
      `link_end_detail.html_start_offset` / `html_end_offset` (13,725 rows) and `resource_target.html_start_offset`
      / `html_end_offset` / `html_matched_text` (482,625 rows; the text only where it is not `matched_text` itself:
      3,348 rows). A row without them is converted on read as before; offsets the loader could not convert
      (Decided 57) are served as stored, as before. The derivation is the read path's own conversion code, run
      over rows (`text_model/repository/served_offsets.py`). **Kept by:** a link save and a ref-topic link save
      (their own rows); every text write, a removed node's text and a deleted version (the rows that point at a
      chunk whose text changed); a version that moves to another edition (the rows that point into its work); the
      end of a `links`, `ref_topic_links`, `texts` or `markup` load. **Checked by** `manage.py
check_served_offsets` (every row converted again and compared, 4 minutes; `--repair`).
    - **The table of contents reads each work's first section from its stored state** (`work_availability_state`,
      Decided 57), as MongoDB's reads it from the stored version states, instead of one statement over the
      placements of every structure (2 s of every table-of-contents build; a work without a stored row is still
      computed). **This changes one result, towards MongoDB:** the six dictionaries (Jastrow, Klein Dictionary, BDB,
      BDB Aramaic, A Dictionary of the Talmud, Ben Yehuda Dictionary) had no first section in the Postgres table of
      contents (the placement lookup could not build a ref for a dictionary node and returned none); the stored
      state holds the value MongoDB holds (`Jastrow, Preface`, ...). Only the Mobile export's `firstSection` reads
      it.
    - **Statements reduced, same rows:** a single topic (and up to 8) is read with its titles, alternative ids and
      person row in 1 statement instead of 5 (`Topic.init(slug)` is called 12,060 times when the table of contents
      is serialized with authors; all 40,658 topic documents compared equal by both paths); `Topic().load({"slug":
None})` (a link whose topic is gone) reads nothing instead of every topic; the links of a topic are found
      through the topic's two indexes before the link type is applied; the directions of the chunks of a link read
      (`availableLangs`) are read from CHUNK_EDITION alone, and the dictionary placements are asked only for chunks
      without any text row (Decided 25: a dictionary entry's segments have no CHUNK_EDITION rows; asked for every
      chunk, the planner walked all 129,000 dictionary placements on every link read).
    - **Repeats within one request (done later):** the shared code of the old text endpoints asks for the version
      list, the versions with text and the version state several times. A GET of `/api/v3/texts`, `/api/texts`,
      `/api/texts/versions` and `/api/index` reads each once (`addresses.shared_lookups`, opened by the view: nothing
      is kept outside a request, while a write unit is open, or after it ends). A topic page asked for some link
      types reads only the refs of those types.
    - **Not changed, with the reason** (numbers in the report): the rows-per-link cost of link reads (two index
      probes per link and the Python objects built from them; 2.3x MongoDB on a chapter); library boot (the index
      documents are assembled from rows); the rebuilds a write triggers (the same calls on both stores: see the report
      for what each costs on each).

### After the migration

Work that is decided to happen after the migration, as separate steps:

- **Tosefta merge.** At migration the 33 pairs are 66 separate works. The input to the merge is the regenerated Lieberman-to-Vilna mapping ([`reports/tosefta_mapping_regenerated.md`](reports/tosefta_mapping_regenerated.md), [`reports/tosefta_mapping_regenerated.csv`](reports/tosefta_mapping_regenerated.csv); script `scripts/relational_text_model/tosefta_mapping.py`), rebuilt from the original CompareBreaks code run chapter by chapter: 3,566 Lieberman segments, 84.8% one-to-one and 15.2% one-to-range, mean group score 0.91; the chapter numbering differs only in Shabbat (Lieberman 2 = Vilna 2-3). No new entity is needed to hold it: each row is one `LINK` of a dedicated alignment `LINK_TYPE`, with `generated_by` naming the run and `score` its quality, one `LINK_END` at the Lieberman chunk and the other at the Vilna chunk or, for a range, an `ANCHOR`. When the texts are merged, the Vilna numbering can become a second `STRUCTURE` of reference nodes over those ranges.
- **Jerusalem Talmud pages.** All 39 Jerusalem Talmud tractates carry two page structures, `Venice` (Folio addresses, from `39a` etc.) and `Vilna` (Talmud addresses, from `1a`); one also has `Daf Yomi` (measured on the fresh dump). Their leaves are ranges whose boundaries fall inside segments, so adjacent pages share a boundary segment, and the page breaks themselves are inline markers in the Hebrew text (Vilna Pages 9,789; Venice Columns 1,042; Venice Pages 281; Venice Lines 21). At migration the structures become reference nodes with explicit start and end (shared boundaries allowed, section 3) and the markers become `page_break` rows of `STRING_MARKER` (section 4.2). Splitting the strings at page breaks so that pages fall on chunk boundaries is the later step; it remaps whatever points at the affected chunks. Page refs such as `Jerusalem Talmud Berakhot, Venice 2a` do not parse today ([`reports/orm_read_gap_analysis.md`](reports/orm_read_gap_analysis.md)) and are not made to parse by the migration.
- **`user_history` and `user_last_place`:** a separate phase (section 6.3).
- **Other twin indexes:** optional.

### Open decisions

- **Autocomplete scores depend on document order** (Decided 52): `TfidfScorer.train_tokens` (`sefaria/model/autospell.py`) gives a token the idf of the document count at its last occurrence, so the order the library trains its titles in changes scores, not only ties; one parity case (`/api/name/Gen?type=ref`) differs. Options: accept the case as an expected difference, or compute the idf after training (a behaviour change on Mongo as well).

- **Content under a key the schema does not name** (Decided 54; 1 version, 4 strings, English Explanation of Mishnah
  Makhshirin `intro`): not migrated and flagged. MongoDB shows it only in the whole-version JSON download and the bulk
  export. Options: accept the loss (it drafts the Introduction node's text), or ask an editor to delete it in MongoDB.
- **Which split strings were the dash form** (Decided 54): a rendered `<b>dh</b> - body` under a pair with an empty
  close and a dash separator can come from MongoDB's `dh - body` (169,014 strings) or from `<b>dh</b> - body` (1,003
  strings in 17 works, mostly Malbim on Daniel, Yachin on Mishnah Berakhot, Ibn Ezra on Lamentations, Ramban on
  Numbers); the rows do not say which. Today the linker-span re-base decides by the spans themselves, and
  `dh_candidates.source_html` (used to convert link and ref-topic offsets) assumes the dash form; no stored offset
  points at the 1,003 strings, so none is wrong. Options: leave it; leave bold-form strings with a dash pair unsplit
  (they render the same, the dibbur hamatchil column is then empty for them); or record the form per edition and work.

The last earlier one (one dibbur hamatchil form per edition) is closed by the per-book pair (Decided 50).

## 10. Data problems the migration must resolve

Each needs a rule; the proposed rule is in the last column. Counts are from the earlier snapshot unless the row says
fresh dump.

| Problem                                                                                                                                                                                                     | Count                                                                                                                                                           | Proposed rule                                                                                                                                                                                         |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Works with two or more primary versions                                                                                                                                                                     | 659                                                                                                                                                             | Keep as is; `is_primary_edition` is not unique per work                                                                                                                                               |
| Works with no primary version                                                                                                                                                                               | 4                                                                                                                                                               | Migrate as is; report for an editor                                                                                                                                                                   |
| Versions whose title is no index title                                                                                                                                                                      | 2 (`Teruma`: empty stub; `On the Account of Creation`: 229 segments identical to the live Philo version)                                                        | Not migrated; they go with their deleted indexes (decided). Ignore test fixtures (`WPChar ...`)                                                                                                       |
| Edition titles that differ only in case, spacing or punctuation; near-duplicate titles                                                                                                                      | 39 keys (46 raw titles); 42 pairs                                                                                                                               | Review CSV; merge only on approval                                                                                                                                                                    |
| Edition groups with conflicting values for one field                                                                                                                                                        | 57 groups                                                                                                                                                       | Review CSV                                                                                                                                                                                            |
| Version order ties broken by Mongo `_id`                                                                                                                                                                    | not counted                                                                                                                                                     | Not conserved; ordered by priority, primary flag, edition title. Ties are listed as expected parity differences                                                                                       |
| Sibling nodes with the same `key`                                                                                                                                                                           | 8                                                                                                                                                               | Suffix the later one and report                                                                                                                                                                       |
| `default_struct` naming a structure that does not exist                                                                                                                                                     | 4                                                                                                                                                               | Null and report                                                                                                                                                                                       |
| `checkFirst` naming no index: Taanit's `en` value "Mishnah Taanit" (the index is "Mishnah Ta'anit"), so the Mishnah-first lookup silently fails today (`sefaria/model/text.py:2625`); 36 of 37 resolve      | 1                                                                                                                                                               | Resolve to the right work and report. **Behaviour fix:** Taanit refs start trying the Mishnah pattern first, like the other 36                                                                        |
| `base_text_titles` entries that are not index titles                                                                                                                                                        | 9                                                                                                                                                               | All 9 are alternative or underscored titles: resolved to the work, written form kept (Decided 51)                                                                                                     |
| `dependence` case variants; `base_text_mapping` null, empty or unknown                                                                                                                                      | 7; 540                                                                                                                                                          | Kept as stored (clients compare case); null or empty is no mapping, the unknown `commentary_increment_base_text_depth` kept (Decided 51)                                                              |
| `includeSections` stored as the string `"true"`                                                                                                                                                             | 44                                                                                                                                                              | Coerce to bool                                                                                                                                                                                        |
| Vestigial attributes on depth-0 alt leaves: `refs`, `addressTypes`, `startingAddress`                                                                                                                       | 12,672; 292; 121                                                                                                                                                | `refs` not migrated; `addressTypes` and `startingAddress` kept verbatim (Decided 54: `contents()` derives `offset` from them)                                                                         |
| Strings where a section belongs (one level above the node's segments)                                                                                                                                       | 39 (Keter Malkhut, one version)                                                                                                                                 | Kept as placements at the address padded with 0; skipped by ref reads (Decided 54)                                                                                                                    |
| Content under a key the schema does not name                                                                                                                                                                | 1 version, 4 strings (English Explanation of Mishnah Makhshirin, `intro`)                                                                                       | Not migrated, reported with its text (Decided 54); visible today only in the whole-version download                                                                                                   |
| Sibling nodes sharing a content key                                                                                                                                                                         | 79 version x node pairs in 7 works                                                                                                                              | One content, placed under the first node and served for all (Decided 54)                                                                                                                              |
| Empty-string items in alt `refs`                                                                                                                                                                            | 77 (29 leaves)                                                                                                                                                  | Drop the row; the next child keeps its own number                                                                                                                                                     |
| Alt entries whose range has no text (local dump)                                                                                                                                                            | 233 refs in 37 works                                                                                                                                            | Stored as written (target node and addresses), with no chunk range (Decided 52); 1 start-only item gets the range after its empty segment                                                             |
| Alt refs written in a non-normal spelling (local dump)                                                                                                                                                      | 3,518                                                                                                                                                           | Stored as addresses; served in normal form (Decided 52)                                                                                                                                               |
| `hasErrorMargin` that disagrees with "the composition date is a range"                                                                                                                                      | 20 works                                                                                                                                                        | Stored as is (`WORK.has_error_margin`, Decided 52); reported (info)                                                                                                                                   |
| Alt children that exceed their leaf's range                                                                                                                                                                 | 7 (1 depth 1, 6 depth 2)                                                                                                                                        | Migrate as stored and report                                                                                                                                                                          |
| Klein `prev_hw`/`next_hw` defects                                                                                                                                                                           | 2 entries                                                                                                                                                       | Position from `rid`                                                                                                                                                                                   |
| Ben Yehuda entries with more than one segment; link ends past segment 1 (fresh dump)                                                                                                                        | 2,712; 26,926                                                                                                                                                   | One chunk per segment, `segment_count` stored (decided)                                                                                                                                               |
| Homograph superscripts stripped differently per lexicon (fresh dump)                                                                                                                                        | 3,275 headwords in 5 lexicons                                                                                                                                   | Keep in the slug; strip uniformly when rendering (2 expected output differences)                                                                                                                      |
| Dirty section names (lower case, quoted, `Pararaph`, trailing spaces, `[Chapter`, empty)                                                                                                                    | 15 of 86 distinct strings, 311 levels                                                                                                                           | Migrate verbatim as `SECTION_NAME` rows; cleaning is a separate content change (section 2)                                                                                                            |
| Term `category` read for Torah Portions                                                                                                                                                                     | 1 call site                                                                                                                                                     | Column dropped; the query switches to `scheme = Parasha` in step 4 (same result on the calendar data)                                                                                                 |
| Terms with no structural role                                                                                                                                                                               | 1,933                                                                                                                                                           | `TERM_TRANSLATION`, kept in the client payload                                                                                                                                                        |
| Term `scheme` values without a scheme document, including 3 URLs                                                                                                                                            | 10                                                                                                                                                              | Create the 7 real schemes; null the 3 URLs                                                                                                                                                            |
| `auto` stored as bool, string or int                                                                                                                                                                        | 94,447 non-bool                                                                                                                                                 | Coerce to bool                                                                                                                                                                                        |
| Link type spellings (`""` and `none`; `ein mishpat`; `quotation_auto`, `quotation_auto_tanakh`; `related passage`; `super commentary`)                                                                      | 27 spellings                                                                                                                                                    | Merged to 20 values plus null (section 5, decided); `dibur_hamatchil` and seven small values left for now                                                                                             |
| Links whose end resolves to no segment; self-links                                                                                                                                                          | 1,802; 1,932                                                                                                                                                    | Migrate self-links; skip unresolvable ends and report                                                                                                                                                 |
| Mongo ids in API output (notes, global notifications, versions, ref-topic links)                                                                                                                            | every row                                                                                                                                                       | Carry as `public_id` and serve it as before; generate ObjectIds for new rows                                                                                                                          |
| Link `_id` in API output                                                                                                                                                                                    | every link                                                                                                                                                      | Serve the integer `link_id`; parity tests ignore `_id` on links                                                                                                                                       |
| Link `anchorText`                                                                                                                                                                                           | 469 non-empty                                                                                                                                                   | Not migrated                                                                                                                                                                                          |
| Endpoints served only from `django_cache` (`/api/counts/links/<cat1>/<cat2>`, `/api/links/bare/<book>/<cat>`, `/api/texts/version-status/tree/`)                                                            | 3                                                                                                                                                               | Unchanged; whatever fills the cache reads Postgres                                                                                                                                                    |
| Strings whose markup does not round-trip                                                                                                                                                                    | 1,290 of 5,127,247 (0.0252%, markup census)                                                                                                                     | Keep `raw_html`                                                                                                                                                                                       |
| Bold-start commentary segments that do not fit their edition's separator, or have markup inside the bold                                                                                                    | 345,757 to 362,372 (22.3% to 23.4%)                                                                                                                             | Not split; `dibbur_hamatchil` null, bold stays a style                                                                                                                                                |
| End-footnote markers with no body (`sup class="endFootnote"`, all in "Tanakh: The Holy Scriptures, published by JPS", 39 books)                                                                             | 1,920                                                                                                                                                           | Migrate as footnotes with null body and the class in `html_attrs_raw`. Suggested content clean-up: give them bodies (the JPS notes) or convert them to ordinary footnote markers, then drop the class |
| Markup that means nothing today (content clean-up after the migration, not part of it: removing markup shifts linker span offsets, so each touched string needs its offsets rewritten or the linker re-run) | about 25,500 occurrences: bare `<span>` 11,673, `font1` 11,844, `H`/`R`/`N` 877, `grey` 762, `rtl` 252, `underline` 81, `glossary_item`, `versenum`, `class=""` | Migrate byte-identical; clean up later. Keep `mam-*` (ketiv/qere and setumah/petuchah content) and `instruction`                                                                                      |
| Footnote body without marker; marker without body                                                                                                                                                           | 2,629; 2,252                                                                                                                                                    | Null label or null body                                                                                                                                                                               |
| `license` value `PD`                                                                                                                                                                                        | 140                                                                                                                                                             | Migrate verbatim; it appears in API output                                                                                                                                                            |
| Stale `vstate` documents; marked-up chunks for missing versions                                                                                                                                             | 99; 10,903                                                                                                                                                      | Not migrated                                                                                                                                                                                          |
| Lexicon whose `index_title` points at another work                                                                                                                                                          | 1                                                                                                                                                               | Report; migrate as stored                                                                                                                                                                             |
| Notes with a boolean `ref`                                                                                                                                                                                  | 6                                                                                                                                                               | `unresolved_ref`, reported                                                                                                                                                                            |
| Ref-topic links whose ref does not parse (fresh dump)                                                                                                                                                       | 72 links, 21 distinct refs (all `Tanna DeBei Eliyahu Zuta, Seder Eliyahu Zuta ...`)                                                                             | `unresolved_ref`, reported, as for notes                                                                                                                                                              |
| Topic links whose `toTopic` or `fromTopic` is not a topic (fresh dump)                                                                                                                                      | 332 links (10 slugs); 60 links                                                                                                                                  | Map through `_old_slug` alt ids where one matches; otherwise migrate with the end null and report                                                                                                     |
| `unambiguousToTopic` that is not a topic (fresh dump)                                                                                                                                                       | 8,492 links (13 slugs; 4 links match an `_old_slug`)                                                                                                            | Map through `_old_slug`; otherwise null and report                                                                                                                                                    |
| Stale ref-topic link offsets (the string was edited after linking; slice matches neither raw nor plain text)                                                                                                | about 15% (92 of a 600-link sample of 514,761)                                                                                                                  | Convert to plain-text offsets where convertible, migrate as they are, flag in the migration report (decided)                                                                                          |
| `categoryDescription` on topics that are not top-level (the code deletes it for those)                                                                                                                      | 2 of 17                                                                                                                                                         | Null and report                                                                                                                                                                                       |
| Media start and end times stored as strings                                                                                                                                                                 | all media targets                                                                                                                                               | Cast to numeric                                                                                                                                                                                       |
| Topic title key misspelled `transliteratoin` (fresh dump)                                                                                                                                                   | 1                                                                                                                                                               | Read as `transliteration` (`is_transliteration`)                                                                                                                                                      |
| Topic property with `data_source` instead of `dataSource`; data source with a plain-string `displayName` (fresh dump)                                                                                       | 111; 1                                                                                                                                                          | Normalise                                                                                                                                                                                             |
| Topic link type with stray `fromTopic`/`toTopic` lists (`relationship-of`, fresh dump)                                                                                                                      | 1                                                                                                                                                               | Not migrated; report                                                                                                                                                                                  |

Where a value appears in API output, the proposed rule is to migrate it verbatim so the parity tests stay meaningful, and clean it up separately.
