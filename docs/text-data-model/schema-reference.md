# Text data model: schema reference

The Postgres schema built from [`complete-model.md`](complete-model.md) (the approved design, the single source of
truth for names). This document is the reference for the authors of the Mongo-to-Postgres loaders: what exists, with
which types and rules, what the design left open and what was chosen, which rules are not enforced by the database,
and the order in which tables can be loaded.

The per-table section ([section 12](#12-tables)) is generated from the built database's catalog, so it shows the
real column types, nullability, defaults, keys, constraints, indexes and triggers. Everything else is written by hand.

## 1. Where it lives and how to build it

| What                                    | Where                                                                                                                       |
| --------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Django app (managed models, migrations) | `text_model/`                                                                                                               |
| Models, by domain                       | `text_model/models/works.py`, `structures.py`, `text.py`, `links.py`, `resources.py`, `topics.py`, `derived.py`, `later.py` |
| Database alias and wiring               | `text_model/db_settings.py`, called from `sefaria/settings.py` right after the local settings are imported                  |
| Router                                  | `text_model/router.py`                                                                                                      |
| Tests                                   | `text_model/tests/` (`schema_test.py`, `constraints_test.py`, `db_settings_test.py`)                                        |

Build from scratch (local Postgres 14, current OS user, default socket):

```bash
dropdb --if-exists sefaria_text_model && createdb sefaria_text_model
./venv/bin/python manage.py migrate text_model --database=text_model
./venv/bin/python -m pytest text_model/tests -q
```

To build the main model without the later-phase tables: `migrate text_model 0004_derived_tables --database=text_model`.

### Migrations and table count

| Migration                                                        | Tables created     | Contents                                                                                                                                                                            |
| ---------------------------------------------------------------- | ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `django_topics` 0001-0013 (run into this database by the router) | 5                  | The existing tables `django_topics_topic`, `_topicpool`, `_topic_pools`, `_topicoftheday`, `_seasonaltopic`: TOPIC, TOPIC_POOL, TOPIC_POOL_MEMBER, TOPIC_OF_THE_DAY, SEASONAL_TOPIC |
| `text_model` 0001_sql_functions                                  | 0                  | SQL functions: public-id generator, subtype-kind check, linker-term checks                                                                                                          |
| `text_model` 0002_extend_django_topics_in_place                  | 0 (4 altered)      | Integer `topic_id` key on `django_topics_topic`, the referencing tables switched to it, the new TOPIC columns                                                                       |
| `text_model` 0003_main_model                                     | 57                 | Domains 1-6 (every green and yellow table, and the default-border paper tables); triggers; TOPIC -> ANCHOR foreign key                                                              |
| `text_model` 0004_derived_tables                                 | 3                  | TEXT_AVAILABILITY, CHUNK_STAT, TOPIC_STAT (grey); drops Django's extra `_like` indexes                                                                                              |
| `text_model` 0005_later_phase                                    | 6 (+16 partitions) | CALENDAR_ENTRY, USER_HISTORY (hash-partitioned), USER_LAST_PLACE, GLOBAL_NOTIFICATION, WORD_FORM, WORD_FORM_LOOKUP (blue)                                                           |

71 tables in all (TOPIC_EXTERNAL_LINK and TOPIC_LINK_TYPE_SCOPE became jsonb columns, 2026-11-26), one per entity drawn in the 11 diagrams (the tests parse the diagrams and check every one).

### Environment variables

| Variable                                            | Default                                          | Meaning                                                       |
| --------------------------------------------------- | ------------------------------------------------ | ------------------------------------------------------------- |
| `TEXT_MODEL_DB_ENABLED`                             | on, except off when `CI_RUN` or `COOLIFY` is set | Adds the alias, app and router (`1/true/yes` or `0/false/no`) |
| `TEXT_MODEL_DB_NAME`                                | `sefaria_text_model`                             | Database name                                                 |
| `TEXT_MODEL_DB_USER`, `_PASSWORD`, `_HOST`, `_PORT` | empty (socket, OS user)                          | Connection                                                    |
| `TEXT_MODEL_TEST_DB_NAME`                           | `test_<name>`                                    | Name Django uses if a test asks for all databases             |

## 2. Database wiring

`DATABASES` and `INSTALLED_APPS` are defined in `sefaria/settings.py` and the gitignored `sefaria/local_settings.py`
(`DATABASES` only in the latter), which `settings.py` star-imports. The least invasive hook is one call in
`settings.py` immediately after that import, so `local_settings.py` (a symlink into another checkout here) needs no
change:

```python
from text_model.db_settings import add_text_model_database

DATABASES, INSTALLED_APPS, DATABASE_ROUTERS = add_text_model_database(DATABASES, INSTALLED_APPS, DATABASE_ROUTERS)
```

It adds the `text_model` alias (unless local settings already define one, which then wins), appends the app and
`text_model.router.TextModelRouter`. The router:

- sends reads and writes of `text_model` models to the `text_model` alias;
- allows `text_model` migrations only on the `text_model` alias. On any other database, including the local SQLite
  default, Django records the five migrations as applied but runs no DDL (checked against a throwaway in-memory SQLite
  database: no text model table is created, and `django_topics_topic` keeps its three columns);
- also allows the `django_topics` migrations on the `text_model` alias (see below), and nothing else there.

It is off under `CI_RUN` and `COOLIFY` because several existing tests declare `databases = "__all__"`; with the alias
present, pytest-django would try to create and migrate a `test_sefaria_text_model` database, which CI does not
provision. Locally such tests do create that test database (Postgres is available), which is harmless.

### The django_topics tables

The design extends `django_topics_topic` in place (complete-model.md section 6.2, Decided item 30) instead of creating a second topic
table. That app lives in the default database, which is SQLite locally, and the text model's foreign keys to TOPIC
must point into the same Postgres database. The local build therefore gives the `text_model` database its own copy of
the django_topics tables: the router lets the `django_topics` migrations run there (they are dependencies of
`text_model` 0002, so `migrate text_model` runs them first), and 0002 then extends that copy exactly as it would
extend production's tables. The `text_model` app declares the five tables as unmanaged models (`Topic`, `TopicPool`,
`TopicPoolMember`, `TopicOfTheDay`, `SeasonalTopic` in `text_model/models/topics.py`) so the loaders and the ORM can
use them with the new columns. The `django_topics` app's own models still describe the unconverted tables (slug
primary key); never use them against the `text_model` database.

**Integer key (Decided 30).** `django_topics_topic` gets `topic_id integer GENERATED BY DEFAULT AS IDENTITY`, which
becomes its primary key; `slug` stays `varchar(255) NOT NULL` with a unique constraint (and Django's existing
`varchar_pattern_ops` index). The three tables that referenced the slug switch to the integer:
`django_topics_topic_pools.topic_id`, `django_topics_topicoftheday.topic_id`, `django_topics_seasonaltopic.topic_id`
and `.secondary_topic_id` keep their column names, are filled by looking the slug up, and keep their unique
constraints (`(topic_id, topicpool_id)`, `(topic_id, start_date, lang)` twice), now over the integer. The statements
find Django's generated constraint names at run time and fail if any row names a slug that is not a topic, so the
same SQL is safe on populated tables. All new columns of TOPIC are added in 0002; the foreign key from
`parasha_anchor_id` to ANCHOR is added in 0003, once ANCHOR exists.

**What differs in production**, where everything is one Postgres database:

- The django_topics tables already exist there with data, in the database the text model will live in. If the
  `text_model` alias points at that same database, `django_topics` migrations are already recorded in its
  `django_migrations`, so nothing re-runs, and 0002 converts the real tables in place.
- The `django_topics` app's code must switch to `topic_id` in the same release: `Topic` with
  `topic_id = AutoField(primary_key=True)` and `slug` unique, the admin, and the `Topic._pre_save` mirror (which the
  design removes). The natural home for 0002's SQL then becomes a `django_topics` migration (state change plus this
  SQL through `SeparateDatabaseAndState`); `text_model` would only depend on it.
- Production may not need a separate alias at all; pointing `text_model` at the default database (or routing to
  `default`) works with the same router logic.
- Locally the copied tables start empty. Production data (pools, topic of the day, seasonal topics) exists only in
  production's Postgres; locally the topics loader must fill them from wherever the local data is (the SQLite default
  database holds a local copy keyed by slug).

## 3. Type and naming conventions

- Table names are the diagram names lower-cased (`CHUNK_EDITION` -> `chunk_edition`); column names are exactly the
  diagram names. The five existing tables keep their `django_topics_*` names.
- `string` and `text` -> `text`. Existing `django_topics_*` columns keep their `varchar(255)` / `varchar(2)` types.
- `int` -> `integer`; `bigint` -> `bigint`. Single-column integer keys are `GENERATED BY DEFAULT AS IDENTITY`, so a
  loader can insert explicit ids (and then must reset the sequence, section 11).
- `numeric` -> unconstrained `numeric` (custom `NumericField`; Django's DecimalField always adds a precision).
- `timestamp` -> `timestamp with time zone`; `date` -> `date`; `int8range` -> `int8range`.
- `int_array` -> `integer[]`; `string_array` -> `text[]`; `jsonb` -> `jsonb`.
- Foreign keys are Django's: `DEFERRABLE INITIALLY DEFERRED`, `ON DELETE NO ACTION` at the database level (the
  models' `on_delete` values act only in the ORM). Every foreign key column has an index unless it leads the primary
  key or a unique constraint.
- Constraint and index names: hand-named for checks and uniques (`<table>_<rule>`); Django's generated names for
  foreign keys and their indexes.
- Column comments from the diagrams are stored as Postgres comments (`\d+ <table>` shows them); subtype tables and
  tables with a chosen key carry a table comment.
- `public_id` (EDITION_WORK, NOTE, REF_TOPIC_LINK, GLOBAL_NOTIFICATION): `text NOT NULL`, unique, default
  `text_model_new_object_id()`, a 24-hex value of the ObjectId shape (8 hex of epoch seconds, then 16 random hex) that
  sorts by creation time. Loaders pass the Mongo ObjectId string; new rows omit the column.

### Nullability (chosen; the diagrams do not mark it)

`NOT NULL` is used only for: primary keys; foreign keys to the owning or required parent (for example
`node.structure_id`, `placement.*_id`, `chunk.work_id`, `link_end.link_id`, `resource_target.external_resource_id`,
`string_style.string_id`, `ref_topic_link.topic_id` and `topic_link_type_id`); identifying columns (names, titles,
slugs, `language` of titles and editions, kind and type discriminators, `term_slugs`); the markup offsets and order
(`char_start`, `char_end`, `position`, `depth`); `placement.address_numbers` and `ordinal`; `chunk_edition.string_ids`;
`string.plain_text`; history and log times and operations; `public_id`. Everything else is nullable, so the loaders
can keep "absent in Mongo" apart from a value where the API output depends on it.

Booleans that the model introduces as definite flags are `NOT NULL DEFAULT false`: `structure.is_canonical`,
`node.is_default`, `node.is_segment_level_dibbur_hamatchil`, `reference_node.has_base_section_list`,
`section_name.is_in_client_terms`, `title.is_primary`, `edition_work.is_primary_edition`, `edition_work.is_locked`,
`link.is_auto_generated`, `link.is_inline_citation`, `string_style.is_unclosed`, `note.is_public`,
`topic_title.is_primary`, `topic_title.is_transliteration`, `topic_title.is_from_term`. All other booleans are
nullable (they mirror optional Mongo fields).

## 4. Constraints the design states, and how they are enforced

| Rule in complete-model.md                                                                                                              | Enforcement                                                                                                                                                                                                                                                                                                                                                                            |
| -------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| TITLE: exactly one owner (work, node, term, category, linker term)                                                                     | CHECK `title_exactly_one_owner`                                                                                                                                                                                                                                                                                                                                                        |
| MATCH_TEMPLATE: exactly one owner (node, category, passage)                                                                            | CHECK `match_template_exactly_one_owner`                                                                                                                                                                                                                                                                                                                                               |
| MATCH_TEMPLATE.term_slugs "checked by trigger against LINKER_TERM"                                                                     | Deferred constraint triggers `match_template_term_slugs_check` (every element is a slug) and `linker_term_in_use_check` (a used slug cannot be deleted or renamed)                                                                                                                                                                                                                     |
| LINK_END: exactly one of chunk_id / anchor_id                                                                                          | CHECK `link_end_exactly_one_target`                                                                                                                                                                                                                                                                                                                                                    |
| LINK_END.position 0 or 1, keeps today's order                                                                                          | CHECK `link_end_position_check`; UNIQUE `(link_id, position)`                                                                                                                                                                                                                                                                                                                          |
| LINK: "a unique key over the link's two ordered targets"                                                                               | Deferred constraint trigger `link_end_unique_targets` (sorted pair of `c<chunk_id>`/`a<anchor_id>` keys; self-links allowed); set-based check `SELECT * FROM text_model_duplicate_links()`                                                                                                                                                                                             |
| RESOURCE_TARGET: exactly one of chunk, anchor, sheet or unresolved_ref                                                                 | CHECK `resource_target_exactly_one_target`; `sheet_node_number` only with `sheet_id`: CHECK `resource_target_sheet_node_needs_sheet`                                                                                                                                                                                                                                                   |
| RESOURCE_TARGET.resource_kind: the `kind` of its EXTERNAL_RESOURCE (a copy, 0025)                                                      | Deferred constraint triggers, from both sides: `resource_target_kind_check` and `external_resource_kind_in_use_check`                                                                                                                                                                                                                                                                  |
| ANCHOR: either start/end/interval or node_id                                                                                           | CHECK `anchor_range_or_node` (all three range columns together, or `node_id` alone)                                                                                                                                                                                                                                                                                                    |
| ANCHOR.kind range, section, node                                                                                                       | CHECK `anchor_kind_check`; `kind = 'node'` exactly when `node_id` is set: CHECK `anchor_kind_node_iff_node_id` (inferred)                                                                                                                                                                                                                                                              |
| ANCHOR.ordinal_range (int8range)                                                                                                       | GiST index `anchor_ordinal_range_gist`                                                                                                                                                                                                                                                                                                                                                 |
| REFERENCE_NODE: a target node; written addresses both or neither; resolved chunk range both or neither                                 | `target_node_id` NOT NULL; CHECK `reference_node_address_pair` (same length, at least 1); CHECK `reference_node_chunk_range_both_or_neither` (both ends since the start-only ruling of 2026-11-26; neither when the range has no text, Decided 52)                                                                                                                                     |
| EDITION_WORK: dibbur hamatchil override set as a pair                                                                                  | CHECK `edition_work_dh_pair_both_or_neither` (per-book pair, owner ruling of 2026-11-26)                                                                                                                                                                                                                                                                                               |
| STRING_MARKER: citation target, at most one                                                                                            | CHECK `string_marker_at_most_one_target`; targets only on `kind = 'citation'`: CHECK `string_marker_target_only_for_citation` (inferred from "citation target")                                                                                                                                                                                                                        |
| STRING_MARKER.kind commentator, page_break, citation                                                                                   | CHECK `string_marker_kind_check`                                                                                                                                                                                                                                                                                                                                                       |
| STRING_STYLE.char_end equals char_start for line_break and image                                                                       | CHECK `string_style_point_styles_check`                                                                                                                                                                                                                                                                                                                                                |
| STRING_FOOTNOTE: body or marker may be missing ("the missing side is null")                                                            | CHECK `string_footnote_marker_or_body` (not both missing); `STRING                                                                                                                                                                                                                                                                                                                     |     | --o | STRING_FOOTNOTE : is body of`: `body_string_id` UNIQUE |
| LEXICON_ENTRY.first_chunk_id unique; ref_headword unique per lexicon; both, and segment_count, null when there is no chunk             | UNIQUE `first_chunk_id`; UNIQUE `lexicon_entry_ref_headword_key (lexicon_id, ref_headword)`; CHECK `lexicon_entry_chunk_iff_ref_headword_and_count`; CHECK `segment_count >= 1`                                                                                                                                                                                                        |
| NODE.node_key unique among siblings                                                                                                    | Partial UNIQUE indexes `node_key_unique_among_siblings (parent_id, node_key) WHERE parent_id IS NOT NULL` and `node_key_unique_among_roots (structure_id, node_key) WHERE parent_id IS NULL` (Postgres 14 has no `NULLS NOT DISTINCT`)                                                                                                                                                 |
| NODE.kind, NODE.referenceability, STRUCTURE.kind                                                                                       | CHECKs `node_kind_check`, `node_referenceability_check` (`'true'`, `'false'`, `'optional'`, as text), `structure_kind_check`                                                                                                                                                                                                                                                           |
| "is a" subtypes of NODE, EXTERNAL_RESOURCE, TOPIC                                                                                      | Deferred constraint triggers `<table>_kind_check` (function `text_model_check_subtype_kind`): a SCHEMA_NODE / JAGGED_ARRAY_NODE / DERIVED_JAGGED_ARRAY_NODE / REFERENCE_NODE / DICTIONARY_NODE row needs `node.kind` schema / jagged_array / derived / reference / dictionary; WEBPAGE etc. need the matching `external_resource.kind`; PERSON_TOPIC needs `subclass` person or author |
| NODE_LEVEL: "a jagged-array or derived node"; level 0 is the outermost                                                                 | Trigger `node_level_kind_check`; CHECK `level >= 0`                                                                                                                                                                                                                                                                                                                                    |
| CHUNK_EDITION_HISTORY: the current text is the row whose valid_to is empty                                                             | Partial UNIQUE `chunk_edition_history_one_current (chunk_id, edition_id) WHERE valid_to IS NULL`                                                                                                                                                                                                                                                                                       |
| CHUNK_EDITION_HISTORY.operation add, edit or revert; CHANGE_LOG.operation add, edit or delete                                          | CHECKs                                                                                                                                                                                                                                                                                                                                                                                 |
| EDITION: title "unique with language"                                                                                                  | Not enforced: the owner's edition decisions keep some same-titled groups as separate editions (open decision 1, section 8)                                                                                                                                                                                                                                                             |
| EDITION.direction rtl or ltr                                                                                                           | CHECK                                                                                                                                                                                                                                                                                                                                                                                  |
| public_id unique, not null (Decided 22)                                                                                                | UNIQUE and NOT NULL on the four tables, with the generator default                                                                                                                                                                                                                                                                                                                     |
| WEBPAGE.url unique                                                                                                                     | UNIQUE index on `md5(url)` (`webpage_url_key`): URLs reach 23,400 bytes (`webpages_long_urls`, measured read-only on the local Mongo: 12,670 of 20,007 are over 2,000 bytes), past the btree entry limit                                                                                                                                                                               |
| WEBPAGE.type article or null                                                                                                           | CHECK                                                                                                                                                                                                                                                                                                                                                                                  |
| MANUSCRIPT_PAGE.page_key unique with manuscript_id                                                                                     | UNIQUE `(manuscript_id, page_key)`                                                                                                                                                                                                                                                                                                                                                     |
| MATCH_TEMPLATE.match_scope alone, any or null; REF_CONTEXT_MUTATION.operation swap or add                                              | CHECKs                                                                                                                                                                                                                                                                                                                                                                                 |
| LINK_END_DETAIL.offset_unit char or word                                                                                               | CHECK                                                                                                                                                                                                                                                                                                                                                                                  |
| EXTERNAL_RESOURCE.kind (6 values)                                                                                                      | CHECK                                                                                                                                                                                                                                                                                                                                                                                  |
| TOPIC.subclass null, person or author                                                                                                  | CHECK `django_topics_topic_subclass_check` (0002)                                                                                                                                                                                                                                                                                                                                      |
| TOPIC_LINK_TYPE.slug and inverse_slug UK; TOPIC_DATA_SOURCE.slug UK; TOPIC slug UK                                                     | UNIQUE constraints                                                                                                                                                                                                                                                                                                                                                                     |
| REF_TOPIC_LINK_DESCRIPTION.review_state reviewed, edited, not reviewed                                                                 | CHECK                                                                                                                                                                                                                                                                                                                                                                                  |
| UK columns: TERM_SCHEME.name, TERM.name, SECTION_NAME.name, WORK.title, LEXICON.name, LINK_TYPE.slug, MANUSCRIPT.slug                  | UNIQUE constraints                                                                                                                                                                                                                                                                                                                                                                     |
| CALENDAR_ENTRY: exactly one target or unresolved_ref; role main, aliyah or haftara                                                     | CHECKs (0005)                                                                                                                                                                                                                                                                                                                                                                          |
| GLOBAL_NOTIFICATION.type index, version or general                                                                                     | CHECK (0005)                                                                                                                                                                                                                                                                                                                                                                           |
| USER_HISTORY: sheet rows have no chunk; end equals start for one segment                                                               | CHECK `user_history_sheet_or_chunk_range` (a sheet, or both chunks) (0005)                                                                                                                                                                                                                                                                                                             |
| USER_HISTORY primary key (user_history_id, user_id), partition key user_id                                                             | `PARTITION BY HASH (user_id)`, 16 partitions (count chosen), composite primary key (0005)                                                                                                                                                                                                                                                                                              |
| USER_LAST_PLACE: primary key (user_id, work_id); index (user_id, read_at descending); composite foreign key (user_id, user_history_id) | Composite PK; index `ulp_user_read_at_idx` (Django limits index names to 30 characters); FK `user_last_place_user_history_fk` (0005)                                                                                                                                                                                                                                                   |
| WORD_FORM.attested_chunk_ids "checked by trigger"                                                                                      | Deferred constraint trigger `word_form_attested_chunk_ids_check` (insert/update side) (0005)                                                                                                                                                                                                                                                                                           |
| Composite keys drawn in the diagrams                                                                                                   | Composite primary keys on WORK_AUTHOR, WORK_BASE_TEXT, NODE_LEVEL, EDITION_WORK, CHUNK_EDITION, TOPIC_ALT_ID, REF_TOPIC_LINK_DESCRIPTION, TEXT_AVAILABILITY, USER_HISTORY, USER_LAST_PLACE (Django 6 `CompositePrimaryKey`)                                                                                                                                                            |

`constraints_test.py` inserts violating rows for each of these rules (including the triggers) and checks that a
matching valid row is accepted.

## 5. Constraints not enforced by the database, and why

| Rule                                                                                                                                                                                 | Why not enforced                                                                                                                                                                                                                                                                                                                  |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| At least one primary edition per work (Decided 3)                                                                                                                                    | The data violates it: 4 works have none and migrate as they are (complete-model.md section 10). It is also a cross-row rule needing a deferred trigger on EDITION_WORK. Loaders report it.                                                                                                                                        |
| Chunks placed under a dictionary entry = `segment_count` = `len(as_strings())` (Decided 25)                                                                                          | Needs the Python renderer; the renderer writes both in one transaction.                                                                                                                                                                                                                                                           |
| `CHUNK_EDITION.string_ids` elements exist in STRING                                                                                                                                  | The doc names no trigger; an element-wise check on about 5 million rows (and on every STRING delete, which strings never get since they are immutable) is a step 4 cost decision. Candidate trigger.                                                                                                                              |
| Minimum cardinalities drawn `                                                                                                                                                        |                                                                                                                                                                                                                                                                                                                                   | --  | {` (a LINK has ends, an EXTERNAL_RESOURCE has targets, a JAGGED_ARRAY_NODE has levels) | Cross-row "at least one" rules need deferred triggers on both tables; the loaders create them together. Number of NODE_LEVEL rows = `depth` (or `additional_depth`) likewise. |
| LINK uniqueness under concurrency                                                                                                                                                    | The trigger cannot see another transaction's uncommitted link, so two concurrent inserts of the same pair can both commit. A true unique index needs the sorted pair stored on LINK (not in the diagram). Acceptable for the migration; step 4 or the write path should decide.                                                   |
| "Precise link" rule (reject a link when a more specific one exists)                                                                                                                  | The doc keeps it in application code (complete-model.md section 5).                                                                                                                                                                                                                                                               |
| ANCHOR.ordinal_range agrees with the placements of start_chunk_id and end_chunk_id; anchors and placements agree with their structure (`placement.structure_id = node.structure_id`) | Derived consistency across tables; the loaders compute them. Candidate trigger if writes ever bypass the ORM.                                                                                                                                                                                                                     |
| Subtype kind when the base row's kind changes later                                                                                                                                  | The triggers check the subtype row on insert/update only; changing `node.kind`, `external_resource.kind` or `topic.subclass` afterwards is not re-checked.                                                                                                                                                                        |
| WORD_FORM.attested_chunk_ids on CHUNK delete                                                                                                                                         | Checking deletes needs a GIN index on the array (step 4); only inserts and updates of WORD_FORM are checked.                                                                                                                                                                                                                      |
| REF_CONTEXT_MUTATION.input_terms / output_terms against LINKER_TERM                                                                                                                  | The doc calls for a trigger only on MATCH_TEMPLATE.                                                                                                                                                                                                                                                                               |
| `user_id`, `owner_user_id`, `sheet_id` (CHUNK_EDITION_HISTORY, CHANGE_LOG, NOTE, RESOURCE_TARGET, USER_HISTORY, USER_LAST_PLACE)                                                     | Users live in the Django auth database, sheets in Mongo: no foreign key possible.                                                                                                                                                                                                                                                 |
| CHANGE_LOG.entity_key                                                                                                                                                                | Polymorphic (public_id, row id, or a title on legacy rows).                                                                                                                                                                                                                                                                       |
| CHUNK_EDITION_HISTORY as a child of CHUNK_EDITION                                                                                                                                    | Drawn as a relationship, but history must outlive a deleted chunk-edition and legacy rows may resolve to chunk-editions that no longer exist; it has separate foreign keys to CHUNK and EDITION instead of a composite one. Non-overlapping validity periods per chunk-edition are not enforced (candidate exclusion constraint). |
| `library` / `sheets` pool membership follows the links; TOPIC_STAT counts                                                                                                            | Maintained by application code in the same transaction (complete-model.md section 6.2).                                                                                                                                                                                                                                           |
| `category_description_*` only on top-level topics; ref-topic link offsets inside `plain_text`; markup offsets inside `plain_text`                                                    | Application rules; not stated as schema constraints.                                                                                                                                                                                                                                                                              |
| Topic link endpoints allowed by TOPIC_LINK_TYPE.scope (jsonb of slugs, not foreign keys)                                                                                             | Application validation (`TopicLinkType` code).                                                                                                                                                                                                                                                                                    |
| At most one canonical structure per work (`is_canonical`), one primary title per owner and language                                                                                  | Implied by the prose, not stated; candidates.                                                                                                                                                                                                                                                                                     |

## 6. Where the doc was silent or ambiguous, and what was chosen

- **Tables with no key in the diagram.** REF_CONTEXT_MUTATION: primary key `(node_id, position)`. ADDRESS_ALIAS:
  `(work_id, old_address)` (one new address per old address of a work). WORD_FORM_LOOKUP:
  `(word_form_id, lexicon_entry_id)`.
- **Types, nullability and boolean defaults:** section 3.
- **REFERENCE_NODE.target_structure_id** is nullable (implied by `target_node_id` when that is set).
- **ANCHOR.structure_id** is `NOT NULL` for node anchors too; `kind = 'node'` exactly when `node_id` is set.
- **NODE_LEVEL.address_type and section_name_id** are `NOT NULL` ("each level points at one row").
- **STRING_MARKER targets** are allowed only on citation markers.
- **STRING_STYLE.style has no CHECK**: the doc wants new classes to arrive without code change and a class to be
  promoted "by a mapping change alone" (complete-model.md section 4.2), so the value set is left open.
- **LEXICON_ENTRY**: `segment_count >= 1`; chunk, `ref_headword` and `segment_count` are set together or not at all.
- **USER_HISTORY**: 16 hash partitions (the count is not in the doc); ids from a sequence
  (`user_history_user_history_id_seq`), since Postgres 14 does not allow identity columns on partitioned tables.
- **Derived tables** are plain tables with a table comment saying step 4 decides table vs materialized view.
- **LINK.found_in_edition_id** and the other provenance links: plain foreign keys, `ON DELETE NO ACTION` in the
  database like every other foreign key; deleting an edition with links found in it must clear them first.
- **Index names** for the one doc-named index: `ulp_user_read_at_idx` (Django's 30-character limit).
- **Django `_like` indexes**: Django adds a `text_pattern_ops` index next to unique text columns. Uniques are declared
  as constraints to avoid them; the two text primary keys (LINKER_TERM.slug, TERM_TRANSLATION.name) get them anyway
  and 0004 drops them. The existing `django_topics` `_like` indexes are left as they are.

## 7. Conflicts in complete-model.md

Precedence applied: Decided list, then diagram, then prose. Each conflict and the choice:

1. **TOPIC_POOL.pool_id and TOPIC_POOL_MEMBER (topic_id, pool_id) primary key** (diagram) vs "columns that already
   exist in `django_topics_*` keep their names" (naming conventions; Decided 44). Decided wins: the pool key stays
   `django_topics_topicpool.id`, the member column stays `topicpool_id`, and the many-to-many table keeps its surrogate
   `id` primary key with `(topic_id, topicpool_id)` unique. The schema tests map these names explicitly.
2. **Decided 39 vs Decided 42 on `mam-*` classes.** Item 39 lists "the `mam_*` family" among semantic styles; item 42
   and the table in complete-model.md section 4.2 say every class other than the five named ones (so `mam-*` too) is a `css_class` row
   with the class kept verbatim. The schema does not constrain `style`, so it holds either; loaders should follow item
   42 (the more specific, later item, which agrees with that table).
3. **TOPIC_LINK from/to.** The diagram draws `TOPIC ||--o{ TOPIC_LINK` (from and to), while complete-model.md section 10 says topic
   links whose end is not a topic migrate "with the end null and report". The diagram's cardinality markers do not
   express nullability consistently (`REF_TOPIC_LINK.unambiguous_topic_id`, set on 45,219 of 788,111 rows, is drawn
   `||--o{` too), so `from_topic_id` and `to_topic_id` are nullable to allow that rule. This departs from
   "diagram wins"; making them `NOT NULL` (and skipping such links) is one `ALTER TABLE` if the owner prefers.
4. **Naming rule 1 (booleans start with `is_`/`has_`)** vs diagram names `PERSON_TOPIC.birth_year_is_approx`,
   `death_year_is_approx`. Diagram names used. (The former `TOPIC_LINK_TYPE.inverse_is_displayed` /
   `inverse_is_group_related` are now `is_inverse_displayed` / `is_inverse_group_related`, by owner ruling, as are
   `USER_HISTORY.is_unsaved` and `TOPIC.is_top_level`; `TERM.legacy_category` was dropped.)
5. **Naming rule 4 (a foreign key is `<full_table_name>_id`)** vs diagram names `parent_id`, `base_work_id`,
   `default_structure_id`, `collective_term_id`, `target_*`, `start_chunk_id`, `end_chunk_id`, `first_chunk_id`,
   `body_string_id`, `found_in_edition_id`, `ref_lookup_first_work_id`, `edition_en_id` and others. Diagram names used.
6. **EDITION key.** The diagram comment says title is "unique with language"; Decided 4 says the exact key is open.
   Implemented as the proposed key, as one named constraint (open decision 1 below).
7. **Status line.** The doc's header still says "draft, awaiting approval ... Nothing below is implemented", although
   it is the approved design; no schema consequence.

## 8. Open decisions: how the schema holds either outcome

1. **Edition key.** The proposal was `UNIQUE (title, language)`. The owner's per-version decisions
   (`reports/edition_identity_decisions.csv`) keep some same-titled groups as separate editions (70 (title, language)
   pairs on the local dump), so the constraint `edition_title_language_key` was removed from the schema (2026-11-25);
   nothing depended on it, since every reference uses `edition_id` and per-work values live on EDITION_WORK. The rule that always holds, one version title and language per work, would
   then need a trigger over EDITION_WORK joined to EDITION (not built).
2. **Start-only alt leaves.** Decided (2026-11-26): the loader computes every end (the chunk before the next child's
   start, the leaf's end for the last one), and the chunk range requires both ends
   (`reference_node_chunk_range_both_or_neither`). Since Decided 52 the range is derived; the entry itself is its
   target node and written addresses.
3. **Dibbur hamatchil separator.** Storage is the decided baseline (`STRING.dibbur_hamatchil`, the per-edition
   `dibbur_hamatchil_close` and `dibbur_hamatchil_separator`, null meaning the library default, with a per-book
   override on `edition_work` since the ruling of 2026-11-26, Loader decision 18). Normalising the text
   (options b and c) changes string contents and the linker spans in Mongo, not the schema: both columns already hold
   any pair, and a library-wide form is simply the default with no edition overrides.

## 9. Candidate performance indexes for step 4

### Indexes chosen in step 4 (versions, text, availability), with measurements

Created by migration `0010_placement_read_indexes` (and declared in `Placement.Meta.indexes`), because the read paths
of the `version`, `text` and `availability` domains query placements by node and address range, and by structure in
reading order. Measured with `psql \timing` on the local database (MacBook, Postgres 14, idle, warm cache: the second
of two identical runs), before and after, on 2026-11-27:

| Query (the statement the face runs)                                                                          |              Before |                                    After |
| ------------------------------------------------------------------------------------------------------------ | ------------------: | ---------------------------------------: |
| Q1 a section in one edition (`Berakhot 2a`, William Davidson English: an edition with 88,679 chunk-editions) |             2.76 ms |                                  0.24 ms |
| Q2 a section in two editions (`Berakhot 2a`, English + Vocalized Aramaic)                                    |             1.82 ms |                                  0.20 ms |
| Q3 a section in all 56 editions of a work (`Genesis 1`; merged text, v3 version list)                        |             3.06 ms |                                  1.16 ms |
| Q4 a section of the 30k-placement node of Kaf HaChayim (5 editions)                                          |             8.44 ms |                                  0.18 ms |
| Q5 which editions have text in a ref (`Mishnah Berurah 1`, 12 editions)                                      |             4.90 ms |                                  2.65 ms |
| Q6 a whole book in one edition, in order (`Genesis`)                                                         |             4.27 ms |                                  2.84 ms |
| Q7 the first section of every work (the table of contents' first-section lookup, 6,606 structures)           |          1,519.6 ms | 367.3 ms (102.6 ms in `EXPLAIN ANALYZE`) |
| Q8 the first segment of one version (`Berakhot`, William Davidson English)                                   | 2.07 ms (cold 23.0) |                       2.14 ms (cold 2.7) |

- `placement (node_id, address_numbers)` (`placement_node_address`, 202 MB): without it the planner either walked the
  whole node through `placement_node_id` and filtered the range, or started from `chunk_edition (edition_id)` and
  probed placements by chunk, which grows with the edition, not with the section (Q1, Q4).
- `placement (structure_id, ordinal)` (`placement_structure_ordinal`, 109 MB): reading order within a structure; Q7
  becomes one index probe per structure (a LATERAL ... ORDER BY ordinal LIMIT 1).
- Dropped (migration `0012_markup_statistics_placement_indexes`, the foreign keys unchanged): the single-column
  foreign-key indexes `placement (node_id)` (62 MB) and `placement (structure_id)` (61 MB), prefixes of the two above.
  Measured on a copy of `placement` (3.6M rows, the same five indexes, `EXPLAIN ANALYZE`, best of 5) with and
  without them, 2026-11-27:

  | Statement                                                        |   With (ms) | Without (ms) | Index used without                         |
  | ---------------------------------------------------------------- | ----------: | -----------: | ------------------------------------------ |
  | texts loader: the placements of a work's nodes (Siddur Ashkenaz) |        0.52 |         0.61 | node, address                              |
  | ref resolver: one node in reading order (32,512 rows)            |       12.25 |        11.93 | node, address                              |
  | refnodes: first / last chunk under a node list (Mishnah Berurah) | 1.94 / 1.88 |  2.00 / 1.87 | node, address                              |
  | foreign-key check of a node delete (no placements / 32,512)      | 0.00 / 0.01 |  0.00 / 0.05 | node, address / seq scan with LIMIT 1      |
  | foreign-key check of a structure delete (no placements / 33,218) | 0.00 / 0.02 |  0.00 / 0.02 | structure, ordinal / seq scan with LIMIT 1 |
  | links check: a structure's ordinal range                         |        3.19 |         3.07 | structure, ordinal                         |
  | refnodes: a structure and a chunk list                           |        0.45 |         0.11 | chunk                                      |
  | availability computed per read (node list)                       |       17.86 |        13.77 | node, address                              |
  | texts loader: delete a work's placements                         |        2.06 |         1.06 | node, address                              |
  | structures loader: delete a node's placements                    |        6.73 |         6.56 | node, address                              |

### Statistics of the markup tables (measured)

`ANALYZE`'s sample put the distinct `string_id` values far below the truth (2026-11-27): `string_style` 183,340
against 1,508,993 (5.44M rows), `string_marker` 48,207 against 129,629 (542,379 rows), `string_footnote` 22.7% against
46.6% of 540,101 rows. Migration `0012` sets `n_distinct` as a fraction of the rows (-0.28, -0.24, -0.47) and
re-analyzes. Reading the markup rows of 4,866 strings (two Talmud tractates, William Davidson English; one statement
each, best of 3):

| Table             |             Before (one list) |           After (one list) | Batches of 1,000 (`MARKUP_BATCH`) |
| ----------------- | ----------------------------: | -------------------------: | --------------------------------: |
| `string_style`    | 2,307.8 ms, parallel seq scan | 25.2 ms, `string_id` index |    about 15 ms (3.0 ms per batch) |
| `string_marker`   |    29.7 ms, parallel seq scan | 29.4 ms, parallel seq scan |     about 2 ms (0.4 ms per batch) |
| `string_footnote` |    31.3 ms, parallel seq scan | 20.2 ms, parallel seq scan |     about 2 ms (0.4 ms per batch) |

The batching in `text_model.repository.text_content` stays: for the two smaller tables the planner still prefers a
sequential scan for a few thousand ids (cost settings for a spinning disk, `random_page_cost` 4); a lower
`random_page_cost` on the server would be the alternative (a server setting, not tried).

### Availability: computed, materialised, or in memory (measured)

`VersionState` needs, per jagged-array node, the number of editions of each direction with text at each placed
address. Three ways were measured (Python, the face's own call, median of 5 warm runs; first run in parentheses):

| Node (placements)                                     | computed per read | materialised view | in process                                                |
| ----------------------------------------------------- | ----------------: | ----------------: | --------------------------------------------------------- |
| Genesis (1,533)                                       |    56.3 ms (88.8) |      1.4 ms (2.0) | load at boot: 6.77 s, 417 MB of Python memory per process |
| Berakhot (2,749)                                      |           17.8 ms |            2.3 ms |                                                           |
| Rashi on Genesis (2,018)                              |           13.5 ms |            2.3 ms |                                                           |
| Mishnah Berurah (17,397)                              |           30.6 ms |           14.0 ms |                                                           |
| Kaf HaChayim on Shulchan Arukh, Orach Chayim (29,980) |           50.0 ms |           17.1 ms |                                                           |
| `VersionState("Genesis")` (whole document)            |             57 ms |            5.7 ms |                                                           |
| next + previous section of `Genesis 1`                |            118 ms |             13 ms |                                                           |

Chosen: `text_availability_node` (a materialised view in migration `0009`, a table maintained per work since
migration `0019`, complete-model.md Decided 59): one row per jagged-array node with its
placed addresses (`int[][]`, address order) and the number of `ltr` and `rtl` editions with a chunk-edition at each.
24,158 rows, 24 MB; `REFRESH MATERIALIZED VIEW` 10.2 s, `... CONCURRENTLY` 11.5 s. Computing per read spills to disk at
the default `work_mem` for the big books and is 10x slower on the navigation path; holding everything in memory costs
417 MB per worker and 7 s at boot. The derived table `text_availability` of section 7 of complete-model.md (counts per
depth only) is not used: per-segment counts are what the readers need.

- Since migration `0019` it is a table: a write rewrites the rows of the nodes of the works it touched, in its unit;
  a load rewrites every row at the end of its run (`availability.rebuild_node_rows`). An empty table reads as "no
  text" (the view raised until populated), so `manage.py refresh_text_availability --check`, which compares every row
  with its derivation, belongs after every load. The whole-view refresh times above are what a write paid before.
- **What the write path does**: after a change to `chunk_edition` rows (a segment gains or loses text in an
  edition), to placements, or to an edition's `direction`, it deletes the rows of the jagged-array nodes of the works
  it touched and re-inserts the same `SELECT ... GROUP BY` restricted to those nodes, in its unit of work.
- `COUNT_SOURCE = "computed"` in `text_model/repository/availability.py` serves the same rows from the base tables
  (kept for measuring and as the definition).
- **Stored version states** (`work_availability_state`, migration 0015, Decided 57): the VersionState document of each
  work, built from the view by `manage.py refresh_text_availability` and read as one row (a whole state read: Genesis
  5.8 → 0.6 ms, Berakhot 10 → 0.9 ms, Mishnah Berurah 60 → 5 ms; `STATE_SOURCE = "computed"` rebuilds it from the view
  as before). The write path rewrites a work's row after recomputing its nodes' view rows; `--check` flags rows that
  differ from a recomputation. Measurements: `reports/read_performance_round1.md`.

### Indexes chosen in step 4 (links), with measurements

The links read path (`text_model/repository/links.py`) finds the links of a ref through `link_end (chunk_id)` for the
ref's chunks, the range and section anchors of its structure whose `ordinal_range` overlaps the ref's ordinals, and the
node anchors on the ref's node and its ancestors. Measured on 2026-11-27 (local database, MacBook, Postgres 14 with the
default `shared_buffers` of 128 MB; warm median of 4 runs after one cold run, `EXPLAIN ANALYZE` time in parentheses):

| Query                                                                               |                                                     Before |     Index only |                                                                        Index + materialised anchor step |
| ----------------------------------------------------------------------------------- | ---------------------------------------------------------: | -------------: | ------------------------------------------------------------------------------------------------------: |
| links of a segment, `Genesis 1:1` (2,743 links)                                     |                                              12.5 ms (8.2) |   9.5 ms (4.9) |                                                                                            9.8 ms (3.1) |
| count for `Genesis 1:1`                                                             |                                                     4.6 ms |         2.9 ms |                                                                                                  1.3 ms |
| links of a section, `Genesis 1` (11,829)                                            |                                             29.9 ms (19.1) | 26.7 ms (20.1) |                                                                                          15.4 ms (13.8) |
| count for `Genesis 1`                                                               |                                                    13.4 ms |        14.9 ms |                                                                                                  5.7 ms |
| links of `Berakhot 2a` (638)                                                        |                                             10.9 ms (10.2) |  10.6 ms (9.8) |                                                                                            2.8 ms (0.9) |
| count for `Berakhot 2a`                                                             |                                                     9.7 ms |         9.9 ms |                                                                                                  0.5 ms |
| links of `Shulchan Arukh, Orach Chayim 1` (392)                                     |                                               2.5 ms (1.8) |   0.7 ms (0.3) |                                                                                            0.6 ms (0.3) |
| links of the whole book `Genesis` (183,167)                                         |                                               523 ms (469) |   518 ms (450) |                                                                                            339 ms (293) |
| count for `Genesis` (`linksCount`)                                                  |                                                     327 ms |         320 ms |                                                                                                  207 ms |
| the chunks of the range anchors of `Genesis 1`'s links (`expandedRefs`; 2,351 rows) |                                                   2,190 ms |                | 19 ms (lateral range scan of `placement (structure_id, ordinal)` instead of `ordinal <@ ordinal_range`) |
| the first comment of a commentary on a base text (table of contents, 872 pairs)     | about 2 s per pair (generic "links starting in both refs") |                |                             10-35 ms per pair (`FIRST_BETWEEN_WORKS_SQL`, from the commentary's chunks) |

- `anchor (structure_id, ordinal_range)` GiST with `btree_gist` (`anchor_structure_ordinal_gist`, 14 MB, migration
  `0013`): ordinals are numbered per structure from the same base, so the GiST on `ordinal_range` alone matches the
  overlapping anchors of every structure (5,252 for `Berakhot 2a`, 20 of them in its structure): 3.4-19 ms alone,
  0.05 ms with the composite index. Joined straight to `link_end`, the planner still chose a parallel sequential scan
  of `anchor` (it overestimates the ends per anchor), so the anchor step is a `MATERIALIZED` CTE.
- Not added: nothing else measured worth it. `link_end (chunk_id)`, `link_end (anchor_id)`, `anchor (node_id)` and
  `link_end (link_id, position)` (the unique constraint) serve the other steps. `anchor (ordinal_range)` alone was
  unused by the read path and is dropped (migration 0017, Decided 57: same plans with and without it).
- No materialised per-section link counts: no endpoint the clients call today returns counts only (`/api/links` and
  `/api/related` return every link row, link-summary is computed from the rows with MongoDB's string comparisons), so a
  count table would not change the measured calls; it belongs to the new count API Reader Next asks for
  (reader_next_data_needs.md section 2.4). If built: a table `(chunk_id, category, work_id, count)` refreshed for the
  chunks of both ends of every link written or deleted (the write path, a later slice), or a materialised view over
  `link_end` x `placement` refreshed after loads (about the size of `link_end`).
- Where the time goes (timings of the read calls on both backends: `reports/links_read_timings.md`,
  2026-11-27): the statements are few (10-25 per call, independent of the number of links) and SQL time dominates on
  Postgres, mostly reading `link`/`link_end`/`anchor`/`placement` pages that a 128 MB `shared_buffers` does not keep
  between statements (a statement run again right after itself is 5-20 times faster). Ref formatting (`refs_for`)
  is 0.05-0.7 s per call; the rest is the existing Python (`Link` objects, `get_links`, JSON).

### Indexes chosen in step 4 (topics, resources, lexicon), with measurements

The read paths of the `topics` domain (`text_model/repository/topics.py`, `resources.py`) and the `lexicon` domain
(`lexicon.py`). Measured on 2026-11-27 with the statements the faces run (local database, MacBook, Postgres 14 with the
default `shared_buffers` of 128 MB; first run in a fresh connection, then the warm median of 4; `EXPLAIN (ANALYZE,
BUFFERS)` checked):

| Query                                                                                                          |               Rows |                 First |                Warm | Plan                                                                                                                                |
| -------------------------------------------------------------------------------------------------------------- | -----------------: | --------------------: | ------------------: | ----------------------------------------------------------------------------------------------------------------------------------- |
| ref-topic links whose target lies in `Genesis 1:1` (`REF_HITS_SQL`: chunks, overlapping anchors, node anchors) |                 12 |              128.6 ms |              1.2 ms | `resource_target (chunk_id)`, `anchor (structure_id, ordinal_range)` GiST, `resource_target (anchor_id)`; all buffer hits when warm |
| the same for `Genesis 1`                                                                                       |                 86 |               59.9 ms |              3.2 ms | the same                                                                                                                            |
| their rows (`_REF_LINK_SQL` by id), `Genesis 1:1` / `Genesis 1`                                                |            12 / 86 |        12.9 / 19.0 ms |        2.2 / 2.7 ms | primary keys                                                                                                                        |
| a topic's source list (`_REF_LINK_SQL` by topic): `pesach` / `passover` / `moses`                              | 64 / 1,110 / 6,420 | 4.4 / 17.2 / 319.2 ms | 2.4 / 8.2 / 45.8 ms | `ref_topic_link (topic_id)`; `moses` is 54k buffer hits (rows spread over the table)                                                |
| headword lookup, `{headword, parent_lexicon}` x 2 (Jastrow `אָב I`, Klein `א`)                                 |                  2 |              141.9 ms |             11.5 ms | before: `lexicon_entry (lexicon_id)` then a filter on the headword over every entry of the lexicon (63,621 rows removed)            |
| the same with `lexicon_entry_lexicon_headword`                                                                 |                  2 |                5.2 ms |             0.35 ms | index scan                                                                                                                          |
| one headword (Jastrow `אָב I`) before / after                                                                  |                  1 |         3.2 / 0.14 ms |       2.4 / 0.12 ms |                                                                                                                                     |

- `lexicon_entry (lexicon_id, headword)` (`lexicon_entry_lexicon_headword`, 5.2 MB, migration `0014`): every word
  lookup (`/api/words`, Mobile's long-press) loads the entries its word forms name by `{headword, parent_lexicon}`,
  and dictionary refs load their entry the same way. The unique `(lexicon_id, ref_headword)` cannot serve it
  (`ref_headword` is null for the two lexicons without a dictionary node, and the query names `headword`).
- `resource_target (unresolved_ref) WHERE unresolved_ref IS NOT NULL` (`resource_target_unresolved`, 152 kB, 3,424
  rows, migration `0018`): a ref also finds the targets kept as written (no text at load) by their written prefix, as
  MongoDB found them through their stored `expandedRefs`. Without it that lookup read every target (or every external
  resource of the kind): 20-35 ms warm and 185 ms cold for `Genesis` (`guide`, `ref_topic_link`); with it 1.5-2.0 ms
  warm, 9.7 ms first. With the lookups batched (one statement per structure, one for the unresolved targets, instead
  of two per segment ref) the guides of `/api/related/Genesis.1` went from 65 statements and 1.3 s (warm) to 5
  statements and 8 ms; the ref-topic links of `Genesis 1:1` take 15 statements and 10-15 ms. Replaced by the next two
  in migration `0024` (dropped there: the pattern index has the same rows and also serves equality).
- `resource_target (unresolved_ref text_pattern_ops) WHERE unresolved_ref IS NOT NULL` (`resource_target_unres_pattern`)
  and `external_resource (kind, external_resource_id)` (`external_resource_kind`), migration `0024`: with every resource
  loaded (313,602 targets kept as written) and a collation other than C, the plain index could not serve a prefix
  `LIKE` as a range. The lookup (`unresolved_statement`) read every target kept as written, or every external resource,
  once per kind. It has one `LIKE` per title, joined by `OR`: Postgres never makes index ranges of `LIKE ANY(array)`.
  Both replaced by the next item.
- `resource_target.resource_kind` with `(chunk_id, resource_kind)`, `(anchor_id, resource_kind)` and
  `(resource_kind, unresolved_ref text_pattern_ops)`, each partial on its target column, migration `0025`: the kind of a
  target was known only by joining its resource, so every lookup of topics, manuscripts, media or guides read every
  target of the ref, almost all of them web pages (up to 5,761 at one verse, 14.3 million in all). Now the index gives the
  targets of the kind asked for. The first two replace the foreign-key indexes on `chunk_id` and `anchor_id`; the third
  replaces `resource_target_unres_pattern`; `external_resource_kind` is dropped, as no statement joins by kind any more.
  On 1.38 million synthetic targets, a verse with 5,700 web pages and 12 topic links: topic links 800 buffers before, 34
  after; the four kinds of `/api/tm/related` 23,784 before, 133 after; the same rows. Not yet measured on the loaded
  database.
- Not added: the ref-topic and resource paths reuse the links indexes (`anchor (structure_id, ordinal_range)` GiST, 0013) and the foreign-key indexes; warm they take 1-8 ms, and their first-run cost is buffer misses (the same
  statement again is 10-100 times faster). `ref_topic_link (topic_id, topic_link_type_id)` was a candidate: no
  measured statement filters by both.
- `word_form (form)` (`word_form_form`, 11 MB) and `word_form (consonantal_form)` (`word_form_consonantal_form`,
  7.7 MB), migration `0023`, with the word forms loaded (2026-12-10, domain `word_forms`, 370,008 rows): the dictionary
  lookup (`/api/tm/words`) finds a word's forms by the word as written and by its consonants (MongoDB's `form_1`,
  `c_form_1`). The same migration adds `word_form_lookup.is_primary` (the lookups MongoDB marks `primary`, listed
  first). Not added: a GIN index on `word_form.attested_chunk_ids`; "attested at a ref" tests only the arrays of the
  forms of one spelling (`אמר` in Berakhot 2a:1: 211 forms, 272,648 chunks, the whole statement 1.2 ms).
  `WordForm` (the old class) stays on MongoDB; only `/api/tm/words` reads the tables.

### Write path: what every write must keep right (step 4, writes, complete-model.md Decided 58)

Every write runs in one unit of work (`text_model/repository/write_unit.py`, one transaction); the obligations
below are met inside it, before the commit. Links (Decided 61) and topics with
their links (Decided 62) are written the same way, and so are the external resources, lexicons and their entries,
terms and categories (Decided 63). The batch jobs and bulk deletes are units of work too (Decided 64);
what still refuses is listed in `migration-runbook.md` ("What is not written on Postgres").

| Derived / dependent data                                                                                                                                                                    | Kept by                                                                                                                                                                                                                                                                                        | When                                                                                                                                                                                                                                                                                                                                                                                                |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `work_availability_state` (Decided 57)                                                                                                                                                      | `write_derived.refresh_availability`: VersionState's own code over counts read from the base tables through the unit's connection (`availability._COUNTS_SQL`, the view's statement)                                                                                                           | every unit that touched a work's placements, chunk-editions, editions or structure (`unit.touch_work`), and every VersionState save                                                                                                                                                                                                                                                                 |
| `text_availability_node` (Decided 53, 59)                                                                                                                                                   | the rows of the jagged-array nodes of the touched works are deleted and re-derived in the unit (`availability.rebuild_node_rows`, 2 statements)                                                                                                                                                | text, placements or editions changed. Checked against its derivation by `refresh_text_availability --check`                                                                                                                                                                                                                                                                                         |
| placement `ordinal`                                                                                                                                                                         | `write_text.renumber_nodes` / `write_library.renumber_structure`: the loader's rule `structures.ordinal(node order + 1, address rank)`                                                                                                                                                         | a placement added (node), a structure changed (structure)                                                                                                                                                                                                                                                                                                                                           |
| `anchor.ordinal_range`                                                                                                                                                                      | `write_library.refresh_anchor_ranges`: from the anchor's start and end chunk's ordinals                                                                                                                                                                                                        | after any renumbering                                                                                                                                                                                                                                                                                                                                                                               |
| `reference_node` chunk ranges                                                                                                                                                               | `refnodes.load_work` rerun on the saved index document (with `write_text.WriteRefResolver`, which skips vacated placements)                                                                                                                                                                    | every index save of a work with alternative structures                                                                                                                                                                                                                                                                                                                                              |
| `string_marker.target_chunk_id` / `target_anchor_id`                                                                                                                                        | `refnodes.resolve_citation_targets` on the new strings' citation markers                                                                                                                                                                                                                       | every written string                                                                                                                                                                                                                                                                                                                                                                                |
| `chunk_edition_html`, the stored rendering text reads serve (Decided 65; migrations 0011, 0021)                                                                                             | `write_text._write_rendered`: upserted with the cell's rendered string; `write_text.rerender_edition` for a work's edition whose dibbur hamatchil pair changed; deleted and moved with its chunk-edition (ON DELETE CASCADE, ON UPDATE CASCADE)                                                | every written cell; a version that moves to an edition with a different pair (`write_versions._change_identity`). Checked against its derivation by `manage.py check_rendered_text`                                                                                                                                                                                                                 |
| `link_end_detail.html_start_offset` / `html_end_offset`, `resource_target.html_start_offset` / `html_end_offset` / `html_matched_text`: char offsets as served (Decided 65; migration 0022) | `served_offsets.refresh`: the read path's own conversion, run over the rows concerned through the unit's connection                                                                                                                                                                            | a link save (its ends); a ref-topic link save (its target); every text write, a deleted version and a removed node's text (the rows that point at a chunk written, emptied or left without text); a version that moves to another edition (the rows that point into its work); a target detached from a deleted work is cleared. Checked against its derivation by `manage.py check_served_offsets` |
| link-end details, topic-link / resource targets (char offsets into a string)                                                                                                                | `write_text.relocate_positions`: moved when the marked words occur once in the new text, else kept and recorded (`char_offsets_stale_after_edit`)                                                                                                                                              | every cell whose strings changed or that was emptied                                                                                                                                                                                                                                                                                                                                                |
| `jagged_array_node.lengths`                                                                                                                                                                 | the index document (structures unit)                                                                                                                                                                                                                                                           | index saves only, as on MongoDB                                                                                                                                                                                                                                                                                                                                                                     |
| CHUNK_EDITION_HISTORY chain                                                                                                                                                                 | a hidden `baseline` row before a change no row holds; `History.save` closes the open row and opens the new one (`write_history`)                                                                                                                                                               | text saves (baseline), tracked changes (`log_text`)                                                                                                                                                                                                                                                                                                                                                 |
| id map (`text_model_migration.id_map`)                                                                                                                                                      | the loader's IdMap in the unit's transaction; a rename re-keys work, structure, node and per-work edition keys                                                                                                                                                                                 | index and version writes                                                                                                                                                                                                                                                                                                                                                                            |
| `topic_stat` (the counters `numSources` / `numSourceSheets`; Decided 62)                                                                                                                    | `write_topics.refresh_topic_stats`: the loader's statement (`ref_topic_links.TOPIC_STAT_SELECT`, which is `Topic.recount_sources`) for the link's topic, and for the topic it left                                                                                                             | every ref-topic link save or delete (also when a topic merge moves it or an index delete removes it), and a new topic (0 and 0). A topic save does not write the counters. Checked against the derivation by `manage.py check_topic_stats`                                                                                                                                                          |
| `django_topics_topic_pools`, pools `library` and `sheets` (Decided 62)                                                                                                                      | `write_topics.refresh_link_pools`: a topic is in `library` while it has a ref-topic link to text, in `sheets` while it has one to a sheet (`Topic.update_after_link_change`)                                                                                                                   | with `topic_stat`, in the same statement group. Other pools are editorial and not touched. Checked by `manage.py check_topic_stats`                                                                                                                                                                                                                                                                 |
| `resource_target` of a ref-topic link (chunk, anchor, sheet or the ref as written; converted `charLevelData` offsets)                                                                       | rewritten by the save with the loader's functions (`resource_lib.target_of` / `target_row`, `convert_char_level`, `finish_char_level`) and the write path's resolver; a segment without text gets a chunk placed there without text                                                            | every ref-topic link save. An index rename rewrites only the refs kept as written (`write_topics.rename_unresolved_refs`)                                                                                                                                                                                                                                                                           |
| `resource_target` of a webpage, manuscript page, media record or guide (chunk, anchor, sheet or the ref as written; media times, guide roles; Decided 63)                                   | rewritten by the save with the loader's functions (`resources.map_*`, `resource_lib.target_of` / `target_row`); a segment without text gets a chunk placed there without text                                                                                                                  | every save of the resource. An index delete turns the targets into its work into refs as written (`write_resources.detach_targets_into`)                                                                                                                                                                                                                                                            |
| `webpage.website_id` (derived from the websites' domains; Decided 63)                                                                                                                       | the loader's `SiteMatcher` at the page's save; `write_resources.rematch_webpages` for the pages of a website's domains                                                                                                                                                                         | every webpage save; every website save that changes its domains, every website delete. Checked against its derivation by `write_resources.webpage_website_differences`                                                                                                                                                                                                                              |
| `passage.anchor_id`, passage match templates                                                                                                                                                | the anchor of `full_ref` (`links.as_anchor_resolution`, found or created like a link end's anchor)                                                                                                                                                                                             | every passage save; an index delete deletes the passages anchored in the work                                                                                                                                                                                                                                                                                                                       |
| dictionary entries: placements `(position, segment)` of the lexicon's dictionary node, `lexicon_entry.first_chunk_id` / `ref_headword` / `segment_count` (Decided 25, 63)                   | `write_lexicon.save_entry`: a new entry is placed after its `prev_hw` (else before its `next_hw`, else last), later positions shift, the node is renumbered (`write_text.renumber_nodes`); the segment count is `len(as_strings())` of the lexicon's entry class (`structures.entry_segments`) | every entry save and delete of a lexicon with a dictionary node                                                                                                                                                                                                                                                                                                                                     |
| `term.anchor_id` (the term's `ref`)                                                                                                                                                         | `write_terms._write_term_anchor`, by the rule of `links.load_term_anchors`                                                                                                                                                                                                                     | every save of a TERM; an index delete clears the anchors into its work                                                                                                                                                                                                                                                                                                                              |
| where a term lives (TERM, TERM_TRANSLATION, or its SECTION_NAME row; section 2, Decided 63)                                                                                                 | `write_terms.save_term` by the loader's rule (`works.load_vocabulary`); `write_terms.ensure_term` promotes a translation a category, node or collective title starts to name                                                                                                                   | every term save; every category save and index save                                                                                                                                                                                                                                                                                                                                                 |
| id map keys of categories (their paths, which index saves use)                                                                                                                              | `write_terms.rekey_category_paths`: from the tree as the unit sees it                                                                                                                                                                                                                          | every category save and delete, and a rename of a term a category is titled by                                                                                                                                                                                                                                                                                                                      |
| the library's cached index records and table of contents after a term rename                                                                                                                | `write_terms.refresh_library_records`, after the commit                                                                                                                                                                                                                                        | a TERM renamed that nodes, collective titles or categories use                                                                                                                                                                                                                                                                                                                                      |
| `django_topics_topic.parasha_anchor_id`                                                                                                                                                     | `write_topics._parasha_anchor`: the anchor of the topic's `ref`, by the rule of `load_parasha_anchors`                                                                                                                                                                                         | every topic save                                                                                                                                                                                                                                                                                                                                                                                    |
| `topic_stat` and the `library` / `sheets` pools of every topic at once (Decided 64)                                                                                                         | `write_topics.refresh_all_derived`; inside `write_topics.replace_secondary_topic_data` and `delete_links_bulk` for the topics they touch                                                                                                                                                       | `add_num_sources_to_topics` (the job is this refresh); `recalculate_secondary_topic_data` (after it replaced the sheet links and rewrote the orders, in the same unit); `Set.delete(bulk_delete=True)` of ref-topic links and deletes of links by a query                                                                                                                                           |
| ref-topic link `order` (editorial columns and `ranking_scores`), intra-topic link `ranking_scores`, rewritten in bulk by id (Decided 64)                                                    | `write_topics.replace_secondary_topic_data`: the loader's `split_order` per link, one `UPDATE ... FROM (VALUES ...)` per class                                                                                                                                                                 | `recalculate_secondary_topic_data`                                                                                                                                                                                                                                                                                                                                                                  |
| one description of a ref-topic link, compare-and-set (Decided 64)                                                                                                                           | `write_topics.set_description_if_unchanged`: the link row locked, the stored description compared, the loader's `map_description`                                                                                                                                                              | the topic-prompt editor (`topic_prompts_admin.update_prompt`)                                                                                                                                                                                                                                                                                                                                       |
| placements moved by a mapping to other nodes of the same work (Decided 64)                                                                                                                  | `write_library.parked_text` (the index save leaves the old node's text placed) then `write_library.place_parked_text` (node, structure and address of each placement; unmapped text removed as with a removed node; ordinals renumbered; two segments at one address refused)                  | `migrate_to_complex_structure`                                                                                                                                                                                                                                                                                                                                                                      |
| CHANGE_LOG rows of sheet publications; the user of CHANGE_LOG and CHUNK_EDITION_HISTORY rows (Decided 64)                                                                                   | `write_history.delete_sheet_publications`, `write_history.reassign_user`                                                                                                                                                                                                                       | a sheet unpublished; `merge_user_accounts`                                                                                                                                                                                                                                                                                                                                                          |

Locks: `SELECT ... FROM work WHERE work_id = ... FOR UPDATE` for the whole unit on every work written (ordinals,
placements, chunks at an address, the history chain); transaction-scoped advisory locks on names without a row
(`text_model_write:work:<title>`, `text_model_write:edition:<key>`); the anchors' advisory lock of `refs.AnchorWriter`;
the unique keys `edition.edition_key`, `work.title`, `id_map (entity, key)` and `chunk_edition_history_one_current`
as backstops. Placements have no unique key on `(node_id, address_numbers)`: the work lock is what keeps a second
writer from placing a second chunk at an address.

Vacated placements: a placement whose chunk has no chunk-edition left but is still named (history, link, citation)
is kept so the chunk keeps its ref. Only writes create them; readers that mean "with text" join `chunk_edition`
(`availability.first_placements`, `write_text.WriteRefResolver`, the loader's lengths check).

Stale positions: `link_end_detail.offsets_stale` and `resource_target.offsets_stale` (migration `0020`, Decided 60)
are set by a text write that could not find the marked words exactly once in the new text; the offsets stay as they
were. Readers serve them unchanged (MongoDB's offsets go stale silently too); the flag is what a repair job or an
editor tool selects by.

### Stored rendering and served offsets (step 4, read performance round 2, complete-model.md Decided 65)

Derived data added for read speed, each stored, kept by the write path (table above) and checked against its
derivation. Measurements: `reports/step5_postgres_vs_mongo.md`.

| Stored                                                                                            | Derived from                                                                                                                                                   |                                                                                     Size (local library) | Read when missing                                          | Check                                                                                                                                                                     |
| ------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------: | ---------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `chunk_edition_html (chunk_id, edition_id, html)`: the rendered HTML string of each chunk-edition | its STRING rows and their markup, `markup.render` with the pair in force (`EditionRules.for_work`)                                                             |                                  5,124,078 rows, 3.0 GB (heap 2.5 GB, TOAST 0.3 GB, primary key 0.13 GB) | rendered from the pieces (`text_plain.MISSES` counts them) | `manage.py check_rendered_text [--titles] [--shard i/n] [--repair]`: 5 min; problems `rendered_text_differs` (error), `rendered_text_missing` (warning), domain `text`    |
| `link_end_detail.html_start_offset`, `html_end_offset`                                            | `start_offset` / `end_offset` (plain text) and the rendered string of the end's chunk in the detail's edition (`LinkReader._offsets_to_html`)                  |                                       13,725 rows with values; two nullable integer columns (table 6 MB) | converted on read                                          | `manage.py check_served_offsets [--titles] [--repair]`: 4 min; problems `served_offsets_differ` (error), `served_offsets_missing` (warning), domains `links` and `topics` |
| `resource_target.html_start_offset`, `html_end_offset`, `html_matched_text`                       | `start_offset` / `end_offset` / `matched_text` and the rendered string of the target's chunk in its edition (`TopicLinkReader._strings`, `topics.served_char`) | 482,625 rows with offsets, 3,348 with a text that differs from `matched_text`; table 226 MB (was 219 MB) | converted on read                                          | the same command                                                                                                                                                          |

- **No new index.** `chunk_edition_html` is read by its primary key, from the placement range scan
  (`placement_node_address`, `placement_structure_ordinal`) through `chunk_edition_pkey`; the offset columns are read
  with their row.
- **The read statement** (`text_plain._CACHED_SQL`): `placement JOIN chunk_edition LEFT JOIN chunk_edition_html`;
  the strings of a chunk-edition travel only when it has no stored rendering. Joining `chunk_edition_html` alone is
  faster (a chapter in one edition 0.15 against 0.25 ms; in 56 editions 1.7 against 3.5 ms; whole Berakhot in English
  6.7 against 8.0 ms; warm medians of 25) but a missing row would then be a missing string: the join stays.
- **What a reader must not do:** serve the stored values while a parity oracle replaces the renderer
  (`text_content.RENDER_OVERRIDE`): the stored strings and offsets are the application's rendering
  (`text_plain.enabled()`, and the same test in `links.py` and `topics.py`).
- **Loads.** A reload of a work deletes its chunk-editions and with them their rendering; new link and target rows
  have no served offsets. The end of a run of `texts` / `markup` runs `check_rendered_text --repair` (for `--titles`
  when given), and the end of a run of `texts` / `markup` / `links` / `ref_topic_links` runs `check_served_offsets
--repair` (`text_model.migration.rebuild_read_derived_data`); a failure is logged and costs speed only.
- **Not stored:** per-chunk directions (`availableLangs` of a link), the topic table of contents, the serialized
  table of contents with authors. They are computed per call on both stores.

### Remaining candidates (not created)

Only primary keys, foreign-key indexes, unique constraints, the doc-named indexes and the two above exist. Candidates
seen while building, still to measure:

- `link (generated_by)` (bulk delete and rebuild), `link (link_type_id)` exists as a foreign-key index.
- A denormalised sorted target pair on LINK with a unique index, replacing the uniqueness trigger.
- `resource_target (sheet_id)` (topic links to sheets), `resource_target (external_resource_id, position)`.
- `title (title_text)`, `lower(title_text)`, `title (language, title_text)`; `topic_title (title_text)`.
- `term (lower(name))`, `section_name` and `term_translation` lookups (the client term payload is built once and
  cached, so probably none).
- `edition_work (work_id, priority, is_primary_edition)` for version order; `edition (lower(title))` for API lookups.
- `chunk_edition` GIN on `string_ids` ("which chunk-editions show this string").
- `chunk_edition_history (chunk_id, edition_id, valid_from)`; `change_log (entity_type, entity_key)`,
  `change_log (changed_at)`, `change_log (user_id)` (activity feed, leaderboards).
- `ref_topic_link (topic_id, topic_link_type_id)` (measured, not needed: see above), `ref_topic_link (unambiguous_topic_id)` exists;
  `topic_link (from_topic_id, topic_link_type_id)`.
- `note (owner_user_id)`; `webpage (md5(url))` already serves URL lookups written as `md5(url) = md5($1)`.
- `lexicon_entry (lexicon_id, headword)`: created (0014, above); `word_form (form)`, `word_form (consonantal_form)`:
  created (0023, above); GIN on `word_form.attested_chunk_ids` (not needed for reads, measured; needed to check
  deletes) and `match_template.term_slugs` (also needed to check deletes).
- `string` expression index for the linker's dibbur hamatchil lookup (complete-model.md section 4.2: "a query, or an expression index
  if that is too slow").
- `calendar_entry (calendar, reading_date)`; `user_history (user_id, read_at DESC)`, `(user_id) WHERE is_saved`.
- `node (structure_id, parent_id, position)`; `string_style / string_footnote / string_marker (string_id, position)`
  (the foreign-key index on `string_id` may suffice).
- A CHECK `char_end >= char_start` on markup rows and `valid_to >= valid_from` on history (constraints, not indexes;
  not stated by the doc).

## 10. Loader order

All foreign keys are `DEFERRABLE INITIALLY DEFERRED`, and the subtype, linker-term, link-uniqueness and word-form
triggers are deferred constraint triggers. Inside one transaction rows can therefore be inserted in any order; the
order below matters when domains load in separate transactions (or separate loaders). Within each domain, tables are
listed so that every foreign key points to a table listed earlier (computed from the built database's foreign keys).

**1. Categories, terms, titles, works:** `term_scheme`, `section_name`, `term_translation`, `term`, `category`, `work`,
`title` (rows owned by works, terms and categories), `work_base_text`.
Deferred: `term.anchor_id` (54 parasha terms) is set after domain 4; `work.default_structure_id` after domain 2;
`work_author` needs topics, so it loads after domain 6 (or the topics are loaded first).

**2. Structures, nodes, lexicons, linker terms:** `structure`, `lexicon`, `linker_term`, `node`, `schema_node`,
`jagged_array_node`, `derived_jagged_array_node`, `node_level`, `dictionary_node`, `lexicon_entry`, `match_template`
(rows owned by nodes and categories), `ref_context_mutation`; then `title` rows owned by nodes and linker terms, and
`work.default_structure_id`.
Deferred: `reference_node` rows need chunks (and placements of the target structure to compute ranges), so they load
after domain 3 (their NODE rows, kind `reference`, can load here); `lexicon.edition_id` is set once editions exist; `lexicon_entry.first_chunk_id` needs the entry's chunks: the
lexicon loader can create its own CHUNK and PLACEMENT rows (CHUNK needs only `work_id`, PLACEMENT the dictionary node)
and write entries and chunks together, or entries with chunks load in domain 3. Strong's and Halachic Terminology
entries have no chunk and load here.

**3. Chunks, placements, editions, strings, inline markup, history:** `chunk`, `edition`, `string`, `change_log`,
`placement`, `edition_work`, `chunk_edition`, `string_style`, `string_footnote`, `string_marker`,
`chunk_edition_history`; then `reference_node` (domain 2), `lexicon.edition_id`.
Deferred: `string_marker.target_anchor_id` (inline citations over a range) needs anchors: ANCHOR depends only on
`structure`, `chunk` and `node`, so this loader can create the anchors it needs, or set the column after domain 4.

**4. Anchors, links, passages, address aliases:** `anchor`, `link_type`, `address_alias`, `passage`, `link`,
`link_end`, `link_end_detail`; then `match_template` rows owned by passages, `term.anchor_id`.

**5. External resources:** `external_resource`, `website`, `manuscript`, `resource_target`, `webpage`,
`manuscript_page`, `media`, `note`, `guide`.

**6. Topics:** `django_topics_topic` (in production: update the existing rows by slug), `django_topics_topicpool`,
`topic_link_type`, `topic_data_source`, `django_topics_topic_pools`, `django_topics_topicoftheday`,
`django_topics_seasonaltopic`, `topic_title`, `topic_alt_id`, `person_topic`, `topic_link`, then for each ref-topic link `external_resource` (kind `ref_topic_link`) +
`ref_topic_link` + its `resource_target` rows, `ref_topic_link_description`; then `work_author` (domain 1).
`django_topics_topic.parasha_anchor_id` needs domain 4.

**Derived** (rebuilt, never loaded from Mongo): `text_availability`, `chunk_stat`, `topic_stat`.

**Later phase:** `calendar_entry`, `global_notification`, `word_form`, `word_form_lookup`, `user_history`,
`user_last_place`. `word_form` and `word_form_lookup` are loaded since 2026-12-10 (domain `word_forms`, after
`structures` and `texts`; see section 13).

## 11. What the loaders' authors must know

- **Ids.** Identity columns accept explicit values. After loading explicit ids, reset each sequence, for example
  `SELECT setval(pg_get_serial_sequence('chunk', 'chunk_id'), (SELECT max(chunk_id) FROM chunk));` (for
  `user_history`, `user_history_user_history_id_seq`). Mongo ObjectIds go only into the four `public_id` columns.
- **Bulk loading and triggers.** `COPY` respects CHECK constraints and fires the deferred constraint triggers at
  commit, once per row. The link-uniqueness trigger costs two index lookups per end and grows with the number of links
  per chunk; for 10 million link ends disable it (`ALTER TABLE link_end DISABLE TRIGGER link_end_unique_targets`),
  load, run `SELECT * FROM text_model_duplicate_links()` (expect duplicates where different Mongo ref strings resolve
  to the same chunks or anchor: dedupe and report them), then enable it. Do not use
  `session_replication_role = replica`: it also disables the foreign keys.
- **Link ends.** Keep Mongo's order in `position` (0, 1); store a range or node end as an ANCHOR; self-links are
  allowed. Merge link-type spellings at load (complete-model.md section 5).
- **Subtypes.** Every NODE, EXTERNAL_RESOURCE and person TOPIC row needs the matching `kind` / `subclass` before its
  subtype row commits; NODE_LEVEL rows only under jagged-array or derived nodes.
- **Ref-topic links** are external resources: one `external_resource` row (kind `ref_topic_link`), one
  `ref_topic_link` row, and `resource_target` rows (chunk, anchor, `sheet_id`, or `unresolved_ref`), with
  `charLevelData` going to the target's `edition_id`, `start_offset`, `end_offset` (converted to plain-text offsets)
  and `matched_text`.
- **Topics.** Use `text_model.models.Topic` and friends (or SQL), never `django_topics.models` against this database.
  There is no `en_title` / `he_title` mirror any more (the primary TOPIC_TITLE rows are the titles); external links
  and link-type scopes are jsonb columns. Pools, topic of the day and seasonal topics reference `topic_id` now.
- **Strings are immutable**; edits write a new STRING. `string.plain_text` is never null (empty string for empty).
- **Section names** are byte-for-byte, including the empty string and trailing spaces (`section_name.name` is unique,
  so the empty string can occur once).
- **Dictionary entries:** chunks placed under the dictionary node with addresses (entry position, segment number);
  `segment_count` and `first_chunk_id` together; Strong's and Halachic Terminology with neither.
- **Webpage URLs** are unique through `md5(url)`; look them up with `md5(url) = md5(%s)` to use the index.
- **user ids and sheet ids** are plain integers with no foreign key.
- **ORM.** The models are usable through Django (the router sends them to `text_model`). Composite-key models use
  Django 6's `CompositePrimaryKey` (no admin, cannot be a foreign-key target). Unmanaged topic models are not created
  by Django; their columns come from the django_topics migrations plus 0002.

## 12. Tables

Generated from the built `sefaria_text_model` database (all five migrations applied). Index lines list only
indexes that are not already a primary key or unique constraint. Foreign keys are all `DEFERRABLE INITIALLY DEFERRED`
(omitted below). The 16 partitions `user_history_p00` to `user_history_p15` inherit USER_HISTORY's definition.

### 1. Categories, terms, titles, works

#### `category` (CATEGORY)

Migration 0003.

| Column                 | Type    | Null     | Default    | Comment                                  |
| ---------------------- | ------- | -------- | ---------- | ---------------------------------------- |
| `category_id`          | integer | not null | `identity` |                                          |
| `position`             | integer | null     |            | order                                    |
| `is_primary`           | boolean | null     |            |                                          |
| `search_root`          | text    | null     |            | 13 rows                                  |
| `description_en`       | text    | null     |            |                                          |
| `description_he`       | text    | null     |            |                                          |
| `short_description_en` | text    | null     |            |                                          |
| `short_description_he` | text    | null     |            |                                          |
| `parent_id`            | integer | null     |            | null at the root                         |
| `term_id`              | integer | null     |            | title comes from the term (1265 of 1266) |

- Primary key: `PRIMARY KEY (category_id)`
- FK: `FOREIGN KEY (parent_id) REFERENCES category(category_id)`
- FK: `FOREIGN KEY (term_id) REFERENCES term(term_id)`
- Index `category_parent_id_6d39ea7f`: `btree (parent_id)`
- Index `category_term_id_cd0a2389`: `btree (term_id)`

#### `term_scheme` (TERM_SCHEME)

Migration 0003.

| Column           | Type    | Null     | Default    | Comment |
| ---------------- | ------- | -------- | ---------- | ------- |
| `term_scheme_id` | integer | not null | `identity` |         |
| `name`           | text    | not null |            |         |

- Primary key: `PRIMARY KEY (term_scheme_id)`
- Unique `term_scheme_name_key`: `UNIQUE (name)`

#### `term` (TERM)

Migration 0003.

| Column           | Type    | Null     | Default    | Comment                                    |
| ---------------- | ------- | -------- | ---------- | ------------------------------------------ |
| `term_id`        | integer | not null | `identity` |                                            |
| `name`           | text    | not null |            | 818 rows: shared titles and scheme members |
| `anchor_id`      | integer | null     |            | the 54 parasha terms; read by ref parsing  |
| `term_scheme_id` | integer | null     |            | nullable; only Parasha is read             |

- Primary key: `PRIMARY KEY (term_id)`
- Unique `term_name_key`: `UNIQUE (name)`
- FK: `FOREIGN KEY (anchor_id) REFERENCES anchor(anchor_id)`
- FK: `FOREIGN KEY (term_scheme_id) REFERENCES term_scheme(term_scheme_id)`
- Index `term_anchor_id_02fb4f0b`: `btree (anchor_id)`
- Index `term_term_scheme_id_5cd7a7ef`: `btree (term_scheme_id)`

#### `section_name` (SECTION_NAME)

Migration 0003.

| Column               | Type    | Null     | Default    | Comment                                                           |
| -------------------- | ------- | -------- | ---------- | ----------------------------------------------------------------- |
| `section_name_id`    | integer | not null | `identity` |                                                                   |
| `name`               | text    | not null |            | as stored today, byte for byte (86 rows); may be the empty string |
| `name_he`            | text    | not null |            | what heSectionNames returns today, empty when none                |
| `is_in_client_terms` | boolean | not null | `false`    | true for the 40 that are terms today                              |

- Primary key: `PRIMARY KEY (section_name_id)`
- Unique `section_name_name_key`: `UNIQUE (name)`

#### `term_translation` (TERM_TRANSLATION)

Migration 0003.

| Column | Type | Null     | Default | Comment                                    |
| ------ | ---- | -------- | ------- | ------------------------------------------ |
| `name` | text | not null |         | 1933 rows, former terms with no other role |

- Primary key: `PRIMARY KEY (name)`

#### `title` (TITLE)

Migration 0003.

| Column                  | Type    | Null     | Default    | Comment                                                                                      |
| ----------------------- | ------- | -------- | ---------- | -------------------------------------------------------------------------------------------- |
| `title_id`              | integer | not null | `identity` |                                                                                              |
| `language`              | text    | not null |            |                                                                                              |
| `title_text`            | text    | not null |            |                                                                                              |
| `is_primary`            | boolean | not null | `false`    |                                                                                              |
| `display_mode`          | text    | null     |            | only 'both', 10 rows                                                                         |
| `category_id`           | integer | null     |            | exactly one owner (1 row)                                                                    |
| `linker_term_slug`      | text    | null     |            | exactly one owner                                                                            |
| `node_id`               | integer | null     |            | exactly one owner                                                                            |
| `term_id`               | integer | null     |            | exactly one owner                                                                            |
| `work_id`               | integer | null     |            | exactly one owner                                                                            |
| `term_translation_name` | text    | null     |            | exactly one owner: every title of a term translation, in stored order (ruling of 2026-11-27) |

- Primary key: `PRIMARY KEY (title_id)`
- FK: `FOREIGN KEY (category_id) REFERENCES category(category_id)`
- FK: `FOREIGN KEY (linker_term_slug) REFERENCES linker_term(slug)`
- FK: `FOREIGN KEY (node_id) REFERENCES node(node_id)`
- FK: `FOREIGN KEY (term_id) REFERENCES term(term_id)`
- FK: `FOREIGN KEY (term_translation_name) REFERENCES term_translation(name)`
- FK: `FOREIGN KEY (work_id) REFERENCES work(work_id)`
- Check `title_exactly_one_owner`: `CHECK ((((category_id IS NULL) AND (linker_term_slug IS NULL) AND (node_id IS NULL) AND (term_id IS NULL) AND (term_translation_name IS NULL) AND (work_id IS NOT NULL)) OR ((category_id IS NULL) AND (linker_term_slug IS NULL) AND (node_id IS NOT NULL) AND (term_id IS NULL) AND (term_translation_name IS NULL) AND (work_id IS NULL)) OR ((category_id IS NULL) AND (linker_term_slug IS NULL) AND (node_id IS NULL) AND (term_id IS NOT NULL) AND (term_translation_name IS NULL) AND (work_id IS NULL)) OR ((category_id IS NOT NULL) AND (linker_term_slug IS NULL) AND (node_id IS NULL) AND (term_id IS NULL) AND (term_translation_name IS NULL) AND (work_id IS NULL)) OR ((category_id IS NULL) AND (linker_term_slug IS NOT NULL) AND (node_id IS NULL) AND (term_id IS NULL) AND (term_translation_name IS NULL) AND (work_id IS NULL)) OR ((category_id IS NULL) AND (linker_term_slug IS NULL) AND (node_id IS NULL) AND (term_id IS NULL) AND (term_translation_name IS NOT NULL) AND (work_id IS NULL))))`
- Index `title_category_id_9e9a94d5`: `btree (category_id)`
- Index `title_linker_term_slug_idx`: `btree (linker_term_slug)`
- Index `title_node_id_f4195cc7`: `btree (node_id)`
- Index `title_term_id_763c1a68`: `btree (term_id)`
- Index `title_work_id_28c98b2c`: `btree (work_id)`

#### `work` (WORK)

Migration 0003.

| Column                   | Type    | Null     | Default    | Comment                                                                                                                                                                                 |
| ------------------------ | ------- | -------- | ---------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `work_id`                | integer | not null | `identity` |                                                                                                                                                                                         |
| `title`                  | text    | not null |            |                                                                                                                                                                                         |
| `dependence`             | text    | null     |            | Commentary, Targum, Midrash, Guides                                                                                                                                                     |
| `base_text_mapping`      | text    | null     |            | for commentaries that stay jagged-array nodes                                                                                                                                           |
| `composition_year_start` | integer | null     |            |                                                                                                                                                                                         |
| `composition_year_end`   | integer | null     |            |                                                                                                                                                                                         |
| `publication_year_start` | integer | null     |            |                                                                                                                                                                                         |
| `publication_year_end`   | integer | null     |            |                                                                                                                                                                                         |
| `era`                    | text    | null     |            |                                                                                                                                                                                         |
| `composition_place_key`  | text    | null     |            | place stays in Mongo                                                                                                                                                                    |
| `publication_place_key`  | text    | null     |            |                                                                                                                                                                                         |
| `description_en`         | text    | null     |            |                                                                                                                                                                                         |
| `description_he`         | text    | null     |            |                                                                                                                                                                                         |
| `short_description_en`   | text    | null     |            |                                                                                                                                                                                         |
| `short_description_he`   | text    | null     |            |                                                                                                                                                                                         |
| `dedication_en`          | text    | null     |            | 19 rows                                                                                                                                                                                 |
| `dedication_he`          | text    | null     |            |                                                                                                                                                                                         |
| `is_cited`               | boolean | null     |            |                                                                                                                                                                                         |
| `is_hidden`              | boolean | null     |            |                                                                                                                                                                                         |
| `category_position`      | numeric | null     |            | order[0]                                                                                                                                                                                |
| `corpus`                 | text    | null     |            | 188 rows                                                                                                                                                                                |
| `is_complete_he`         | boolean | null     |            | vstate flag                                                                                                                                                                             |
| `is_complete_en`         | boolean | null     |            | vstate flag                                                                                                                                                                             |
| `editorial_flags`        | jsonb   | null     |            | 5 dashboard-only vstate flags                                                                                                                                                           |
| `category_id`            | integer | null     |            |                                                                                                                                                                                         |
| `collective_term_id`     | integer | null     |            | collective_title                                                                                                                                                                        |
| `default_structure_id`   | integer | null     |            | default_struct                                                                                                                                                                          |
| `empty_date_fields`      | text[]  | null     |            | compDate / pubDate stored as an empty list in Mongo (3 works); the mobile About box reads [] differently from a missing date                                                            |
| `has_error_margin`       | boolean | null     |            | Mongo hasErrorMargin verbatim (null when absent): the composition date is approximate, shown with 'c.'; editorial, not derivable from the date range (20 works disagree with that rule) |

- Primary key: `PRIMARY KEY (work_id)`
- Unique `work_title_key`: `UNIQUE (title)`
- FK: `FOREIGN KEY (category_id) REFERENCES category(category_id)`
- FK: `FOREIGN KEY (collective_term_id) REFERENCES term(term_id)`
- FK: `FOREIGN KEY (default_structure_id) REFERENCES structure(structure_id)`
- Index `work_category_id_10787b8b`: `btree (category_id)`
- Index `work_collective_term_id_854402ee`: `btree (collective_term_id)`
- Index `work_default_structure_id_a2594522`: `btree (default_structure_id)`

#### `work_author` (WORK_AUTHOR)

Migration 0003.

| Column     | Type    | Null     | Default | Comment                   |
| ---------- | ------- | -------- | ------- | ------------------------- |
| `position` | integer | null     |         |                           |
| `topic_id` | integer | not null |         | author topic, section 6.2 |
| `work_id`  | integer | not null |         |                           |

- Primary key: `PRIMARY KEY (work_id, topic_id)`
- FK: `FOREIGN KEY (topic_id) REFERENCES django_topics_topic(topic_id)`
- FK: `FOREIGN KEY (work_id) REFERENCES work(work_id)`
- Index `work_author_topic_id_422cabd5`: `btree (topic_id)`

#### `work_base_text` (WORK_BASE_TEXT)

Migration 0003.

| Column          | Type    | Null     | Default | Comment                                                                                                                                    |
| --------------- | ------- | -------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `position`      | integer | null     |         |                                                                                                                                            |
| `base_work_id`  | integer | not null |         |                                                                                                                                            |
| `work_id`       | integer | not null |         |                                                                                                                                            |
| `written_title` | text    | null     |         | the base text title as Mongo writes it, when it is not the base work's title (9 rows, e.g. 'Shulchan_Arukh,_Orach_Chayim'); null otherwise |

- Primary key: `PRIMARY KEY (work_id, base_work_id)`
- FK: `FOREIGN KEY (base_work_id) REFERENCES work(work_id)`
- FK: `FOREIGN KEY (work_id) REFERENCES work(work_id)`
- Index `work_base_text_base_work_id_6e458f51`: `btree (base_work_id)`

### 2. Structures, nodes, lexicons, linker terms

#### `structure` (STRUCTURE)

Migration 0003.

| Column             | Type    | Null     | Default    | Comment                                            |
| ------------------ | ------- | -------- | ---------- | -------------------------------------------------- |
| `structure_id`     | integer | not null | `identity` |                                                    |
| `name`             | text    | null     |            | null for the schema; the alt struct name otherwise |
| `kind`             | text    | not null |            | complete or organizational                         |
| `is_canonical`     | boolean | not null | `false`    | the structure legacy refs address (today's schema) |
| `is_hidden_in_nav` | boolean | null     |            | exclude_structs                                    |
| `position`         | integer | null     |            |                                                    |
| `work_id`          | integer | not null |            |                                                    |

- Primary key: `PRIMARY KEY (structure_id)`
- FK: `FOREIGN KEY (work_id) REFERENCES work(work_id)`
- Check `structure_kind_check`: `CHECK ((kind = ANY (ARRAY['complete'::text, 'organizational'::text])))`
- Index `structure_work_id_1a3d2cf8`: `btree (work_id)`

#### `node` (NODE)

Migration 0003.

| Column                              | Type    | Null     | Default    | Comment                                              |
| ----------------------------------- | ------- | -------- | ---------- | ---------------------------------------------------- |
| `node_id`                           | integer | not null | `identity` |                                                      |
| `position`                          | integer | null     |            |                                                      |
| `kind`                              | text    | not null |            | schema, jagged_array, derived, reference, dictionary |
| `node_key`                          | text    | null     |            | unique among siblings                                |
| `is_default`                        | boolean | not null | `false`    | 1159 schema + 88 alt nodes                           |
| `numeric_equivalent`                | integer | null     |            | linker                                               |
| `referenceability`                  | text    | null     |            | linker: true, false or optional                      |
| `is_segment_level_dibbur_hamatchil` | boolean | not null | `false`    | resolve children by dibbur hamatchil                 |
| `parent_id`                         | integer | null     |            |                                                      |
| `structure_id`                      | integer | not null |            |                                                      |
| `term_id`                           | integer | null     |            | shared title                                         |

- Primary key: `PRIMARY KEY (node_id)`
- FK: `FOREIGN KEY (parent_id) REFERENCES node(node_id)`
- FK: `FOREIGN KEY (structure_id) REFERENCES structure(structure_id)`
- FK: `FOREIGN KEY (term_id) REFERENCES term(term_id)`
- Check `node_kind_check`: `CHECK ((kind = ANY (ARRAY['schema'::text, 'jagged_array'::text, 'derived'::text, 'reference'::text, 'dictionary'::text])))`
- Check `node_referenceability_check`: `CHECK ((referenceability = ANY (ARRAY['true'::text, 'false'::text, 'optional'::text])))`
- Unique index `node_key_unique_among_roots`: `btree (structure_id, node_key) WHERE (parent_id IS NULL)`
- Unique index `node_key_unique_among_siblings`: `btree (parent_id, node_key) WHERE (parent_id IS NOT NULL)`
- Index `node_parent_id_9d251733`: `btree (parent_id)`
- Index `node_structure_id_1b936f4d`: `btree (structure_id)`
- Index `node_term_id_7d9b9622`: `btree (term_id)`

#### `schema_node` (SCHEMA_NODE)

Migration 0003. Comment: NODE subtype; node.kind must be 'schema' (deferred trigger).

| Column    | Type    | Null     | Default | Comment |
| --------- | ------- | -------- | ------- | ------- |
| `node_id` | integer | not null |         |         |

- Primary key: `PRIMARY KEY (node_id)`
- FK: `FOREIGN KEY (node_id) REFERENCES node(node_id)`
- Trigger `schema_node_kind_check`: `schema_node_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('node', 'node_id', 'kind', '{schema}')`

#### `jagged_array_node` (JAGGED_ARRAY_NODE)

Migration 0003. Comment: NODE subtype; node.kind must be 'jagged_array' (deferred trigger).

| Column                     | Type      | Null     | Default | Comment                                                                                                                                                                                      |
| -------------------------- | --------- | -------- | ------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `node_id`                  | integer   | not null |         |                                                                                                                                                                                              |
| `depth`                    | integer   | not null |         |                                                                                                                                                                                              |
| `dibbur_hamatchil_regexes` | text[]    | null     |         | splits the dibbur hamatchil from HTML input                                                                                                                                                  |
| `toc_zoom`                 | integer   | null     |         | UI hint                                                                                                                                                                                      |
| `ref_lookup_first_work_id` | integer   | null     |         | 37 Bavli roots: the Mishnah work whose ref pattern is tried first                                                                                                                            |
| `index_offsets_by_depth`   | jsonb     | null     |         | Mongo's index_offsets_by_depth verbatim (Decided 37): how far the displayed numbers of a level start above 1; null when the node has none                                                    |
| `lengths`                  | integer[] | null     |         | Mongo's lengths verbatim (number of sections, segments...): drives ref validation and the length fields of text responses; checked against the placements (problem lengths_differ_from_text) |

- Primary key: `PRIMARY KEY (node_id)`
- FK: `FOREIGN KEY (node_id) REFERENCES node(node_id)`
- FK: `FOREIGN KEY (ref_lookup_first_work_id) REFERENCES work(work_id)`
- Index `jagged_array_node_ref_lookup_first_work_id_ffc5104b`: `btree (ref_lookup_first_work_id)`
- Trigger `jagged_array_node_kind_check`: `jagged_array_node_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('node', 'node_id', 'kind', '{jagged_array}')`

#### `derived_jagged_array_node` (DERIVED_JAGGED_ARRAY_NODE)

Migration 0003. Comment: NODE subtype; node.kind must be 'derived' (deferred trigger).

| Column                        | Type    | Null     | Default | Comment                              |
| ----------------------------- | ------- | -------- | ------- | ------------------------------------ |
| `node_id`                     | integer | not null |         |                                      |
| `additional_depth`            | integer | not null |         | its added levels are NODE_LEVEL rows |
| `target_jagged_array_node_id` | integer | not null |         |                                      |

- Primary key: `PRIMARY KEY (node_id)`
- FK: `FOREIGN KEY (node_id) REFERENCES node(node_id)`
- FK: `FOREIGN KEY (target_jagged_array_node_id) REFERENCES jagged_array_node(node_id)`
- Index `derived_jagged_array_node_target_jagged_array_node_id_f8473cb8`: `btree (target_jagged_array_node_id)`
- Trigger `derived_jagged_array_node_kind_check`: `derived_jagged_array_node_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('node', 'node_id', 'kind', '{derived}')`

#### `node_level` (NODE_LEVEL)

Migration 0003. Comment: node.kind must be 'jagged_array' or 'derived' (deferred trigger).

| Column             | Type    | Null     | Default | Comment                        |
| ------------------ | ------- | -------- | ------- | ------------------------------ |
| `level`            | integer | not null |         | 0 is the outermost             |
| `address_type`     | text    | not null |         | Integer, Talmud, Perek...      |
| `is_referenceable` | boolean | null     |         | linker                         |
| `node_id`          | integer | not null |         | a jagged-array or derived node |
| `section_name_id`  | integer | not null |         |                                |

- Primary key: `PRIMARY KEY (node_id, level)`
- FK: `FOREIGN KEY (node_id) REFERENCES node(node_id)`
- FK: `FOREIGN KEY (section_name_id) REFERENCES section_name(section_name_id)`
- Check `node_level_level_check`: `CHECK ((level >= 0))`
- Index `node_level_section_name_id_9c0e5bf8`: `btree (section_name_id)`
- Trigger `node_level_kind_check`: `node_level_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('node', 'node_id', 'kind', '{jagged_array,derived}')`

#### `reference_node` (REFERENCE_NODE)

Migration 0003. Comment: NODE subtype; node.kind must be 'reference' (deferred trigger).

| Column                  | Type      | Null     | Default | Comment                                                                                                                                                                                     |
| ----------------------- | --------- | -------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `node_id`               | integer   | not null |         |                                                                                                                                                                                             |
| `address_number`        | integer   | null     |         | explicit number among numbered siblings                                                                                                                                                     |
| `child_address_type`    | text      | null     |         | set on a parent of numbered children                                                                                                                                                        |
| `has_base_section_list` | boolean   | not null | `false` | list the base sections inside the range                                                                                                                                                     |
| `end_chunk_id`          | integer   | null     |         | resolved range, derived; null when the range has no text                                                                                                                                    |
| `start_chunk_id`        | integer   | null     |         | resolved range, derived from the target and addresses (and the start-only and named-section rulings); null when the range has no text                                                       |
| `target_node_id`        | integer   | not null |         | the node the written ref names; with null addresses, the whole node (98 schema, 77 jagged-array)                                                                                            |
| `target_structure_id`   | integer   | null     |         | may belong to another work                                                                                                                                                                  |
| `child_numbering`       | jsonb     | null     |         | a numbered leaf's startingAddress / addresses / skipped_addresses verbatim (null when none): the clients number the children from this encoding; address_number holds the resulting numbers |
| `section_names`         | text[]    | null     |         | the leaf's sectionNames verbatim (null when Mongo has none); not derivable                                                                                                                  |
| `end_address`           | integer[] | null     |         | the written ref's end, the same length as start_address                                                                                                                                     |
| `start_address`         | integer[] | null     |         | the written ref's start: displayed address numbers at the depth it was written (null: the whole target node); with end_address, the data of the entry                                       |

- Primary key: `PRIMARY KEY (node_id)`
- FK: `FOREIGN KEY (end_chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (node_id) REFERENCES node(node_id)`
- FK: `FOREIGN KEY (start_chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (target_node_id) REFERENCES node(node_id)`
- FK: `FOREIGN KEY (target_structure_id) REFERENCES structure(structure_id)`
- Check `reference_node_address_pair`: `CHECK ((((end_address IS NULL) AND (start_address IS NULL)) OR ((end_address IS NOT NULL) AND ( CASE WHEN (end_address IS NULL) THEN NULL::integer ELSE COALESCE(array_length(end_address, 1), 0) END = CASE WHEN (start_address IS NULL) THEN NULL::integer ELSE COALESCE(array_length(start_address, 1), 0) END) AND (start_address IS NOT NULL) AND ( CASE WHEN (start_address IS NULL) THEN NULL::integer ELSE COALESCE(array_length(start_address, 1), 0) END >= 1))))`
- Check `reference_node_chunk_range_both_or_neither`: `CHECK ((((end_chunk_id IS NULL) AND (start_chunk_id IS NULL)) OR ((end_chunk_id IS NOT NULL) AND (start_chunk_id IS NOT NULL))))`
- Index `reference_node_end_chunk_id_c6be3586`: `btree (end_chunk_id)`
- Index `reference_node_start_chunk_id_10a8ec75`: `btree (start_chunk_id)`
- Index `reference_node_target_node_id_f9b7d5ef`: `btree (target_node_id)`
- Index `reference_node_target_structure_id_956d1cef`: `btree (target_structure_id)`
- Trigger `reference_node_kind_check`: `reference_node_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('node', 'node_id', 'kind', '{reference}')`

#### `dictionary_node` (DICTIONARY_NODE)

Migration 0003. Comment: NODE subtype; node.kind must be 'dictionary' (deferred trigger).

| Column         | Type    | Null     | Default | Comment                                                                               |
| -------------- | ------- | -------- | ------- | ------------------------------------------------------------------------------------- |
| `node_id`      | integer | not null |         |                                                                                       |
| `lexicon_id`   | integer | not null |         |                                                                                       |
| `first_word`   | text    | null     |         | Mongo firstWord verbatim; checked against entry order                                 |
| `headword_map` | jsonb   | null     |         | Mongo headwordMap verbatim: [letter, ref] per letter section; checked against entries |
| `last_word`    | text    | null     |         | Mongo lastWord verbatim; checked against entry order                                  |

- Primary key: `PRIMARY KEY (node_id)`
- FK: `FOREIGN KEY (lexicon_id) REFERENCES lexicon(lexicon_id)`
- FK: `FOREIGN KEY (node_id) REFERENCES node(node_id)`
- Index `dictionary_node_lexicon_id_bdc9818a`: `btree (lexicon_id)`
- Trigger `dictionary_node_kind_check`: `dictionary_node_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('node', 'node_id', 'kind', '{dictionary}')`

#### `lexicon` (LEXICON)

Migration 0003.

| Column       | Type    | Null     | Default    | Comment                                                        |
| ------------ | ------- | -------- | ---------- | -------------------------------------------------------------- |
| `lexicon_id` | integer | not null | `identity` |                                                                |
| `name`       | text    | not null |            |                                                                |
| `metadata`   | jsonb   | null     |            | language, to_language, source, attribution, text_categories... |
| `edition_id` | integer | null     |            | the edition entries are served under                           |
| `work_id`    | integer | null     |            | null for Strong's and Halachic Terminology                     |

- Primary key: `PRIMARY KEY (lexicon_id)`
- Unique `lexicon_name_key`: `UNIQUE (name)`
- FK: `FOREIGN KEY (edition_id) REFERENCES edition(edition_id)`
- FK: `FOREIGN KEY (work_id) REFERENCES work(work_id)`
- Index `lexicon_edition_id_38ef4f28`: `btree (edition_id)`
- Index `lexicon_work_id_3cfff9ea`: `btree (work_id)`

#### `lexicon_entry` (LEXICON_ENTRY)

Migration 0003.

| Column             | Type    | Null     | Default    | Comment                                                                      |
| ------------------ | ------- | -------- | ---------- | ---------------------------------------------------------------------------- |
| `lexicon_entry_id` | integer | not null | `identity` |                                                                              |
| `segment_count`    | integer | null     |            | written by the renderer; null when there is no chunk                         |
| `headword`         | text    | not null |            | as stored, homograph superscripts included                                   |
| `ref_headword`     | text    | null     |            | the headword as refs use it; unique per lexicon; null when there is no chunk |
| `content`          | jsonb   | null     |            | senses tree and the remaining fields                                         |
| `first_chunk_id`   | integer | null     |            | unique; segment 1 of the entry; null for Strong's and Halachic Terminology   |
| `lexicon_id`       | integer | not null |            |                                                                              |

- Primary key: `PRIMARY KEY (lexicon_entry_id)`
- Unique `lexicon_entry_first_chunk_id_key`: `UNIQUE (first_chunk_id)`
- Unique `lexicon_entry_ref_headword_key`: `UNIQUE (lexicon_id, ref_headword)`
- FK: `FOREIGN KEY (first_chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (lexicon_id) REFERENCES lexicon(lexicon_id)`
- Check `lexicon_entry_chunk_iff_ref_headword_and_count`: `CHECK ((((first_chunk_id IS NULL) AND (ref_headword IS NULL) AND (segment_count IS NULL)) OR ((first_chunk_id IS NOT NULL) AND (ref_headword IS NOT NULL) AND (segment_count IS NOT NULL))))`
- Check `lexicon_entry_segment_count_check`: `CHECK ((segment_count >= 1))`
- Index `lexicon_entry_lexicon_id_8278457a`: `btree (lexicon_id)`

#### `linker_term` (LINKER_TERM)

Migration 0003.

| Column | Type | Null     | Default | Comment |
| ------ | ---- | -------- | ------- | ------- |
| `slug` | text | not null |         |         |

- Primary key: `PRIMARY KEY (slug)`
- Trigger `linker_term_in_use_check`: `linker_term_in_use_check AFTER DELETE OR UPDATE OF slug ... EXECUTE FUNCTION text_model_check_linker_term_unused()`

#### `match_template` (MATCH_TEMPLATE)

Migration 0003.

| Column              | Type    | Null     | Default    | Comment                                |
| ------------------- | ------- | -------- | ---------- | -------------------------------------- |
| `match_template_id` | integer | not null | `identity` |                                        |
| `position`          | integer | null     |            |                                        |
| `match_scope`       | text    | null     |            | alone, any, or null                    |
| `term_slugs`        | text[]  | not null |            | checked by trigger against LINKER_TERM |
| `category_id`       | integer | null     |            | exactly one owner (9 rows)             |
| `node_id`           | integer | null     |            | exactly one owner                      |
| `passage_id`        | integer | null     |            | exactly one owner                      |

- Primary key: `PRIMARY KEY (match_template_id)`
- FK: `FOREIGN KEY (category_id) REFERENCES category(category_id)`
- FK: `FOREIGN KEY (node_id) REFERENCES node(node_id)`
- FK: `FOREIGN KEY (passage_id) REFERENCES passage(passage_id)`
- Check `match_template_exactly_one_owner`: `CHECK ((((category_id IS NULL) AND (node_id IS NOT NULL) AND (passage_id IS NULL)) OR ((category_id IS NOT NULL) AND (node_id IS NULL) AND (passage_id IS NULL)) OR ((category_id IS NULL) AND (node_id IS NULL) AND (passage_id IS NOT NULL))))`
- Check `match_template_scope_check`: `CHECK ((match_scope = ANY (ARRAY['alone'::text, 'any'::text])))`
- Index `match_template_category_id_990d252d`: `btree (category_id)`
- Index `match_template_node_id_57157795`: `btree (node_id)`
- Index `match_template_passage_id_58257c79`: `btree (passage_id)`
- Trigger `match_template_term_slugs_check`: `match_template_term_slugs_check AFTER INSERT OR UPDATE OF term_slugs ... EXECUTE FUNCTION text_model_check_match_template_terms()`

#### `ref_context_mutation` (REF_CONTEXT_MUTATION)

Migration 0003. Comment: No key in the diagram; primary key (node_id, position) chosen by the schema.

| Column         | Type    | Null     | Default | Comment     |
| -------------- | ------- | -------- | ------- | ----------- |
| `position`     | integer | not null |         |             |
| `operation`    | text    | not null |         | swap or add |
| `input_terms`  | text[]  | null     |         |             |
| `output_terms` | text[]  | null     |         |             |
| `node_id`      | integer | not null |         |             |

- Primary key: `PRIMARY KEY (node_id, "position")`
- FK: `FOREIGN KEY (node_id) REFERENCES node(node_id)`
- Check `ref_context_mutation_operation_check`: `CHECK ((operation = ANY (ARRAY['swap'::text, 'add'::text])))`

### 3. Chunks, placements, editions, strings, inline markup, history

#### `chunk` (CHUNK)

Migration 0003.

| Column     | Type    | Null     | Default    | Comment |
| ---------- | ------- | -------- | ---------- | ------- |
| `chunk_id` | integer | not null | `identity` |         |
| `work_id`  | integer | not null |            |         |

- Primary key: `PRIMARY KEY (chunk_id)`
- FK: `FOREIGN KEY (work_id) REFERENCES work(work_id)`
- Index `chunk_work_id_d5cae1b5`: `btree (work_id)`

#### `placement` (PLACEMENT)

Migration 0003.

| Column            | Type      | Null     | Default    | Comment                            |
| ----------------- | --------- | -------- | ---------- | ---------------------------------- |
| `placement_id`    | integer   | not null | `identity` |                                    |
| `address_numbers` | integer[] | not null |            | the displayed address (Decided 37) |
| `ordinal`         | bigint    | not null |            | global sort value                  |
| `chunk_id`        | integer   | not null |            |                                    |
| `node_id`         | integer   | not null |            |                                    |
| `structure_id`    | integer   | not null |            |                                    |

- Primary key: `PRIMARY KEY (placement_id)`
- FK: `FOREIGN KEY (chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (node_id) REFERENCES node(node_id)`
- FK: `FOREIGN KEY (structure_id) REFERENCES structure(structure_id)`
- Index `placement_chunk_id_2650950f`: `btree (chunk_id)`
- Index `placement_node_address`: `btree (node_id, address_numbers)`
- Index `placement_structure_ordinal`: `btree (structure_id, ordinal)`

#### `edition` (EDITION)

Migration 0003.

| Column                       | Type    | Null     | Default    | Comment                                                       |
| ---------------------------- | ------- | -------- | ---------- | ------------------------------------------------------------- |
| `edition_id`                 | integer | not null | `identity` |                                                               |
| `edition_key`                | text    | not null |            | the edition-identity key: actualLanguage                      | versionTitle[ | work=... | family=...] |
| `title`                      | text    | not null |            | versionTitle; not unique with language (owner decisions)      |
| `language`                   | text    | not null |            | actualLanguage                                                |
| `language_family_name`       | text    | null     |            | Mongo languageFamilyName where not derivable; null = derived  |
| `title_he`                   | text    | null     |            |                                                               |
| `short_title`                | text    | null     |            |                                                               |
| `short_title_he`             | text    | null     |            |                                                               |
| `direction`                  | text    | null     |            | rtl or ltr                                                    |
| `license`                    | text    | null     |            |                                                               |
| `origin_url`                 | text    | null     |            | versionSource                                                 |
| `origin_url_he`              | text    | null     |            | 63 versions                                                   |
| `purchase_url`               | text    | null     |            |                                                               |
| `purchase_image_url`         | text    | null     |            |                                                               |
| `description`                | text    | null     |            |                                                               |
| `description_he`             | text    | null     |            |                                                               |
| `is_digitized_by_sefaria`    | boolean | null     |            |                                                               |
| `dibbur_hamatchil_close`     | text    | null     |            | text closing the bold dibbur hamatchil; null uses the default |
| `dibbur_hamatchil_separator` | text    | null     |            | text after the bold; null uses the default                    |

- Primary key: `PRIMARY KEY (edition_id)`
- Unique `edition_edition_key_key`: `UNIQUE (edition_key)`
- Check `edition_direction_check`: `CHECK ((direction = ANY (ARRAY['rtl'::text, 'ltr'::text])))`

#### `edition_work` (EDITION_WORK)

Migration 0003.

| Column                       | Type    | Null     | Default                      | Comment                                                                               |
| ---------------------------- | ------- | -------- | ---------------------------- | ------------------------------------------------------------------------------------- |
| `public_id`                  | text    | not null | `text_model_new_object_id()` | the Mongo version id; shown by version_status_api                                     |
| `is_primary_edition`         | boolean | not null | `false`                      | at least one per work                                                                 |
| `priority`                   | numeric | null     |                              | site setting                                                                          |
| `is_locked`                  | boolean | not null | `false`                      | site setting, status = locked                                                         |
| `is_original_language`       | boolean | null     |                              | the work's language of composition, not a translation; API isSource; differs per work |
| `creation_method`            | text    | null     |                              | 8 versions                                                                            |
| `has_manual_citation_links`  | boolean | null     |                              |                                                                                       |
| `origin_url`                 | text    | null     |                              | override, null means the edition value                                                |
| `purchase_url`               | text    | null     |                              | override                                                                              |
| `purchase_image_url`         | text    | null     |                              | override                                                                              |
| `description`                | text    | null     |                              | override                                                                              |
| `description_he`             | text    | null     |                              | override                                                                              |
| `title_he`                   | text    | null     |                              | override                                                                              |
| `license`                    | text    | null     |                              | override                                                                              |
| `is_digitized_by_sefaria`    | boolean | null     |                              | override                                                                              |
| `short_title`                | text    | null     |                              | override                                                                              |
| `origin_url_he`              | text    | null     |                              | override                                                                              |
| `short_title_he`             | text    | null     |                              | override                                                                              |
| `edition_id`                 | integer | not null |                              |                                                                                       |
| `work_id`                    | integer | not null |                              |                                                                                       |
| `dibbur_hamatchil_close`     | text    | null     |                              | override of the edition's dibbur hamatchil pair for this work; null inherits          |
| `dibbur_hamatchil_separator` | text    | null     |                              | override, set together with dibbur_hamatchil_close; null inherits                     |

- Primary key: `PRIMARY KEY (edition_id, work_id)`
- Unique `edition_work_public_id_key`: `UNIQUE (public_id)`
- FK: `FOREIGN KEY (edition_id) REFERENCES edition(edition_id)`
- FK: `FOREIGN KEY (work_id) REFERENCES work(work_id)`
- Check `edition_work_dh_pair_both_or_neither`: `CHECK ((((dibbur_hamatchil_close IS NULL) AND (dibbur_hamatchil_separator IS NULL)) OR ((dibbur_hamatchil_close IS NOT NULL) AND (dibbur_hamatchil_separator IS NOT NULL))))`
- Index `edition_work_work_id_a5a04552`: `btree (work_id)`

#### `chunk_edition` (CHUNK_EDITION)

Migration 0003.

| Column             | Type      | Null     | Default | Comment                                         |
| ------------------ | --------- | -------- | ------- | ----------------------------------------------- |
| `string_ids`       | integer[] | not null |         | STRING ids in order; not checked against STRING |
| `string_separator` | text      | null     |         |                                                 |
| `chunk_id`         | integer   | not null |         |                                                 |
| `edition_id`       | integer   | not null |         |                                                 |

- Primary key: `PRIMARY KEY (chunk_id, edition_id)`
- FK: `FOREIGN KEY (chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (edition_id) REFERENCES edition(edition_id)`
- Index `chunk_edition_edition_id_e7ce3c6d`: `btree (edition_id)`

#### `string` (STRING)

Migration 0003.

| Column             | Type    | Null     | Default    | Comment                                                          |
| ------------------ | ------- | -------- | ---------- | ---------------------------------------------------------------- |
| `string_id`        | integer | not null | `identity` |                                                                  |
| `plain_text`       | text    | not null |            | plain text without markup; the body when dibbur_hamatchil is set |
| `dibbur_hamatchil` | text    | null     |            | dibbur hamatchil as plain text; null when not split              |
| `raw_html`         | text    | null     |            | fallback when markup does not round-trip                         |

- Primary key: `PRIMARY KEY (string_id)`

#### `string_style` (STRING_STYLE)

Migration 0003.

| Column            | Type    | Null     | Default    | Comment                                                              |
| ----------------- | ------- | -------- | ---------- | -------------------------------------------------------------------- |
| `string_style_id` | bigint  | not null | `identity` |                                                                      |
| `char_start`      | integer | not null |            |                                                                      |
| `char_end`        | integer | not null |            | equals char_start for line_break and image                           |
| `position`        | integer | not null |            | document order                                                       |
| `depth`           | integer | not null |            | nesting level                                                        |
| `style`           | text    | not null |            | semantic: bold, italic, direction, css_class, raw_run...             |
| `html_attrs`      | jsonb   | null     |            | image src and alt; dir value; the verbatim class of a css_class row  |
| `tag_raw`         | text    | null     |            | source tag when not the canonical one, e.g. strong, em, B            |
| `html_attrs_raw`  | text    | null     |            | source attribute text when not canonical; the source run for raw_run |
| `is_unclosed`     | boolean | not null | `false`    | tag never closed in the source                                       |
| `string_id`       | integer | not null |            |                                                                      |

- Primary key: `PRIMARY KEY (string_style_id)`
- FK: `FOREIGN KEY (string_id) REFERENCES string(string_id)`
- Check `string_style_point_styles_check`: `CHECK (((NOT (style = ANY (ARRAY['line_break'::text, 'image'::text]))) OR (char_end = char_start)))`
- Index `string_style_string_id_342867d2`: `btree (string_id)`

#### `string_footnote` (STRING_FOOTNOTE)

Migration 0003.

| Column               | Type    | Null     | Default    | Comment                                                      |
| -------------------- | ------- | -------- | ---------- | ------------------------------------------------------------ |
| `string_footnote_id` | bigint  | not null | `identity` |                                                              |
| `char_start`         | integer | not null |            |                                                              |
| `position`           | integer | not null |            |                                                              |
| `depth`              | integer | not null |            |                                                              |
| `marker_label`       | text    | null     |            | stored as written, often not a digit; null for a body only   |
| `html_attrs_raw`     | text    | null     |            | source attributes when not canonical, e.g. class endFootnote |
| `body_string_id`     | integer | null     |            | the note text, a STRING of its own; null for a marker only   |
| `string_id`          | integer | not null |            |                                                              |

- Primary key: `PRIMARY KEY (string_footnote_id)`
- Unique `string_footnote_body_string_id_key`: `UNIQUE (body_string_id)`
- FK: `FOREIGN KEY (body_string_id) REFERENCES string(string_id)`
- FK: `FOREIGN KEY (string_id) REFERENCES string(string_id)`
- Check `string_footnote_marker_or_body`: `CHECK ((NOT ((body_string_id IS NULL) AND (marker_label IS NULL))))`
- Index `string_footnote_string_id_073992ba`: `btree (string_id)`

#### `string_marker` (STRING_MARKER)

Migration 0003.

| Column             | Type    | Null     | Default    | Comment                           |
| ------------------ | ------- | -------- | ---------- | --------------------------------- |
| `string_marker_id` | bigint  | not null | `identity` |                                   |
| `char_start`       | integer | not null |            |                                   |
| `char_end`         | integer | not null |            | equals char_start for a point     |
| `position`         | integer | not null |            |                                   |
| `depth`            | integer | not null |            |                                   |
| `kind`             | text    | not null |            | commentator, page_break, citation |
| `marker_data`      | jsonb   | null     |            | commentator and order and label   |
| `html_attrs_raw`   | text    | null     |            |                                   |
| `string_id`        | integer | not null |            |                                   |
| `target_anchor_id` | integer | null     |            | citation target, at most one      |
| `target_chunk_id`  | integer | null     |            | citation target, at most one      |

- Primary key: `PRIMARY KEY (string_marker_id)`
- FK: `FOREIGN KEY (string_id) REFERENCES string(string_id)`
- FK: `FOREIGN KEY (target_anchor_id) REFERENCES anchor(anchor_id)`
- FK: `FOREIGN KEY (target_chunk_id) REFERENCES chunk(chunk_id)`
- Check `string_marker_at_most_one_target`: `CHECK ((((target_anchor_id IS NULL) AND (target_chunk_id IS NOT NULL)) OR ((target_anchor_id IS NOT NULL) AND (target_chunk_id IS NULL)) OR ((target_anchor_id IS NULL) AND (target_chunk_id IS NULL))))`
- Check `string_marker_kind_check`: `CHECK ((kind = ANY (ARRAY['commentator'::text, 'page_break'::text, 'citation'::text])))`
- Check `string_marker_target_only_for_citation`: `CHECK (((kind = 'citation'::text) OR ((target_anchor_id IS NULL) AND (target_chunk_id IS NULL))))`
- Index `string_marker_string_id_15083c1a`: `btree (string_id)`
- Index `string_marker_target_anchor_id_18fbd013`: `btree (target_anchor_id)`
- Index `string_marker_target_chunk_id_1e5dad0e`: `btree (target_chunk_id)`

#### `chunk_edition_history` (CHUNK_EDITION_HISTORY)

Migration 0003.

| Column                     | Type                     | Null     | Default    | Comment                                                    |
| -------------------------- | ------------------------ | -------- | ---------- | ---------------------------------------------------------- |
| `chunk_edition_history_id` | bigint                   | not null | `identity` |                                                            |
| `string_ids`               | integer[]                | null     |            | null on legacy rows                                        |
| `valid_from`               | timestamp with time zone | not null |            |                                                            |
| `valid_to`                 | timestamp with time zone | null     |            | null while current                                         |
| `user_id`                  | integer                  | null     |            | Django auth user id; no foreign key (users live elsewhere) |
| `operation`                | text                     | not null |            | add, edit or revert; today's rev_type                      |
| `change_method`            | text                     | null     |            |                                                            |
| `message`                  | text                     | null     |            |                                                            |
| `legacy_revert_patch`      | text                     | null     |            | legacy rows only                                           |
| `chunk_id`                 | integer                  | not null |            |                                                            |
| `edition_id`               | integer                  | not null |            |                                                            |

- Primary key: `PRIMARY KEY (chunk_edition_history_id)`
- FK: `FOREIGN KEY (chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (edition_id) REFERENCES edition(edition_id)`
- Check `chunk_edition_history_operation_check`: `CHECK ((operation = ANY (ARRAY['add'::text, 'edit'::text, 'revert'::text])))`
- Index `chunk_edition_history_chunk_id_c270ce9d`: `btree (chunk_id)`
- Index `chunk_edition_history_edition_id_524317f8`: `btree (edition_id)`
- Unique index `chunk_edition_history_one_current`: `btree (chunk_id, edition_id) WHERE (valid_to IS NULL)`

#### `change_log` (CHANGE_LOG)

Migration 0003.

| Column          | Type                     | Null     | Default    | Comment                                                               |
| --------------- | ------------------------ | -------- | ---------- | --------------------------------------------------------------------- |
| `change_log_id` | bigint                   | not null | `identity` |                                                                       |
| `entity_type`   | text                     | not null |            | index, link, note, category, term, topic, lexicon entry...            |
| `entity_key`    | text                     | not null |            | public_id where the entity has one, else row id; title on legacy rows |
| `user_id`       | integer                  | null     |            | Django auth user id; no foreign key                                   |
| `changed_at`    | timestamp with time zone | not null |            |                                                                       |
| `operation`     | text                     | not null |            | add, edit or delete                                                   |
| `change_method` | text                     | null     |            |                                                                       |
| `old_values`    | jsonb                    | null     |            |                                                                       |
| `new_values`    | jsonb                    | null     |            |                                                                       |

- Primary key: `PRIMARY KEY (change_log_id)`
- Check `change_log_operation_check`: `CHECK ((operation = ANY (ARRAY['add'::text, 'edit'::text, 'delete'::text])))`

### 4. Anchors, links, passages, address aliases

#### `anchor` (ANCHOR)

Migration 0003.

| Column           | Type      | Null     | Default    | Comment                              |
| ---------------- | --------- | -------- | ---------- | ------------------------------------ |
| `anchor_id`      | integer   | not null | `identity` |                                      |
| `ordinal_range`  | int8range | null     |            | either start/end/interval or node_id |
| `kind`           | text      | not null |            | range, section, node                 |
| `end_chunk_id`   | integer   | null     |            | either start/end/interval or node_id |
| `start_chunk_id` | integer   | null     |            | either start/end/interval or node_id |
| `node_id`        | integer   | null     |            | either start/end/interval or node_id |
| `structure_id`   | integer   | not null |            |                                      |

- Primary key: `PRIMARY KEY (anchor_id)`
- FK: `FOREIGN KEY (end_chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (node_id) REFERENCES node(node_id)`
- FK: `FOREIGN KEY (start_chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (structure_id) REFERENCES structure(structure_id)`
- Check `anchor_kind_check`: `CHECK ((kind = ANY (ARRAY['range'::text, 'section'::text, 'node'::text])))`
- Check `anchor_kind_node_iff_node_id`: `CHECK ((((kind = 'node'::text) AND (node_id IS NOT NULL)) OR ((NOT (kind = 'node'::text)) AND (node_id IS NULL))))`
- Check `anchor_range_or_node`: `CHECK ((((end_chunk_id IS NOT NULL) AND (node_id IS NULL) AND (ordinal_range IS NOT NULL) AND (start_chunk_id IS NOT NULL)) OR ((end_chunk_id IS NULL) AND (node_id IS NOT NULL) AND (ordinal_range IS NULL) AND (start_chunk_id IS NULL))))`
- Index `anchor_end_chunk_id_4bc664db`: `btree (end_chunk_id)`
- Index `anchor_node_id_ef957964`: `btree (node_id)`
- Index `anchor_ordinal_range_gist`: `gist (ordinal_range)`
- Index `anchor_start_chunk_id_4d738721`: `btree (start_chunk_id)`
- Index `anchor_structure_id_dcfe398f`: `btree (structure_id)`

#### `passage` (PASSAGE)

Migration 0003.

| Column        | Type    | Null     | Default    | Comment                        |
| ------------- | ------- | -------- | ---------- | ------------------------------ |
| `passage_id`  | integer | not null | `identity` |                                |
| `type`        | text    | null     |            | Sugya, Mishnah, biblical-story |
| `source_name` | text    | null     |            |                                |
| `anchor_id`   | integer | not null |            |                                |

- Primary key: `PRIMARY KEY (passage_id)`
- Unique `passage_anchor_id_key`: `UNIQUE (anchor_id)`
- FK: `FOREIGN KEY (anchor_id) REFERENCES anchor(anchor_id)`

#### `link_type` (LINK_TYPE)

Migration 0003.

| Column         | Type    | Null     | Default    | Comment                                        |
| -------------- | ------- | -------- | ---------- | ---------------------------------------------- |
| `link_type_id` | integer | not null | `identity` |                                                |
| `slug`         | text    | not null |            | 20 values after the merges; 27 spellings today |

- Primary key: `PRIMARY KEY (link_type_id)`
- Unique `link_type_slug_key`: `UNIQUE (slug)`

#### `link` (LINK)

Migration 0003. Comment: Unique over the link's two ordered targets: deferred trigger link_end_unique_targets on LINK_END.

| Column                | Type    | Null     | Default    | Comment                                                                                               |
| --------------------- | ------- | -------- | ---------- | ----------------------------------------------------------------------------------------------------- |
| `link_id`             | integer | not null | `identity` |                                                                                                       |
| `is_auto_generated`   | boolean | not null | `false`    |                                                                                                       |
| `generated_by`        | text    | null     |            | key for bulk delete and rebuild                                                                       |
| `score`               | numeric | null     |            |                                                                                                       |
| `is_inline_citation`  | boolean | not null | `false`    |                                                                                                       |
| `inline_marker`       | jsonb   | null     |            |                                                                                                       |
| `display_rule`        | text    | null     |            | ranges across structures (paper s.11)                                                                 |
| `found_in_edition_id` | integer | null     |            | the edition whose text the citation was found in; today's source_text_oid; provenance, not a link end |
| `link_type_id`        | integer | null     |            | nullable: null is a plain citation link                                                               |

- Primary key: `PRIMARY KEY (link_id)`
- FK: `FOREIGN KEY (found_in_edition_id) REFERENCES edition(edition_id)`
- FK: `FOREIGN KEY (link_type_id) REFERENCES link_type(link_type_id)`
- Index `link_found_in_edition_id_fe092176`: `btree (found_in_edition_id)`
- Index `link_link_type_id_3c280537`: `btree (link_type_id)`

#### `link_end` (LINK_END)

Migration 0003.

| Column        | Type    | Null     | Default    | Comment                             |
| ------------- | ------- | -------- | ---------- | ----------------------------------- |
| `link_end_id` | integer | not null | `identity` |                                     |
| `position`    | integer | not null |            | 0 or 1, keeps today's order         |
| `role`        | text    | null     |            | nullable; no source data            |
| `anchor_id`   | integer | null     |            | exactly one of chunk_id / anchor_id |
| `chunk_id`    | integer | null     |            | exactly one of chunk_id / anchor_id |
| `link_id`     | integer | not null |            |                                     |

- Primary key: `PRIMARY KEY (link_end_id)`
- Unique `link_end_link_position_key`: `UNIQUE (link_id, "position")`
- FK: `FOREIGN KEY (anchor_id) REFERENCES anchor(anchor_id)`
- FK: `FOREIGN KEY (chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (link_id) REFERENCES link(link_id)`
- Check `link_end_exactly_one_target`: `CHECK ((((anchor_id IS NULL) AND (chunk_id IS NOT NULL)) OR ((anchor_id IS NOT NULL) AND (chunk_id IS NULL))))`
- Check `link_end_position_check`: `CHECK (("position" = ANY (ARRAY[0, 1])))`
- Index `link_end_anchor_id_b268455f`: `btree (anchor_id)`
- Index `link_end_chunk_id_2c895829`: `btree (chunk_id)`
- Trigger `link_end_unique_targets`: `link_end_unique_targets AFTER INSERT OR UPDATE OF link_id, chunk_id, anchor_id ... EXECUTE FUNCTION text_model_check_link_unique()`

#### `link_end_detail` (LINK_END_DETAIL)

Migration 0003.

| Column             | Type    | Null     | Default | Comment                            |
| ------------------ | ------- | -------- | ------- | ---------------------------------- |
| `link_end_id`      | integer | not null |         |                                    |
| `start_offset`     | integer | null     |         |                                    |
| `end_offset`       | integer | null     |         |                                    |
| `offset_unit`      | text    | null     |         | char or word                       |
| `edition_selector` | text    | null     |         | essay links: ALL, NONE, or a title |
| `display_text_en`  | text    | null     |         |                                    |
| `display_text_he`  | text    | null     |         |                                    |
| `edition_id`       | integer | null     |         |                                    |

- Primary key: `PRIMARY KEY (link_end_id)`
- FK: `FOREIGN KEY (edition_id) REFERENCES edition(edition_id)`
- FK: `FOREIGN KEY (link_end_id) REFERENCES link_end(link_end_id)`
- Check `link_end_detail_offset_unit_check`: `CHECK ((offset_unit = ANY (ARRAY['char'::text, 'word'::text])))`
- Index `link_end_detail_edition_id_a3e1226f`: `btree (edition_id)`

#### `address_alias` (ADDRESS_ALIAS)

Migration 0003. Comment: No key in the diagram; primary key (work_id, old_address) chosen by the schema.

| Column        | Type    | Null     | Default | Comment |
| ------------- | ------- | -------- | ------- | ------- |
| `old_address` | text    | not null |         |         |
| `new_address` | text    | not null |         |         |
| `work_id`     | integer | not null |         |         |

- Primary key: `PRIMARY KEY (work_id, old_address)`
- FK: `FOREIGN KEY (work_id) REFERENCES work(work_id)`

### 5. External resources

#### `external_resource` (EXTERNAL_RESOURCE)

Migration 0003.

| Column                 | Type    | Null     | Default    | Comment                                                      |
| ---------------------- | ------- | -------- | ---------- | ------------------------------------------------------------ |
| `external_resource_id` | integer | not null | `identity` |                                                              |
| `kind`                 | text    | not null |            | webpage, manuscript_page, media, ref_topic_link, note, guide |

- Primary key: `PRIMARY KEY (external_resource_id)`
- Check `external_resource_kind_check`: `CHECK ((kind = ANY (ARRAY['webpage'::text, 'manuscript_page'::text, 'media'::text, 'ref_topic_link'::text, 'note'::text, 'guide'::text])))`
- Trigger `external_resource_kind_in_use_check`: `AFTER UPDATE OF kind`, deferred: no target may keep another `resource_kind` (0025)

#### `resource_target` (RESOURCE_TARGET)

Migration 0003 (`resource_kind`: 0025).

| Column                 | Type    | Null     | Default    | Comment                                                                                            |
| ---------------------- | ------- | -------- | ---------- | -------------------------------------------------------------------------------------------------- |
| `resource_target_id`   | integer | not null | `identity` |                                                                                                    |
| `resource_kind`        | text    | not null |            | copy of external_resource.kind, for the indexes; equal to it (deferred triggers)                   |
| `position`             | integer | null     |            |                                                                                                    |
| `sheet_id`             | integer | null     |            | Sheet N and Sheet N:M targets; sheets stay in Mongo, no FK                                         |
| `sheet_node_number`    | integer | null     |            | with sheet_id; null for a whole sheet                                                              |
| `unresolved_ref`       | text    | null     |            | unparseable ref kept as written                                                                    |
| `start_offset`         | integer | null     |            | topic mentions: offset into STRING.plain_text                                                      |
| `end_offset`           | integer | null     |            | offset into STRING.plain_text; API converts back to HTML offsets                                   |
| `matched_text`         | text    | null     |            |                                                                                                    |
| `start_seconds`        | numeric | null     |            | media: fractional seconds into the audio file; API start_time; strings in Mongo, cast at migration |
| `end_seconds`          | numeric | null     |            | media: fractional seconds; API end_time; cast at migration                                         |
| `role`                 | text    | null     |            | e.g. cited commentary in a guide                                                                   |
| `anchor_id`            | integer | null     |            | exactly one of chunk, anchor, sheet or unresolved_ref                                              |
| `chunk_id`             | integer | null     |            | exactly one of chunk, anchor, sheet or unresolved_ref                                              |
| `edition_id`           | integer | null     |            | when the target is edition-specific                                                                |
| `external_resource_id` | integer | not null |            |                                                                                                    |

- Primary key: `PRIMARY KEY (resource_target_id)`
- FK: `FOREIGN KEY (anchor_id) REFERENCES anchor(anchor_id)`
- FK: `FOREIGN KEY (chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (edition_id) REFERENCES edition(edition_id)`
- FK: `FOREIGN KEY (external_resource_id) REFERENCES external_resource(external_resource_id)`
- Check `resource_target_exactly_one_target`: `CHECK ((((anchor_id IS NULL) AND (chunk_id IS NOT NULL) AND (sheet_id IS NULL) AND (unresolved_ref IS NULL)) OR ((anchor_id IS NOT NULL) AND (chunk_id IS NULL) AND (sheet_id IS NULL) AND (unresolved_ref IS NULL)) OR ((anchor_id IS NULL) AND (chunk_id IS NULL) AND (sheet_id IS NOT NULL) AND (unresolved_ref IS NULL)) OR ((anchor_id IS NULL) AND (chunk_id IS NULL) AND (sheet_id IS NULL) AND (unresolved_ref IS NOT NULL))))`
- Check `resource_target_sheet_node_needs_sheet`: `CHECK (((sheet_node_number IS NULL) OR (sheet_id IS NOT NULL)))`
- Index `resource_target_anchor_kind`: `btree (anchor_id, resource_kind) WHERE (anchor_id IS NOT NULL)` (0025)
- Index `resource_target_chunk_kind`: `btree (chunk_id, resource_kind) WHERE (chunk_id IS NOT NULL)` (0025)
- Index `resource_target_edition_id_c93f3478`: `btree (edition_id)`
- Index `resource_target_external_resource_id_60b47d06`: `btree (external_resource_id)`
- Index `resource_target_kind_unres`: `btree (resource_kind, unresolved_ref text_pattern_ops) WHERE (unresolved_ref IS NOT NULL)` (0025)
- Trigger `resource_target_kind_check`: `AFTER INSERT OR UPDATE OF external_resource_id, resource_kind`, deferred: `resource_kind` is the resource's `kind` (0025)

#### `website` (WEBSITE)

Migration 0003.

| Column                | Type                     | Null     | Default    | Comment                                            |
| --------------------- | ------------------------ | -------- | ---------- | -------------------------------------------------- |
| `website_id`          | integer                  | not null | `identity` |                                                    |
| `name`                | text                     | null     |            |                                                    |
| `domains`             | text[]                   | null     |            |                                                    |
| `is_allowlisted`      | boolean                  | null     |            |                                                    |
| `is_linker_installed` | boolean                  | null     |            |                                                    |
| `policy`              | jsonb                    | null     |            | bad_urls, normalization_rules, branding, selectors |
| `updated_at`          | timestamp with time zone | null     |            | Mongo lastUpdated                                  |

- Primary key: `PRIMARY KEY (website_id)`

#### `webpage` (WEBPAGE)

Migration 0003. Comment: EXTERNAL_RESOURCE subtype; external_resource.kind must be 'webpage' (deferred trigger).

| Column                 | Type                     | Null     | Default | Comment                                                                     |
| ---------------------- | ------------------------ | -------- | ------- | --------------------------------------------------------------------------- |
| `external_resource_id` | integer                  | not null |         |                                                                             |
| `url`                  | text                     | not null |         | unique, enforced on md5(url): URLs reach 23,400 bytes, over the btree limit |
| `title`                | text                     | null     |         |                                                                             |
| `description`          | text                     | null     |         |                                                                             |
| `updated_at`           | timestamp with time zone | null     |         |                                                                             |
| `linker_hits`          | integer                  | null     |         |                                                                             |
| `authors`              | text[]                   | null     |         |                                                                             |
| `type`                 | text                     | null     |         | article or null                                                             |
| `article_source`       | jsonb                    | null     |         |                                                                             |
| `website_id`           | integer                  | null     |         |                                                                             |

- Primary key: `PRIMARY KEY (external_resource_id)`
- FK: `FOREIGN KEY (external_resource_id) REFERENCES external_resource(external_resource_id)`
- FK: `FOREIGN KEY (website_id) REFERENCES website(website_id)`
- Check `webpage_type_check`: `CHECK ((type = 'article'::text))`
- Unique index `webpage_url_key`: `btree (md5(url))`
- Index `webpage_website_id_e217a86e`: `btree (website_id)`
- Trigger `webpage_kind_check`: `webpage_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('external_resource', 'external_resource_id', 'kind', '{webpage}')`

#### `manuscript` (MANUSCRIPT)

Migration 0003.

| Column           | Type    | Null     | Default    | Comment |
| ---------------- | ------- | -------- | ---------- | ------- |
| `manuscript_id`  | integer | not null | `identity` |         |
| `slug`           | text    | not null |            |         |
| `title`          | text    | null     |            |         |
| `title_he`       | text    | null     |            |         |
| `source_name`    | text    | null     |            |         |
| `description`    | text    | null     |            |         |
| `description_he` | text    | null     |            |         |
| `license`        | text    | null     |            |         |

- Primary key: `PRIMARY KEY (manuscript_id)`
- Unique `manuscript_slug_key`: `UNIQUE (slug)`

#### `manuscript_page` (MANUSCRIPT_PAGE)

Migration 0003. Comment: EXTERNAL_RESOURCE subtype; external_resource.kind must be 'manuscript_page' (deferred trigger).

| Column                 | Type    | Null     | Default | Comment                   |
| ---------------------- | ------- | -------- | ------- | ------------------------- |
| `external_resource_id` | integer | not null |         |                           |
| `page_key`             | text    | not null |         | unique with manuscript_id |
| `image_url`            | text    | null     |         |                           |
| `thumbnail_url`        | text    | null     |         |                           |
| `manuscript_id`        | integer | not null |         |                           |

- Primary key: `PRIMARY KEY (external_resource_id)`
- Unique `manuscript_page_manuscript_page_key_key`: `UNIQUE (manuscript_id, page_key)`
- FK: `FOREIGN KEY (external_resource_id) REFERENCES external_resource(external_resource_id)`
- FK: `FOREIGN KEY (manuscript_id) REFERENCES manuscript(manuscript_id)`
- Trigger `manuscript_page_kind_check`: `manuscript_page_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('external_resource', 'external_resource_id', 'kind', '{manuscript_page}')`

#### `media` (MEDIA)

Migration 0003. Comment: EXTERNAL_RESOURCE subtype; external_resource.kind must be 'media' (deferred trigger).

| Column                 | Type    | Null     | Default | Comment                                                        |
| ---------------------- | ------- | -------- | ------- | -------------------------------------------------------------- |
| `external_resource_id` | integer | not null |         |                                                                |
| `media_url`            | text    | null     |         |                                                                |
| `media_type`           | text    | null     |         | free-text genre, only Torah Reading today; not sent to clients |
| `source_name`          | text    | null     |         | API source                                                     |
| `source_name_he`       | text    | null     |         | API source_he                                                  |
| `source_site_url`      | text    | null     |         | API source_site                                                |
| `license`              | text    | null     |         |                                                                |
| `description`          | text    | null     |         |                                                                |
| `description_he`       | text    | null     |         |                                                                |

- Primary key: `PRIMARY KEY (external_resource_id)`
- FK: `FOREIGN KEY (external_resource_id) REFERENCES external_resource(external_resource_id)`
- Trigger `media_kind_check`: `media_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('external_resource', 'external_resource_id', 'kind', '{media}')`

#### `note` (NOTE)

Migration 0003. Comment: EXTERNAL_RESOURCE subtype; external_resource.kind must be 'note' (deferred trigger).

| Column                 | Type    | Null     | Default                      | Comment                                                                                 |
| ---------------------- | ------- | -------- | ---------------------------- | --------------------------------------------------------------------------------------- |
| `external_resource_id` | integer | not null |                              |                                                                                         |
| `public_id`            | text    | not null | `text_model_new_object_id()` | served as _id                                                                           |
| `owner_user_id`        | integer | null     |                              | Django auth user id; no foreign key                                                     |
| `is_public`            | boolean | not null | `false`                      |                                                                                         |
| `type`                 | text    | null     |                              |                                                                                         |
| `title`                | text    | null     |                              |                                                                                         |
| `body`                 | text    | null     |                              |                                                                                         |
| `highlighted_text`     | text    | null     |                              | nullable; Mongo anchorText, the quoted fragment the note is attached to; API anchorText |

- Primary key: `PRIMARY KEY (external_resource_id)`
- Unique `note_public_id_key`: `UNIQUE (public_id)`
- FK: `FOREIGN KEY (external_resource_id) REFERENCES external_resource(external_resource_id)`
- Trigger `note_kind_check`: `note_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('external_resource', 'external_resource_id', 'kind', '{note}')`

#### `guide` (GUIDE)

Migration 0003. Comment: EXTERNAL_RESOURCE subtype; external_resource.kind must be 'guide' (deferred trigger).

| Column                 | Type    | Null     | Default | Comment |
| ---------------------- | ------- | -------- | ------- | ------- |
| `external_resource_id` | integer | not null |         |         |
| `questions`            | jsonb   | null     |         |         |

- Primary key: `PRIMARY KEY (external_resource_id)`
- FK: `FOREIGN KEY (external_resource_id) REFERENCES external_resource(external_resource_id)`
- Trigger `guide_kind_check`: `guide_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('external_resource', 'external_resource_id', 'kind', '{guide}')`

### 6. Topics

#### `django_topics_topic` (TOPIC)

Migration 0002 (existing tables) / 0003.

| Column                     | Type    | Null     | Default    | Comment                                                                                            |
| -------------------------- | ------- | -------- | ---------- | -------------------------------------------------------------------------------------------------- |
| `slug`                     | text    | not null |            |                                                                                                    |
| `topic_id`                 | integer | not null | `identity` | replaces slug as the key (Decided 30)                                                              |
| `subclass`                 | text    | null     |            | null, person (1772) or author (530)                                                                |
| `description_en`           | text    | null     |            |                                                                                                    |
| `description_he`           | text    | null     |            |                                                                                                    |
| `category_description_en`  | text    | null     |            | 17; one-line blurb on the topic category card                                                      |
| `category_description_he`  | text    | null     |            |                                                                                                    |
| `is_description_published` | boolean | null     |            |                                                                                                    |
| `is_top_level`             | boolean | null     |            |                                                                                                    |
| `display_position`         | numeric | null     |            |                                                                                                    |
| `is_displayed`             | boolean | null     |            |                                                                                                    |
| `is_ambiguous`             | boolean | null     |            |                                                                                                    |
| `is_promotable`            | boolean | null     |            |                                                                                                    |
| `data_source_slug`         | text    | null     |            | 1319, all sefaria; API dataSource                                                                  |
| `parasha_name`             | text    | null     |            | 71, name in the parshiot calendar                                                                  |
| `parasha_anchor_id`        | integer | null     |            | 71, replaces ref en, he and url                                                                    |
| `portal_slug`              | text    | null     |            | 2, portals stay in Mongo                                                                           |
| `image_url`                | text    | null     |            |                                                                                                    |
| `image_caption_en`         | text    | null     |            |                                                                                                    |
| `image_caption_he`         | text    | null     |            |                                                                                                    |
| `secondary_image_url`      | text    | null     |            |                                                                                                    |
| `extra_properties`         | jsonb   | null     |            | source, dedup_needed, bonayich, properties of non-person topics                                    |
| `external_links`           | jsonb   | null     |            | wiki, Jewish Encyclopedia and NLI links: {kind: {url, data_source_slug}} (owner ruling 2026-11-26) |

- Primary key: `PRIMARY KEY (topic_id)`
- Unique `django_topics_topic_slug_key`: `UNIQUE (slug)`
- FK: `FOREIGN KEY (parasha_anchor_id) REFERENCES anchor(anchor_id)`
- Check `django_topics_topic_subclass_check`: `CHECK ((subclass = ANY (ARRAY['person'::text, 'author'::text])))`
- Index `django_topics_topic_parasha_anchor_id_idx`: `btree (parasha_anchor_id)`
- Index `django_topics_topic_slug_c1735ab3_like`: `btree (slug varchar_pattern_ops)`

#### `django_topics_topicpool` (TOPIC_POOL)

Migration 0002 (existing tables) / 0003.

| Column | Type                   | Null     | Default    | Comment |
| ------ | ---------------------- | -------- | ---------- | ------- |
| `id`   | integer                | not null | `identity` |         |
| `name` | character varying(255) | not null |            |         |

- Primary key: `PRIMARY KEY (id)`
- Unique `django_topics_topicpool_name_key`: `UNIQUE (name)`
- Index `django_topics_topicpool_name_2abcadb3_like`: `btree (name varchar_pattern_ops)`

#### `django_topics_topic_pools` (TOPIC_POOL_MEMBER)

Migration 0002 (existing tables) / 0003.

| Column         | Type    | Null     | Default    | Comment |
| -------------- | ------- | -------- | ---------- | ------- |
| `id`           | integer | not null | `identity` |         |
| `topicpool_id` | integer | not null |            |         |
| `topic_id`     | integer | not null |            |         |

- Primary key: `PRIMARY KEY (id)`
- Unique `django_topics_topic_pools_topic_id_topicpool_id_uniq`: `UNIQUE (topic_id, topicpool_id)`
- FK: `FOREIGN KEY (topic_id) REFERENCES django_topics_topic(topic_id)`
- FK: `FOREIGN KEY (topicpool_id) REFERENCES django_topics_topicpool(id)`
- Index `django_topics_topic_pools_topicpool_id_d12d70ad`: `btree (topicpool_id)`

#### `django_topics_topicoftheday` (TOPIC_OF_THE_DAY)

Migration 0002 (existing tables) / 0003.

| Column       | Type                 | Null     | Default    | Comment |
| ------------ | -------------------- | -------- | ---------- | ------- |
| `id`         | integer              | not null | `identity` |         |
| `start_date` | date                 | not null |            |         |
| `lang`       | character varying(2) | not null |            |         |
| `topic_id`   | integer              | not null |            |         |

- Primary key: `PRIMARY KEY (id)`
- Unique `django_topics_topicoftheday_topic_id_start_date_lang_uniq`: `UNIQUE (topic_id, start_date, lang)`
- FK: `FOREIGN KEY (topic_id) REFERENCES django_topics_topic(topic_id)`

#### `django_topics_seasonaltopic` (SEASONAL_TOPIC)

Migration 0002 (existing tables) / 0003.

| Column                        | Type                   | Null     | Default    | Comment |
| ----------------------------- | ---------------------- | -------- | ---------- | ------- |
| `id`                          | integer                | not null | `identity` |         |
| `start_date`                  | date                   | not null |            |         |
| `display_start_date_israel`   | date                   | null     |            |         |
| `display_end_date_israel`     | date                   | null     |            |         |
| `display_start_date_diaspora` | date                   | null     |            |         |
| `display_end_date_diaspora`   | date                   | null     |            |         |
| `display_date_prefix`         | character varying(255) | null     |            |         |
| `display_date_suffix`         | character varying(255) | null     |            |         |
| `lang`                        | character varying(2)   | not null |            |         |
| `topic_id`                    | integer                | not null |            |         |
| `secondary_topic_id`          | integer                | null     |            |         |

- Primary key: `PRIMARY KEY (id)`
- Unique `django_topics_seasonaltopic_topic_id_start_date_lang_uniq`: `UNIQUE (topic_id, start_date, lang)`
- FK: `FOREIGN KEY (secondary_topic_id) REFERENCES django_topics_topic(topic_id)`
- FK: `FOREIGN KEY (topic_id) REFERENCES django_topics_topic(topic_id)`
- Index `django_topics_seasonaltopic_secondary_topic_id_idx`: `btree (secondary_topic_id)`

#### `topic_title` (TOPIC_TITLE)

Migration 0002 (existing tables) / 0003.

| Column               | Type    | Null     | Default    | Comment            |
| -------------------- | ------- | -------- | ---------- | ------------------ |
| `topic_title_id`     | integer | not null | `identity` |                    |
| `language`           | text    | not null |            | en 41172, he 19275 |
| `title_text`         | text    | not null |            |                    |
| `is_primary`         | boolean | not null | `false`    |                    |
| `is_transliteration` | boolean | not null | `false`    | 1122               |
| `disambiguation`     | text    | null     |            | 1153               |
| `is_from_term`       | boolean | not null | `false`    | 79                 |
| `topic_id`           | integer | not null |            |                    |

- Primary key: `PRIMARY KEY (topic_title_id)`
- FK: `FOREIGN KEY (topic_id) REFERENCES django_topics_topic(topic_id)`
- Index `topic_title_topic_id_c20bd7a3`: `btree (topic_id)`

#### `topic_alt_id` (TOPIC_ALT_ID)

Migration 0002 (existing tables) / 0003.

| Column     | Type    | Null     | Default | Comment                                                                    |
| ---------- | ------- | -------- | ------- | -------------------------------------------------------------------------- |
| `scheme`   | text    | not null |         | _temp_id, _old_slug, old-person-key, wikidata, rav_rabi, bfo, _temp_toc_id |
| `value`    | text    | not null |         | rav_rabi is a bool today                                                   |
| `topic_id` | integer | not null |         |                                                                            |

- Primary key: `PRIMARY KEY (topic_id, scheme)`
- FK: `FOREIGN KEY (topic_id) REFERENCES django_topics_topic(topic_id)`

#### `person_topic` (PERSON_TOPIC)

Migration 0002 (existing tables) / 0003. Comment: TOPIC subtype; topic.subclass must be 'person' or 'author' (deferred trigger).

| Column                 | Type    | Null     | Default | Comment                      |
| ---------------------- | ------- | -------- | ------- | ---------------------------- |
| `topic_id`             | integer | not null |         | person and author topics     |
| `birth_year`           | integer | null     |         | 429                          |
| `death_year`           | integer | null     |         | 424                          |
| `birth_year_is_approx` | boolean | null     |         | 328                          |
| `death_year_is_approx` | boolean | null     |         | 327                          |
| `birth_place_key`      | text    | null     |         | 378, place stays in Mongo    |
| `death_place_key`      | text    | null     |         | 337                          |
| `era`                  | text    | null     |         | 513                          |
| `generation`           | text    | null     |         | 262                          |
| `sex`                  | text    | null     |         | 498                          |
| `bio_en`               | text    | null     |         | 433                          |
| `bio_he`               | text    | null     |         | 308                          |
| `property_sources`     | jsonb   | null     |         | data source of each property |

- Primary key: `PRIMARY KEY (topic_id)`
- FK: `FOREIGN KEY (topic_id) REFERENCES django_topics_topic(topic_id)`
- Trigger `person_topic_kind_check`: `person_topic_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('django_topics_topic', 'topic_id', 'subclass', '{person,author}')`

#### `topic_link_type` (TOPIC_LINK_TYPE)

Migration 0002 (existing tables) / 0003.

| Column                           | Type    | Null     | Default    | Comment                                                                     |
| -------------------------------- | ------- | -------- | ---------- | --------------------------------------------------------------------------- |
| `topic_link_type_id`             | integer | not null | `identity` |                                                                             |
| `slug`                           | text    | not null |            | 37 rows                                                                     |
| `inverse_slug`                   | text    | not null |            |                                                                             |
| `display_name_en`                | text    | null     |            |                                                                             |
| `display_name_he`                | text    | null     |            |                                                                             |
| `inverse_display_name_en`        | text    | null     |            |                                                                             |
| `inverse_display_name_he`        | text    | null     |            |                                                                             |
| `plural_display_name_en`         | text    | null     |            | 14                                                                          |
| `plural_display_name_he`         | text    | null     |            |                                                                             |
| `inverse_plural_display_name_en` | text    | null     |            | 12                                                                          |
| `inverse_plural_display_name_he` | text    | null     |            |                                                                             |
| `is_displayed`                   | boolean | null     |            |                                                                             |
| `is_inverse_displayed`           | boolean | null     |            |                                                                             |
| `is_group_related`               | boolean | null     |            | 15                                                                          |
| `is_inverse_group_related`       | boolean | null     |            | 13                                                                          |
| `dev_description`                | text    | null     |            | 0 rows, allowed by code                                                     |
| `alt_ids`                        | jsonb   | null     |            | bfo, 3 rows, both directions                                                |
| `scope`                          | jsonb   | null     |            | topics allowed at each end: {from: [slug], to: [slug]} (validFrom, validTo) |

- Primary key: `PRIMARY KEY (topic_link_type_id)`
- Unique `topic_link_type_inverse_slug_key`: `UNIQUE (inverse_slug)`
- Unique `topic_link_type_slug_key`: `UNIQUE (slug)`

#### `topic_data_source` (TOPIC_DATA_SOURCE)

Migration 0002 (existing tables) / 0003.

| Column                 | Type    | Null     | Default    | Comment                 |
| ---------------------- | ------- | -------- | ---------- | ----------------------- |
| `topic_data_source_id` | integer | not null | `identity` |                         |
| `slug`                 | text    | not null |            | 11 rows                 |
| `display_name_en`      | text    | null     |            |                         |
| `display_name_he`      | text    | null     |            |                         |
| `url`                  | text    | null     |            | 0 rows, allowed by code |
| `description`          | text    | null     |            | 0 rows, allowed by code |

- Primary key: `PRIMARY KEY (topic_data_source_id)`
- Unique `topic_data_source_slug_key`: `UNIQUE (slug)`

#### `topic_link` (TOPIC_LINK)

Migration 0002 (existing tables) / 0003.

| Column                 | Type    | Null     | Default    | Comment                                           |
| ---------------------- | ------- | -------- | ---------- | ------------------------------------------------- |
| `topic_link_id`        | integer | not null | `identity` | 31572 rows                                        |
| `generated_by`         | text    | null     |            | 17727                                             |
| `is_judgement_call`    | boolean | null     |            | 0 rows, allowed by code                           |
| `ranking_scores`       | jsonb   | null     |            | derived: tfidf, fromTfidf, toTfidf, linksInCommon |
| `from_topic_id`        | integer | null     |            | null only for an unmappable end (section 10)      |
| `to_topic_id`          | integer | null     |            | null only for an unmappable end (section 10)      |
| `topic_data_source_id` | integer | null     |            |                                                   |
| `topic_link_type_id`   | integer | not null |            |                                                   |

- Primary key: `PRIMARY KEY (topic_link_id)`
- FK: `FOREIGN KEY (from_topic_id) REFERENCES django_topics_topic(topic_id)`
- FK: `FOREIGN KEY (to_topic_id) REFERENCES django_topics_topic(topic_id)`
- FK: `FOREIGN KEY (topic_data_source_id) REFERENCES topic_data_source(topic_data_source_id)`
- FK: `FOREIGN KEY (topic_link_type_id) REFERENCES topic_link_type(topic_link_type_id)`
- Index `topic_link_from_topic_id_f8621f4a`: `btree (from_topic_id)`
- Index `topic_link_to_topic_id_a784784c`: `btree (to_topic_id)`
- Index `topic_link_topic_data_source_id_c15a5b83`: `btree (topic_data_source_id)`
- Index `topic_link_topic_link_type_id_6cccfd23`: `btree (topic_link_type_id)`

#### `ref_topic_link` (REF_TOPIC_LINK)

Migration 0002 (existing tables) / 0003. Comment: EXTERNAL_RESOURCE subtype; external_resource.kind must be 'ref_topic_link' (deferred trigger).

| Column                 | Type    | Null     | Default                      | Comment                                                                   |
| ---------------------- | ------- | -------- | ---------------------------- | ------------------------------------------------------------------------- |
| `external_resource_id` | integer | not null |                              | 788111 rows, target in RESOURCE_TARGET                                    |
| `public_id`            | text    | not null | `text_model_new_object_id()` | shown by the topic-prompts admin API                                      |
| `generated_by`         | text    | null     |                              | 117726                                                                    |
| `is_judgement_call`    | boolean | null     |                              | 27                                                                        |
| `curated_rank_en`      | integer | null     |                              | 15782                                                                     |
| `curated_rank_he`      | integer | null     |                              | 2178                                                                      |
| `editorial_position`   | numeric | null     |                              | 907                                                                       |
| `user_votes`           | numeric | null     |                              | 19432; 6029 fractional                                                    |
| `ranking_scores`       | jsonb   | null     |                              | derived: tfidf, pr, comp_date, order_id; sheet links: views, relevance... |
| `topic_id`             | integer | not null |                              | toTopic                                                                   |
| `topic_data_source_id` | integer | null     |                              |                                                                           |
| `topic_link_type_id`   | integer | not null |                              | mention 494514, about 292686, popular-writing-of 911                      |
| `unambiguous_topic_id` | integer | null     |                              | 45219                                                                     |
| `original_start_char`  | integer | null     |                              | Mongo charLevelData.startChar (HTML offset), kept only when not converted |
| `original_end_char`    | integer | null     |                              | Mongo charLevelData.endChar (HTML offset), kept only when not converted   |

- Primary key: `PRIMARY KEY (external_resource_id)`
- Unique `ref_topic_link_public_id_key`: `UNIQUE (public_id)`
- FK: `FOREIGN KEY (external_resource_id) REFERENCES external_resource(external_resource_id)`
- FK: `FOREIGN KEY (topic_data_source_id) REFERENCES topic_data_source(topic_data_source_id)`
- FK: `FOREIGN KEY (topic_id) REFERENCES django_topics_topic(topic_id)`
- FK: `FOREIGN KEY (topic_link_type_id) REFERENCES topic_link_type(topic_link_type_id)`
- FK: `FOREIGN KEY (unambiguous_topic_id) REFERENCES django_topics_topic(topic_id)`
- Index `ref_topic_link_topic_data_source_id_11844616`: `btree (topic_data_source_id)`
- Index `ref_topic_link_topic_id_7125412f`: `btree (topic_id)`
- Index `ref_topic_link_topic_link_type_id_4533f4bc`: `btree (topic_link_type_id)`
- Index `ref_topic_link_unambiguous_topic_id_afd96222`: `btree (unambiguous_topic_id)`
- Trigger `ref_topic_link_kind_check`: `ref_topic_link_kind_check AFTER INSERT OR UPDATE ... EXECUTE FUNCTION text_model_check_subtype_kind('external_resource', 'external_resource_id', 'kind', '{ref_topic_link}')`

#### `ref_topic_link_description` (REF_TOPIC_LINK_DESCRIPTION)

Migration 0002 (existing tables) / 0003.

| Column                     | Type    | Null     | Default | Comment                                 |
| -------------------------- | ------- | -------- | ------- | --------------------------------------- |
| `language`                 | text    | not null |         | en 15654, he 1580                       |
| `title`                    | text    | null     |         |                                         |
| `learning_prompt`          | text    | null     |         | API prompt                              |
| `ai_draft_title`           | text    | null     |         | API ai_title                            |
| `ai_draft_learning_prompt` | text    | null     |         | API ai_prompt                           |
| `ai_draft_context`         | text    | null     |         | API ai_context                          |
| `is_published`             | boolean | null     |         | en only                                 |
| `review_state`             | text    | null     |         | en only: reviewed, edited, not reviewed |
| `external_resource_id`     | integer | not null |         |                                         |

- Primary key: `PRIMARY KEY (external_resource_id, language)`
- FK: `FOREIGN KEY (external_resource_id) REFERENCES ref_topic_link(external_resource_id)`
- Check `ref_topic_link_description_review_state_check`: `CHECK ((review_state = ANY (ARRAY['reviewed'::text, 'edited'::text, 'not reviewed'::text])))`

### Derived tables

#### `text_availability` (TEXT_AVAILABILITY)

Migration 0004. Comment: Derived (section 7); plain table for now, step 4 decides table vs materialized view.

| Column             | Type      | Null     | Default | Comment   |
| ------------------ | --------- | -------- | ------- | --------- |
| `language`         | text      | not null |         |           |
| `available_counts` | integer[] | null     |         | per depth |
| `edition_count`    | integer   | null     |         |           |
| `node_id`          | integer   | not null |         |           |

- Primary key: `PRIMARY KEY (node_id, language)`
- FK: `FOREIGN KEY (node_id) REFERENCES node(node_id)`

#### `chunk_stat` (CHUNK_STAT)

Migration 0004. Comment: Derived (section 7); plain table for now, step 4 decides table vs materialized view.

| Column            | Type    | Null     | Default | Comment |
| ----------------- | ------- | -------- | ------- | ------- |
| `chunk_id`        | integer | not null |         |         |
| `page_sheet_rank` | numeric | null     |         |         |

- Primary key: `PRIMARY KEY (chunk_id)`
- FK: `FOREIGN KEY (chunk_id) REFERENCES chunk(chunk_id)`

#### `topic_stat` (TOPIC_STAT)

Migration 0004. Comment: Derived (section 7); plain table for now, step 4 decides table vs materialized view.

| Column            | Type    | Null     | Default | Comment                               |
| ----------------- | ------- | -------- | ------- | ------------------------------------- |
| `topic_id`        | integer | not null |         |                                       |
| `num_text_links`  | integer | null     |         | links to library text; API numSources |
| `num_sheet_links` | integer | null     |         | links to sheets; API numSourceSheets  |

- Primary key: `PRIMARY KEY (topic_id)`
- FK: `FOREIGN KEY (topic_id) REFERENCES django_topics_topic(topic_id)`

### Later phase

#### `calendar_entry` (CALENDAR_ENTRY)

Migration 0005. Comment: LATER PHASE (section 6.3): migrated after the main cutover.

| Column              | Type    | Null     | Default    | Comment                                    |
| ------------------- | ------- | -------- | ---------- | ------------------------------------------ |
| `calendar_entry_id` | integer | not null | `identity` |                                            |
| `calendar`          | text    | not null |            | dafyomi, daily_rambam, parshiot...         |
| `reading_date`      | date    | not null |            |                                            |
| `position`          | integer | null     |            | order of refs on one date                  |
| `role`              | text    | null     |            | main, aliyah or haftara                    |
| `unresolved_ref`    | text    | null     |            |                                            |
| `display_en`        | text    | null     |            |                                            |
| `display_he`        | text    | null     |            |                                            |
| `calendar_fields`   | jsonb   | null     |            | parasha name and other per-calendar fields |
| `anchor_id`         | integer | null     |            | exactly one target or unresolved_ref       |
| `chunk_id`          | integer | null     |            | exactly one target or unresolved_ref       |

- Primary key: `PRIMARY KEY (calendar_entry_id)`
- FK: `FOREIGN KEY (anchor_id) REFERENCES anchor(anchor_id)`
- FK: `FOREIGN KEY (chunk_id) REFERENCES chunk(chunk_id)`
- Check `calendar_entry_exactly_one_target`: `CHECK ((((anchor_id IS NULL) AND (chunk_id IS NOT NULL) AND (unresolved_ref IS NULL)) OR ((anchor_id IS NOT NULL) AND (chunk_id IS NULL) AND (unresolved_ref IS NULL)) OR ((anchor_id IS NULL) AND (chunk_id IS NULL) AND (unresolved_ref IS NOT NULL))))`
- Check `calendar_entry_role_check`: `CHECK ((role = ANY (ARRAY['main'::text, 'aliyah'::text, 'haftara'::text])))`
- Index `calendar_entry_anchor_id_a7a97c72`: `btree (anchor_id)`
- Index `calendar_entry_chunk_id_0b35d594`: `btree (chunk_id)`

#### `user_history` (USER_HISTORY)

Migration 0005. Comment: LATER PHASE (section 6.3): migrated after the main cutover; hash-partitioned by user_id (16 partitions). Partitioned: `PARTITION BY HASH (user_id)`.

| Column            | Type                     | Null     | Default                                                 | Comment                                                   |
| ----------------- | ------------------------ | -------- | ------------------------------------------------------- | --------------------------------------------------------- |
| `user_history_id` | bigint                   | not null | `nextval('user_history_user_history_id_seq'::regclass)` | with user_id, the partition key                           |
| `user_id`         | integer                  | not null |                                                         |                                                           |
| `start_chunk_id`  | integer                  | null     |                                                         | range pointer, no ANCHOR row                              |
| `end_chunk_id`    | integer                  | null     |                                                         | equals start for one segment, as for every new plain read |
| `work_id`         | integer                  | null     |                                                         |                                                           |
| `edition_en_id`   | integer                  | null     |                                                         |                                                           |
| `edition_he_id`   | integer                  | null     |                                                         |                                                           |
| `sheet_id`        | integer                  | null     |                                                         | sheet rows, no chunk                                      |
| `read_at`         | timestamp with time zone | null     |                                                         |                                                           |
| `received_at`     | timestamp with time zone | null     |                                                         |                                                           |
| `is_saved`        | boolean                  | null     |                                                         |                                                           |
| `is_unsaved`      | boolean                  | null     |                                                         |                                                           |
| `is_side_panel`   | boolean                  | null     |                                                         |                                                           |
| `language`        | text                     | null     |                                                         |                                                           |
| `num_times_read`  | integer                  | null     |                                                         |                                                           |

- Primary key: `PRIMARY KEY (user_history_id, user_id)`
- FK: `FOREIGN KEY (edition_en_id) REFERENCES edition(edition_id)`
- FK: `FOREIGN KEY (edition_he_id) REFERENCES edition(edition_id)`
- FK: `FOREIGN KEY (end_chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (start_chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (work_id) REFERENCES work(work_id)`
- Check `user_history_sheet_or_chunk_range`: `CHECK ((((sheet_id IS NOT NULL) AND (start_chunk_id IS NULL) AND (end_chunk_id IS NULL)) OR ((sheet_id IS NULL) AND (start_chunk_id IS NOT NULL) AND (end_chunk_id IS NOT NULL))))`
- Index `user_history_edition_en_id_idx`: `btree (edition_en_id)`
- Index `user_history_edition_he_id_idx`: `btree (edition_he_id)`
- Index `user_history_end_chunk_id_idx`: `btree (end_chunk_id)`
- Index `user_history_start_chunk_id_idx`: `btree (start_chunk_id)`
- Index `user_history_work_id_idx`: `btree (work_id)`

#### `user_last_place` (USER_LAST_PLACE)

Migration 0005. Comment: LATER PHASE (section 6.3): migrated after the main cutover.

| Column            | Type                     | Null     | Default | Comment                                                                                 |
| ----------------- | ------------------------ | -------- | ------- | --------------------------------------------------------------------------------------- |
| `user_id`         | integer                  | not null |         |                                                                                         |
| `read_at`         | timestamp with time zone | not null |         | the newest read wins                                                                    |
| `received_at`     | timestamp with time zone | null     |         |                                                                                         |
| `user_history_id` | bigint                   | null     |         | with user_id, the USER_HISTORY row of this read (composite foreign key, migration 0005) |
| `language`        | text                     | null     |         | nullable                                                                                |
| `chunk_id`        | integer                  | not null |         | the last segment read; always one chunk                                                 |
| `edition_en_id`   | integer                  | null     |         |                                                                                         |
| `edition_he_id`   | integer                  | null     |         |                                                                                         |
| `work_id`         | integer                  | not null |         |                                                                                         |

- Primary key: `PRIMARY KEY (user_id, work_id)`
- FK: `FOREIGN KEY (chunk_id) REFERENCES chunk(chunk_id)`
- FK: `FOREIGN KEY (edition_en_id) REFERENCES edition(edition_id)`
- FK: `FOREIGN KEY (edition_he_id) REFERENCES edition(edition_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p00(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p01(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p02(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p03(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p04(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p05(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p06(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p07(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p08(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p09(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p10(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p11(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p12(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p13(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p14(user_history_id, user_id)`
- FK: `FOREIGN KEY (user_history_id, user_id) REFERENCES user_history_p15(user_history_id, user_id)`
- FK: `FOREIGN KEY (work_id) REFERENCES work(work_id)`
- Index `ulp_user_read_at_idx`: `btree (user_id, read_at DESC)`
- Index `user_last_place_chunk_id_baa1259d`: `btree (chunk_id)`
- Index `user_last_place_edition_en_id_a54dcbbb`: `btree (edition_en_id)`
- Index `user_last_place_edition_he_id_51181b1c`: `btree (edition_he_id)`
- Index `user_last_place_user_history_idx`: `btree (user_history_id, user_id)`
- Index `user_last_place_work_id_e360d7d8`: `btree (work_id)`

#### `global_notification` (GLOBAL_NOTIFICATION)

Migration 0005. Comment: LATER PHASE (section 6.3): migrated after the main cutover.

| Column                   | Type                     | Null     | Default                      | Comment                                |
| ------------------------ | ------------------------ | -------- | ---------------------------- | -------------------------------------- |
| `global_notification_id` | integer                  | not null | `identity`                   |                                        |
| `public_id`              | text                     | not null | `text_model_new_object_id()` | served as _id; notifications.global_id |
| `type`                   | text                     | not null |                              | index, version or general              |
| `content`                | jsonb                    | null     |                              |                                        |
| `posted_at`              | timestamp with time zone | null     |                              |                                        |
| `edition_id`             | integer                  | null     |                              |                                        |
| `work_id`                | integer                  | null     |                              |                                        |

- Primary key: `PRIMARY KEY (global_notification_id)`
- Unique `global_notification_public_id_key`: `UNIQUE (public_id)`
- FK: `FOREIGN KEY (edition_id) REFERENCES edition(edition_id)`
- FK: `FOREIGN KEY (work_id) REFERENCES work(work_id)`
- Check `global_notification_type_check`: `CHECK ((type = ANY (ARRAY['index'::text, 'version'::text, 'general'::text])))`
- Index `global_notification_edition_id_8f418916`: `btree (edition_id)`
- Index `global_notification_work_id_2835b25b`: `btree (work_id)`

#### `word_form` (WORD_FORM)

Migration 0005 (its indexes: 0023). Comment: LATER PHASE (section 6.3): migrated after the main cutover.

| Column               | Type      | Null     | Default    | Comment                                       |
| -------------------- | --------- | -------- | ---------- | --------------------------------------------- |
| `word_form_id`       | integer   | not null | `identity` |                                               |
| `form`               | text      | not null |            |                                               |
| `consonantal_form`   | text      | null     |            | consonantal form                              |
| `generated_by`       | text      | null     |            |                                               |
| `attested_chunk_ids` | integer[] | null     |            | attested in, checked by trigger against CHUNK |

- Primary key: `PRIMARY KEY (word_form_id)`
- Index `word_form_form`: `btree (form)` (0023)
- Index `word_form_consonantal_form`: `btree (consonantal_form)` (0023)
- Trigger `word_form_attested_chunk_ids_check`: `word_form_attested_chunk_ids_check AFTER INSERT OR UPDATE OF attested_chunk_ids ... EXECUTE FUNCTION text_model_check_word_form_chunks()`

#### `word_form_lookup` (WORD_FORM_LOOKUP)

Migration 0005 (`is_primary`: 0023). Comment: LATER PHASE (section 6.3): migrated after the main cutover; no key in the diagram, primary key (word_form_id, lexicon_entry_id).

| Column             | Type    | Null     | Default | Comment                                                                                       |
| ------------------ | ------- | -------- | ------- | --------------------------------------------------------------------------------------------- |
| `lexicon_entry_id` | integer | not null |         |                                                                                               |
| `word_form_id`     | integer | not null |         |                                                                                               |
| `is_primary`       | boolean | not null | `false` | the lookup is marked primary (MongoDB `lookups.primary`): its entries are listed first (0023) |

- Primary key: `PRIMARY KEY (word_form_id, lexicon_entry_id)`
- FK: `FOREIGN KEY (lexicon_entry_id) REFERENCES lexicon_entry(lexicon_entry_id)`
- FK: `FOREIGN KEY (word_form_id) REFERENCES word_form(word_form_id)`
- Index `word_form_lookup_lexicon_entry_id_835276ce`: `btree (lexicon_entry_id)`

## 13. Loader decisions

Choices made by the Mongo-to-Postgres loaders (`text_model/migration/`, run book in
[`migration-runbook.md`](migration-runbook.md)) where `complete-model.md` is silent, ambiguous or needed a rule.
Each is recorded with its code location; the per-run numbers are in `reports/load_<domain>.md`.

**Framework**

1. **Bookkeeping lives in its own schema**, `text_model_migration`: `id_map` (entity, key, id), `checkpoint`
   (domain, unit, status done/failed/validated, rows, seconds), `problem` (domain, unit, entity, key, code, severity,
   detail), `run`, `sample_state` (`--sample`), `edition_dh_pair`. None of it is part of the model; the schema tests
   look only at the public schema. (The topics loader writes its problems to `public.migration_problem`.)
2. **Ids are drawn from each table's identity sequence** (`nextval` + `setval` for a block) and remembered in the id
   map, so a rerun reuses them and sequences never fall behind; each domain still ends with a `setval` to
   `max(id)` as a safety net. Id-map keys: work = index title; term = name; category = path joined by `/`;
   section_name = name; term_scheme = name; structure = `<title>|<alt struct name or empty>`; schema node =
   `<title>|<keys from the root joined by />` (a later duplicate sibling key gets `#<n>`, a DictionaryNode, which has
   no key, `#pos<n>`); alt-structure node = `<title>|@<struct name>|<child positions>`; lexicon = name;
   lexicon_entry = `<lexicon>|<Mongo _id>`; edition = `decided|<edition_group_key>|<actualLanguage>` (decisions
   file) or `<versionTitle>|<actualLanguage>[|<signature>]`; anchor = `r:<structure>:<start chunk>:<end chunk>` or
   `n:<node>`. Chunks are not in the id map: a rerun reuses a chunk id by (node, address_numbers) from PLACEMENT, and
   a top-level string id by (chunk, edition) from CHUNK_EDITION.
3. **`--truncate` deletes, it never `TRUNCATE ... CASCADE`s**: a cascade through `anchor` reaches
   `django_topics_topic.parasha_anchor_id` and empties the topic tables (it did once during development, see the
   final report). With DELETE, rows of other loaders that still point at the domain make the truncate fail instead.
4. **`--validate-only`** inserts, forces deferred constraints and rolls back per unit, so constraint and trigger
   violations fail the unit (problem `unit_failed`) and none of its rows is kept.

**Works, terms, categories (domain `works`)**

5. Term roles exactly as section 2: TERM = shared titles (category, node in schema or alt structure, collective) plus
   scheme members (847, including the 29 that are also section names, Decided 51); a term used only as a section name
   and with no scheme lives on as its SECTION_NAME row (1, `Sheilta`); the rest is TERM_TRANSLATION (1,933), whose
   titles, every one and in stored order, are TITLE rows owned by `term_translation_name`. Scheme values with no `term_scheme` document become
   TERM_SCHEME rows (7); the 3 URL schemes are nulled. `term.category` is not migrated (owner ruling; the column
   `legacy_category` was dropped). `term.ref` (54 parasha terms) waits for the anchors domain (`term.anchor_id`).
   TERM_TRANSLATION has no title columns of its own (`name_en` / `name_he` dropped, Decided 52): its primary titles
   are among its TITLE rows.
6. A work's titles are the root schema node's titles and are stored once, on WORK; the root NODE has no TITLE rows.
7. `vstate.flags`: `heComplete`/`enComplete` -> `is_complete_he`/`_en`; the other flags (heSegmented, heReviewed,
   enAligned, enReviewed, linked) -> `editorial_flags`. `corpora` -> `corpus` = its first element (more than one is
   reported). `dependence` kept as stored (case variants reported, `dependence_case_variant_kept`); `base_text_mapping`
   `''` -> null, a value outside the four known ones kept and reported (`unknown_base_text_mapping_kept`). An empty
   `compDate` / `pubDate` list is recorded in `empty_date_fields`; `hasErrorMargin` is stored verbatim in
   `work.has_error_margin` (Decided 52) and every work whose value disagrees with "compDate is a range" is reported
   (`has_error_margin_differs_from_derivation`, info, 20 works). A
   `base_text_titles` entry that is not a title resolves through the library and keeps its written form in
   `work_base_text.written_title` (`base_text_title_as_written_kept`). The `Sheet` index is
   not migrated (its SheetLibraryNode stays code).

**Structures (domain `structures`)**

8. `work.default_structure_id` is set only when Mongo has `default_struct` (null means the canonical structure, as
   today). `structure.is_hidden_in_nav` is true when the structure (or `schema`) is in `exclude_structs`, else null.
9. Alt-structure groupings (the struct root, `AltStructNode`s, untyped groupings) are NODE kind `schema` with a
   SCHEMA_NODE row; ArrayMapNode leaves and their numbered children are kind `reference`. Alt nodes have no
   `node_key`. A numbered child's `position` is its index in `refs` (an empty item has no row, so positions can
   skip, and its number is consumed). `address_number` follows the table of contents' rule exactly
   (`addresses[k]`, else k + `startingAddress` via the address type, plus one `bisect_right` over
   `skipped_addresses`). `referenceableSections: [false]` on a leaf -> `referenceability = 'false'` on its children.
10. A JaggedArrayNode's levels: one NODE_LEVEL per level for which both an address type and a section name exist;
    a length mismatch is reported (`depth_mismatch`); an address type Sefaria has no class for is reported and
    its level skipped. `checkFirst` resolves by exact title, else through the library (Taanit: reported as
    `check_first_resolved_by_alt_title`). `lengths` is stored verbatim; the refnodes unit `lengths_check` reports
    every node whose placements give other numbers (`lengths_differ_from_text`). A DictionaryNode keeps
    `headwordMap`, `firstWord`, `lastWord` verbatim; the entries unit reports where the entry order gives other values
    (`headword_map_differs_from_entries`, `first_word_differs_from_entries`, `last_word_differs_from_entries`).
    The refnodes loader keeps an ArrayMapNode's `sectionNames` (`reference_node.section_names`) and numbering
    fields (`reference_node.child_numbering`) verbatim: `startingAddress`, `addresses`, `skipped_addresses` of a leaf
    with items, and `startingAddress`, `addressTypes` of a leaf without items (Decided 54: `contents()` derives the
    leaf's `offset` from them). A structures run always triggers a refnodes run.
11. Match templates naming a slug that is not a LINKER_TERM, or a `scope` other than alone/any/null, are reported
    and not loaded (the trigger would reject the whole unit).
12. Lexicons: `work_id` from `index_title` as stored (Animadversions points at Sefer HaShorashim: reported);
    `metadata` = the lexicon document minus `_id` and `name`. Entries: `content` = the entry document minus `_id`,
    `parent_lexicon`, `headword`, `rid`, `prev_hw`, `next_hw`; position = rank in `rid` order (then `_id`), 1-based;
    placement address (position, segment), segments = `len(as_strings())` of the lexicon's Sefaria entry class.
    A duplicate headword in an attached lexicon keeps its first entry as the ref target; later ones get no chunk
    (reported). Strong's and Halachic Terminology entries have no chunk.

**Texts (domain `texts`)**

13. **Chunks** are the union, over all versions of a work, of the addresses holding a non-empty, non-whitespace
    string at exactly the node's depth. Strings above or below that depth, non-string leaves, and content under a
    key no schema node has are reported and not migrated.
14. **Displayed addresses** (Decided 37): `address_numbers[level] = index + 1 + offset`, the offset looked up in
    `index_offsets_by_depth[str(level + 1)]` with the raw indexes of the outer levels. The offsets are stored verbatim
    in `jagged_array_node.index_offsets_by_depth` (jsonb, null when the node has none; filled by the structures
    domain, 93 nodes locally, identical to Mongo's). Sefaria's `Ref.sections` count array positions, so the ref
    resolver adds the same offsets before looking up a placement; `AddressResolver.index_offsets_by_depth(node_id)`
    returns the stored value. The rebuild from placements is only a check: the texts loader records
    `index_offsets_rebuild_differs` (info) when it disagrees with the stored value (0 locally).
    **Title checks** (structures domain, flag only, nothing changes in what is loaded): `sibling_title_duplicate`
    (sibling nodes with the same primary title in a language: the same ref string, so only the first is
    addressable; 203 groups in 13 works locally, 9 in the default schemas of 7 works, among them Siddur Ashkenaz,
    Shabbat > Musaf LeShabbat, where three siblings are "Mourner's Kaddish"), `title_surrounding_whitespace` and
    `title_contains_colon` (titles that cannot be written back as a ref).
15. **Ordinal** = `((pre-order index of the node in its structure) + 1) << 32 + (sequence of the segment in the
node) * 1024`. Ordinals compare only within one structure (anchors are per structure); dictionary chunks
    (structures domain) and text chunks (texts domain) share the space without coordination; gaps of 1,024 leave room
    for inserts.
16. **Editions** (owner rulings of 2026-11-26): grouping by the rules of `reports/edition_identity_decisions.md`
    section 2, run in `text_model/migration/editions.py`; Sefaria Community Translation is one edition per (title,
    actualLanguage); a multi-work group covered by no rule and absent from `text_model/migration/data/
edition_groups_reviewed.txt` (the 374 groups reviewed on the local dump) is reported (`edition_group_not_reviewed`)
    and split per work. `edition.edition_key` holds the group key; `--edition-decisions-csv` optionally overrides keys
    per `version_id`. Values: the canonical value shared by more than half of the works (most common spelling), else
    NULL; a work whose canonical value differs gets its raw value as an override, a blank work under a non-blank
    edition gets `''`; the boolean `is_digitized_by_sefaria` is held by the edition only when no work lacks it (a
    missing flag stays missing). The German Mishnah URL rule (`GERMAN_MISHNAH_RULE`) runs before grouping and its
    changes are listed in `reports/edition_overrides.md`, with every override (also as CSV). Adding an override column
    is one entry in `editions.EDITION_FIELDS` plus the column. `edition.language_family_name` holds Mongo
    `languageFamilyName` only where it differs from `LANGUAGE_CODES` derivation.
17. `lexicon.edition_id`: the edition with the lexicon's `version_title` (preferring `language = version_lang`); an
    edition is created when none exists (no EDITION_WORK row).
18. **Dibbur hamatchil candidates** (owner rulings of 2026-11-26, `text_model/migration/dh_candidates.py`): the strings
    under a flagged JaggedArrayNode, plus every jagged-array node of an unflagged commentary index (dependence, base
    texts or a commentary category) with bold-start share >= 0.50 and dash-form share < 0.20 (bucket B). The per-index
    decision is in `text_model_migration.dh_candidate_index`. Dash form (`DASH_DH_SPLIT`): in bucket D (dash share >=
    0.50, bold share < 0.20 of the candidate base) a non-bold string `text<sep>body` whose `text` is plain (no `<`,
    `>`, `&`) is split with close `''` and separator `<sep>` when that is the pair in force; the DH then renders bold
    (an intended visible change, counted by the round-trip check as `expected_dash_dh_rendered_bold`). An edition's
    pair is the most common pair over all its candidate strings, bold and dash forms competing (ties: lexicographic),
    stored on EDITION only when it differs from the library default (`.`, one space). Per book (owner ruling of
    2026-11-26): a work whose own most common pair differs from the pair its edition resolves to gets it on
    `edition_work.dibbur_hamatchil_close` / `_separator` (both or neither, CHECK
    `edition_work_dh_pair_both_or_neither`). Resolution, one place and one order: `EditionRules.for_work` (book
    override, then edition) and `resolve_dh_pair` (then the library default), `text_model/markup/model.py`; the
    loader reads the rows with `dh_candidates.dh_rules`, and the split (`parse`), `render`, `source_html` (offsets)
    and the round-trip check all use the same rules. The pair is not stored per string, so changing a pair later
    re-renders every string already split under it and splits nothing new (a re-parse would).
19. One STRING per (version, segment); markup from `text_model.markup.parse`; footnote bodies are STRING rows written
    first and referenced by `body_string_id`; parser flags go to the problem log (at most 200 rows per code per unit;
    counters have the totals). A `raw_html` string keeps the parser's approximate `plain_text`.
20. Duplicate sibling keys (7 works; Siddur Ashkenaz, Kaddish Yatom x3): Mongo has one content entry for the key and
    serves it for every node with that key; it is placed once, under the first node, and the text reads (by key
    path) serve it for all of them. The later nodes have no placements, so the address resolver finds no chunk under
    them. Reported as `duplicate_key_content_shared` (info; complete-model.md Decided 54).
    20a. A string where a section belongs (an index tuple shorter than the node's depth; Keter Malkhut, 39 strings) is a
    placement at its own address padded with 0 to the node's depth (`[4, 0]`), never a dibbur hamatchil candidate;
    `string_above_segment_level_kept` (info), and `string_above_segment_level_alone` (warning) when no version has
    text below it. Readers that mean segments skip such placements (`0 <> ALL(address_numbers)`, `refs.SEGMENT_PLACEMENT`;
    Decided 54). Content under a key the schema does not name is not loaded (`content_key_not_in_schema`, error, with
    the text in the detail).
21. Orphan versions (title not an index) are not migrated (owner ruling), reported as `orphan_version`.

**Reference nodes and citations (domain `refnodes`)**

22. An entry (wholeRef or `refs` item, Decided 52) is what was written: `target_node_id` = the node the ref names,
    `start_address` / `end_address` = Sefaria's `Ref.sections` / `toSections` through the node's offsets (displayed
    numbers, as PLACEMENT holds them), at the depth written; both null for a whole node (98 schema, 77 jagged-array
    nodes). The chunk range is derived: the first and last chunk with text inside the addresses (a whole node: inside
    its subtree), null when there is none (232 entries in 36 works; problem `alt_range_without_text`, info). A ref that
    names no node is `alt_ref_unresolved` (error; none on the local dump) and gets no row. Check: every entry's chunk
    range against the range its addresses resolve to (`alt_addresses_differ_from_range`, info, with a `category`:
    `start_only_item` 1,691, `named_section_widened` 212, `unexplained` 0 on the local dump).
23. Start-only leaves (owner ruling 2026-11-26): each child's addresses are its written segment; its chunk range runs
    from that address up to, not including, the next child's start address (the last child: up to the leaf's end
    address). A child whose own segment has no text starts at the next chunk (1 on the local dump). Leaves whose items
    exceed the leaf are flagged (`alt_start_only_items_exceed_leaf`); an item whose interval is empty because the next
    item starts at or before it keeps its own chunk and is flagged (`alt_start_only_end_before_start`). Every such leaf
    is listed (`alt_start_only_leaf`).
24. Inline citations: `marker_data.ref` resolves to `target_chunk_id` (one segment) or to an ANCHOR
    (`target_anchor_id`) for a range, section or node; the anchor is created through `refs.AnchorWriter`, which later
    domains share.

**History (domain `history`)**

25. Legacy text rows: chunk from the ref (must be one segment with text), edition from the Mongo version; each row
    is valid until the next row of the same chunk-edition, the last one has a null `valid_to`; `string_ids` null.
    Other rows go to CHANGE_LOG with `entity_type` from `rev_type`, `old_values`/`new_values` from `old`/`new`, and
    every other field under `new_values._legacy`.

**For the next loaders**

26. Resolve a ref string with `text_model.migration.refs.RefResolver(ctx).resolve(tref)` -> `Resolved(kind=chunk |
range | section | node | sheet | unresolved, chunk_id, start_chunk_id, end_chunk_id, ordinal_lo, ordinal_hi,
structure_id, node_id, sheet_id, sheet_node_number, reason)`; create anchors with
    `refs.AnchorWriter(ctx).get_or_create(resolved)` (deduplicated). Works, nodes, editions and lexicon entries by
    Mongo key through `ctx.ids.get(entity, key)` with the keys of item 2.

**Resources loader decisions (domain `resources`, `text_model/migration/resources.py`, `resource_lib.py`)**

R1. **One resource = `external_resource` + subtype + `resource_target` rows.** A target's `position` is the index in
the Mongo list (`refs`, `contained_refs`, `ref[]`; guide: 0 = the guide's own ref, then each `commentaryRef`). A ref
becomes a chunk (one segment), an anchor (range, section or whole node; created through the shared anchor protocol,
keys as `refs.AnchorWriter`), `sheet_id`/`sheet_node_number` (`Sheet N`, `Sheet N:M`) or `unresolved_ref` (the string
kept as written; the resolver's reason is the problem code `<kind>_ref_<reason>`: `segment_has_no_text`,
`range_has_no_text`, `does_not_parse`, `work_not_migrated`...). Nothing is dropped for an unresolved ref.
R2. **Replace, not append.** Webpages are replaced by `md5(url)`, notes by `public_id`, manuscript pages, media and
guides by id-map key (`resource_manuscript_page`, `resource_media`, `resource_guide`, `resource_note`, `website`,
`manuscript`: Mongo `_id` or slug), so a rerun gives the same rows; `--truncate` deletes the domain's rows only.
R3. **Websites.** `is_whitelisted` -> `is_allowlisted`, `linker_installed` -> `is_linker_installed` (null when absent),
`policy` = `{bad_urls, normalization_rules, branding: {title_branding, initial_title_branding}, selectors:
    {whitelist_selectors, exclude_from_tracking}}` with Mongo's key names, only the keys present. `num_webpages` is
derived (info `website_num_webpages_derived`). **`lastUpdated` (1 document) has no column: not stored, counted as
`website_last_updated_not_stored`.** A webpage's `website_id` is found as Sefaria does
(`helper.webpages.site_data_for_domain`: the first site whose domain equals the URL's netloc or is a parent of it);
no site -> null (legal; info `webpage_without_website`).
R4. **Webpages.** `lastUpdated` -> `updated_at` (missing on long-URL pages: null), `articleSource` -> `article_source`,
`type` other than `article` -> null and flagged. `expandedRefs`, `whitelisted` and the long-URL split are not
migrated (derived / merged). Duplicate URLs (`md5(url)` is unique; 1,209 documents locally, 508 of them between
`webpages` and `webpages_long_urls`): the document with the newest `lastUpdated` (ties: the later `_id`) is kept, the
others are flagged `webpage_duplicate_url` with the kept `_id` and are not migrated (their refs are not merged).
The same ref twice in one page is kept (`webpage_duplicate_ref`, info).
R5. **Notes.** `public_id` = `str(_id)`; `owner` -> `owner_user_id`; `anchorText` -> `highlighted_text` verbatim (an empty
string stays an empty string, absent stays null); `title` likewise. A boolean `ref` (6) is kept as the string
`False`/`True` in `unresolved_ref` (`note_ref_not_string`). **269 notes have a string `_id`; for 180 of them an
ObjectId note with the same 24 hex characters exists (a different, newer document in 164 cases), so the id would not
be unique.** The ObjectId note keeps the id (the notes API loads by ObjectId, so only it is reachable today); the
string-id note gets the deterministic id `md5("sefaria-note-id-collision:" + id)[:24]` and is flagged
`note_public_id_collision`. No note is dropped. **Owner may want to rule on these 180.**
R6. **Media.** Times: `Decimal(str)`; `str()` of the stored numeric gives Mongo's string back exactly, trailing zeros
included. `ref` entries with unknown keys, end before start, or non-numeric times are flagged.
R7. **Guides** are in the Mongo collection `guide` (106; the Django `guides` app holds no data of this kind).
`questions` is stored verbatim as jsonb (including each `commentaryRef` and `summaryText`); the guide's `ref` is the
target at position 0 with `role = 'anchor'`, and every `commentaryRef` a further target with `role =
    'cited_commentary'`, so "which guides cite this segment" is a join. `expanded_refs` is derived (not migrated).
R8. **Manuscripts.** `source` -> `source_name`, `he_title`/`he_description` -> `title_he`/`description_he`; pages are
identified by (manuscript, `page_id`); `contained_refs` are the targets; `expanded_refs` is derived. A page whose
manuscript is unknown is flagged and not migrated (none today).
R9. **Sample mode** (`--sample N --drop-after-batch`, default N 20,000 when `--drop-after-batch` has no `--sample`):
see the runbook. Anchors created in a batch for rows that are then dropped are deleted again with their id-map rows
(they were created under the anchor lock in the still-open transaction, so no other process can have used them);
anchors that kept rows use stay. The exact per-unit counters and problem counts are kept in `checkpoint.detail`.
R10. **Problem log.** Every problem is counted exactly per unit; at most 1,500 rows per code and run are stored in
`text_model_migration.problem` (the report lists both).

**Ref-topic links loader decisions (domain `ref_topic_links`, `text_model/migration/ref_topic_links.py`, `offsets.py`)**

T1. **`public_id` = Mongo `_id`.** `toTopic` through the slug map with the `_old_slug` fallback (info
`..._via_old_slug`). **`ref_topic_link.topic_id` is NOT NULL, so a link whose `toTopic` is no topic and has no
`_old_slug` cannot be stored: not migrated, flagged `ref_topic_link_topic_missing` (311 links, 5 slugs locally, all
in the report). The complete-model section 10 rule ("migrate with the end null") does not fit this column; owner
ruling needed (make `topic_id` nullable, or accept the loss).** `unambiguousToTopic` that is no topic -> null and
flagged (8,488 links locally, 12 slugs).
T2. **`order` split:** `curatedPrimacy.en/he` -> `curated_rank_en/he`; `custom_order` -> `editorial_position`;
`user_votes` -> `user_votes`; everything else (tfidf, pr, comp_date, order_id, numDatasource, availableLangs and the
sheet keys) -> `ranking_scores` (null when empty). **`user_votes` is an average for 6,029 links (3.5, 4.33, 25.5): the
column is `integer`, so a non-integral value stays in `ranking_scores.user_votes` with the column null
(`user_votes_not_integer`). A `numeric` column would hold them; owner ruling needed.**
T3. **Targets.** One row at position 0: chunk, anchor, `sheet_id` or `unresolved_ref` (the 72 `Tanna DeBei Eliyahu Zuta`
links). `is_sheet` is implied by `sheet_id` (a mismatch with Mongo's flag would be `is_sheet_mismatch`; none).
T4. **`charLevelData` -> the target's `edition_id`, `start_offset`, `end_offset`, `matched_text`.** The edition is found
from (work of the ref, `versionTitle`, `language`) through the Mongo version id kept as `edition_work.public_id`.
Offsets are converted by `offsets.convert_offsets`: a sentinel character at each raw-HTML offset, the real
`text_model.markup.parse`, the sentinels' positions in the plain text, and the check that the sentinel-free plain
text equals the stored `STRING.plain_text` (so entities, footnotes, markers and the dibbur hamatchil split are the
parser's own rules). `matched_text` is the plain form of Mongo's `text`. A link is **fresh** when the raw slice
equals `text`, **stale** otherwise. Stale links are converted when the offset exists in the current string (flag
`ref_topic_link_offsets_stale`); when it does not, offsets are null and the link is flagged with the status
(`..._offsets_in_footnote`, `_inside_markup`, `_out_of_range`, `_bad_offsets`, `_in_dibbur_hamatchil`): the raw
Mongo HTML numbers are kept in `original_start_char` / `original_end_char` (item 36). Almost all non-convertible
links are stale; the exception is about a fifth of `_in_footnote` (fresh spans wholly inside one footnote body,
the examples are Sefaria Sulam), see `reports/ref_topic_link_offsets_study.md`. A version title that no longer exists gives
`charleveldata_edition_not_found` (edition and offsets null, matched text kept). `charLevelData` on a link whose ref
is a range, section or unresolved keeps edition and matched text, no offsets (`charleveldata_on_non_segment_ref`).
The inverse (plain -> HTML offsets, for the API) is `offsets.plain_to_html_offsets`; where tags sit at the edge of a
match it returns an equivalent pair (same visible text), not always Mongo's numbers.
T5. **Descriptions:** `title`, `prompt`, `ai_title`, `ai_prompt`, `ai_context`, `published`, `review_state` ->
`ref_topic_link_description` columns; other keys, other languages and review states outside the check set are flagged.
T6. **Parasha anchors:** `topics.ref.en` -> anchor (range) -> `parasha_anchor_id`; `ref.he`/`ref.url` are checked against
`Ref.he_normal()`/`Ref.url()` (`parasha_ref_forms_differ`, info) and not stored.
T7. **`work_author`:** `index.authors` slugs (list order = `position`), duplicates and unknown topics flagged.
T8. **`topic_stat` is loaded** (rebuilt by DELETE + INSERT): the code defines the rule (`Topic.recount_sources`: links
to the topic that are not `mention`, to text -> `num_text_links`, to sheets -> `num_sheet_links`), and the doc's
"not investigated" note is answered by it: mentions are excluded, which is why the stored sum (191,127) is far below
the 685,714 text links.

**Links loader decisions (domain `links`, `text_model/migration/links.py`, `links_compare.py`; numbers in `reports/load_links.md`)**

L1. **Two phases, one cache.** The 3.0 million distinct ref strings of `links.refs` are resolved once each, in sorted
order (so the placement cache of `RefResolver` stays warm), into `text_model_migration.link_ref` (ref -> chunk, or the
range / section / node, or the reason it does not resolve). The links are then streamed in `_id` order, 50,000 per unit,
and each end is a lookup in that table. Resolving per link was 2.8 ms per ref (placement loads), this is 0.1 ms. The
cache is rebuilt by every run that is not `--resume` (it depends on the chunk ids), written on the autocommit
connection (so `--validate-only` writes it too), and can be dropped after the load. `text_model_migration.link_source`
(link id -> Mongo `_id`, 5.08 million rows) is kept for reports and the comparison; the model has no Mongo id.
L2. **An unresolved end keeps the whole link out.** `LINK_END` needs a chunk or an anchor and the schema has no place for an
end that points at nothing, so a link with an unresolvable end is not loaded: `link_end_unresolved` (error), one row per
link with the refs and the reason per end. Reasons and counts are in the load report; the biggest is
`segment_has_no_text` (a ref to an empty segment; texts such as Steinsaltz on Mishneh Torah link to segments that have
no text in any version). **The owner must rule** whether 115,098 links (2.2%) may stay out, because complete-model.md
section 10 says "skip unresolvable ends and report" for 1,802 links on the earlier snapshot, and the fresh dump has far
more. Sheet refs (`Sheet N`) in a link (20 links) are unresolved too: `LINK_END` has no sheet column.
L3. **Link types** are mapped by `links.LINK_TYPE_MERGES` and `KEPT_LINK_TYPES` (the 27 spellings of Decided 43: `""` and
`none` -> null; `ein mishpat`, `quotation_auto*`, `related passage`, `super commentary` merged; the 8 undecided values
kept). The write path must import the same mapping. The 20 kept values are created whether or not the data has them; a
value outside the 27 is flagged `unknown_link_type` and kept as its own `link_type` row; a type that is not a string is
null (`bad_link_type`); known spellings in other case or with spaces are mapped (`link_type_normalized`). Every
`type -> slug` pair is counted in the report.
L4. **`auto`** becomes `is_auto_generated`: bool as is; `'True'`/`'true'`/`'False'` and `0`/`1` coerced and counted
(`auto_coerced`, 94,388 links, the first 1,000 listed); any other value is false (`bad_auto_value`).
L5. **Provenance.** `generated_by` as is (null stays null); `source_text_oid` (null, ObjectId or string in the data) ->
`found_in_edition_id` through `edition_work.public_id`; of the loaded links, 2,194 name versions that no longer
exist in Mongo: 1,578 are recovered by the rules of item 32 (`source_edition_recovered`), 616 stay null
(`source_edition_not_found`); see `reports/found_in_recovery.md`. `inline_citation` -> `is_inline_citation` (absent = false);
`inline_reference` -> `inline_marker` jsonb verbatim (an object in 268,283 links, a plain string in 38,923: kept as a
jsonb string, API output stays identical); `score` (25,811 links) as numeric; `display_rule` and `role` have no
source data and stay null. Not migrated, as decided: `anchorText` (469 non-empty, counted), `expandedRefs*`,
`availableLangs`, `is_first_comment*` (61); `highlightedWords` is flagged if it ever has content
(`highlighted_words_dropped`); any other field is `unknown_field`.
L6. **End details.** `charLevelData` (25,811 links) gives one detail row per end: `offset_unit` `word` for
`startWord/endWord` (the verse side), `char` for `startChar/endChar`; `edition_id` from (index title, `versionTitle`,
`language`) through the Mongo version and `edition_work`. The char offsets count characters of the stored HTML (measured:
of 6,000 sampled links where one reading matches the other end's text, the HTML reading matched 58 and the plain-text
reading 0, as for ref-topic links), so they are converted to offsets into `STRING.plain_text` with
`offsets.convert_offsets` (Decided 46) after rebuilding the string's HTML from its markup rows: 10,315 converted,
3,445 plain strings unchanged; those that cannot be converted are kept as they are and flagged
`char_offsets_<status>` (`inside_markup` 2,004: the offsets were not computed on HTML; `out_of_range` 87: the string was
edited after the link was written). A detail row whose version does not exist any more (9,804 ends, all `Yalkut Shimoni
    on Torah` he) keeps its offsets with a null edition (`char_level_edition_not_found`); a chunk with no string in the
named edition is `char_level_text_missing` (104). Word offsets are kept as they are. Essay links (3,466 in Mongo, 699
loaded: the Everett Fox texts have no text, and some Steinsaltz segments are empty) give `edition_selector` = the version title, `ALL` or `NONE` verbatim, the
`edition_id` of that version where it resolves (`essay_version_unresolved` otherwise) and `display_text_en/he`.
L7. **Self-links are migrated** (1,940, `self_link`, info): the two ends are the same target. **Duplicate pairs** (different
Mongo refs resolving to the same two targets, for example a section and its range, or a segment and a range whose other
segments have no text) are deleted but one: non-auto before auto, typed before untyped, lowest link id; found within a
batch (104) or by `text_model_duplicate_links()` over the table (221); each dropped link is `duplicate_link_dropped`
with the Mongo `_id` of the kept one. The link-uniqueness trigger is disabled for the load (committed `ALTER TABLE`,
switched back on in a `finally`; if the process is killed with `kill -9` it stays off: `ALTER TABLE link_end ENABLE
    TRIGGER link_end_unique_targets`, or any later run re-enables it).
L8. **Anchors** come from `refs.AnchorWriter` (shared with refnodes and the resources loaders): a range or section is
`r:<structure>:<start chunk>:<end chunk>`, a whole node `n:<node>`; a section and a range over the same chunks share one
anchor. `AnchorWriter` now takes `pg_advisory_xact_lock(hashtext('text_model_anchor_writer'))` before creating, then
re-reads the id map and the anchor table by natural key (another process may have created the anchor since this
process cached the id map), and has `get_or_create_many` for batches; `get_or_create` keeps its interface.
L9. **Passages** (14,261): `full_ref` resolved to an anchor (a single segment becomes a one-chunk range), `type`,
`source_name`; ids kept through the id map (`passage`); `PASSAGE.anchor_id` is unique, a second passage on the same anchor
would be `passage_duplicate_anchor` (none in the data). The 2,046 Mishnah passages' `match_templates` become
`match_template` rows owned by the passage (the structures loader had left `passage_id` empty); `ref_list` and `same_as`
are not migrated (`same_as` is flagged if present).
L10. **Address aliases** (17,845: Zohar 17,036, Mekhilta 809) are copied verbatim from `legacy_ref_data` (`old_address` is
the URL-form key, `new_address` the value, possibly a range); every `new_address` is also resolved and an unresolvable
one is flagged (`alias_target_unresolved`) but kept.
L11. **`term.anchor_id`** (54 parasha terms) from Mongo `term.ref`, through the same resolver and `AnchorWriter`.
L12. **Subsets and reruns.** `--titles` / `--limit`: the Mongo links with an end whose ref starts with a title of the subset
(prefix regexes on `refs.0/1`) are read, links with an end in the subset's works are kept (`links_out_of_scope` counts
the rest), and the links already in Postgres with an end in those works are deleted first. A full run empties
`link_end_detail`, `link_end`, `link`, `link_source` with TRUNCATE (no CASCADE: it fails if another table points at
them). `--resume` continues after the last done `refs:<n>` / `links:<n>` unit (the checkpoint keeps the last ref and the
last `_id` and a signature of the scope, so a resume with other `--titles` starts over); `dedupe` always reruns.
`--validate-only` writes no model rows (the trigger is disabled inside each rolled-back unit), still fills the ref
cache, and finds only duplicates inside a batch.

**Owner rulings of 2026-11-26 (this round)**

31. Link ends: a link end must name an existing chunk or anchor (`link_end_exactly_one_target` CHECK plus the
    `chunk_id` / `anchor_id` foreign keys); a link with an end on a segment with no text is dropped and reported
    (`link_end_unresolved`, reason `segment_has_no_text`). There is no ref-as-written column.
32. Found-in edition recovery (`text_model/migration/found_in.py`): a `source_text_oid` naming no migrated version is
    recovered by a history record, by the source work having a single version, or by exactly one version of the
    source work having text at every source end; otherwise null and reported. Report: `reports/found_in_recovery.md`.
33. Ref-topic links: a `toTopic` that is no topic (also through `_old_slug`) drops the link and is reported;
    `user_votes` is numeric and holds the averages as they are.
34. Topics: `topic.external_links` = `{kind: {url, data_source_slug}}`; `topic_link_type.scope` =
    `{from: [slug], to: [slug]}` as in Mongo (slugs that are no topic are kept and reported); no title mirrors; slug
    is text (long slugs load, `long_slug` info); an empty slug is skipped (`empty_slug`). The topics loader writes its
    problems to `text_model_migration.problem`.
35. `website.updated_at` = Mongo `lastUpdated`.
36. `ref_topic_link.original_start_char` / `original_end_char` (owner ruling D, 2026-11-26): Mongo `charLevelData`
    `startChar` / `endChar`, set only for links whose offsets were not converted to plain-text offsets (and only when
    both are integers); the converted offsets stay on `resource_target`.
37. Alt-structure leaves that name a section by its first segment (owner ruling 2026-11-26, rule
    `FIRST_SEGMENT_SECTION_LEAVES` in `refnodes.py`, a module switch): grouped per (alt structure, target schema node);
    the group qualifies when every depth-0 leaf into that node resolves to one chunk placed at a depth-2 address `(n, 1)`,
    no two leaves name the same section, there are at least 2 and they name at least 80% of the node's sections. Then
    `end_chunk_id` = the section's last chunk (greatest ordinal with address prefix `(n)`); `start_chunk_id` and the
    addresses are unchanged (the written `wholeRef`, `(n, 1)`). Any other leaf in the group (a later segment, a section, a range) disqualifies it;
    depth-3 nodes never qualify (Tosafot Rabbi Akiva Eiger on Mishnah: leaves per comment). Criterion chosen over a
    title list: the depth-2 plus all-first-segment test selects exactly Seder HaDorot (3 structures) and Sefer Puah (16
    nodes), plus 3 commentaries whose sections have one segment (no change). Result: 212 ends extended (110 + 102),
    flagged per group as `alt_first_segment_leaves_cover_section` (info). Numeric addresses stay (no names as addresses).

**Word forms loader decisions (domain `word_forms`, `text_model/migration/word_forms.py`; numbers in `reports/load_word_forms.md`; owner approval of 2026-12-10 for migration `0023`)**

38. One WORD_FORM row per `word_form` document (370,008), id from the id map (entity `word_form`, key the MongoDB
    `_id`); `c_form` -> `consonantal_form` (null in 333 documents); `language_code` (126,785 documents) is not kept,
    no lookup reads it. Units: `stale` (rows of forms gone from MongoDB), then one unit per `--batch-size` forms in `_id`
    order, each deleting its forms' rows and writing them again (idempotent; `--resume` works).
39. `attested_chunk_ids` = the chunks of the stored `refs`, deduplicated and sorted: a segment ref gives its chunk, a
    range (74) or section (5) its FIRST chunk, so that the lookup's "attested at a ref" (a string prefix of the stored
    ref, `refs: {$regex: "^<ref>"}`) keeps its meaning (`text_model/repository/api_lexicon.py`, `prefix_place`). A
    ref naming no chunk is dropped and reported once per distinct ref (`ref_unresolved`, warning): 25,669 of 163,016
    (25,660 segments without text, mostly in tractates whose segmentation changed since the forms were made; 8 that do
    not parse; 1 empty range). 308 stored refs are not in normal form (`Bereishit Rabbah 18:1`); they resolve through
    `Ref` and are reported as info (`ref_not_in_normal_form`).
40. One WORD_FORM_LOOKUP row per entry a lookup names: the entries of `parent_lexicon` with that `headword` (30,426
    lookups name several, Strong's repeated headwords), narrowed by `strong_number` against the entry's
    `content.strong_number` when the lookup has one (544); `primary: true` (745) -> `is_primary`; two lookups of one form
    naming the same entry give one row, primary when either is. 601,772 lookups -> 642,913 rows. A lookup naming no
    entry has no row and is reported (`lookup_names_no_entry`, 220: 201 BDB Augmented Strong, 19 Klein); its form is
    kept, since a form narrows the lookup at a ref whatever it names.
41. Entries and chunks are read at load time: rerun `word_forms` after `structures` or `texts`; their `--truncate`
    empties it first (`DOWNSTREAM` in `text_model/migration/__init__.py`). `WordForm` (the old class) stays on MongoDB,
    so a form written through it reaches the tables only by rerunning the loader.
