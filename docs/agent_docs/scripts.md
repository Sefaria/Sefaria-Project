# Scripts Directory

> Source: `scripts/` (~315 .py files, ~238 at top level)

## Purpose

Operational and one-off scripts for the Sefaria data pipeline: importing new books and lexicons, running data migrations, generating links, validating text structure, syncing with third-party services (Salesforce, NationBuilder), exporting data, and running recurring maintenance jobs (sitemaps, Elasticsearch reindexing, trend recalculation). Most are standalone Django-aware scripts that import directly from `sefaria.model` and operate against the live Mongo database.

## Subdirectories

### `scripts/books/`

Index-creation scripts for specific books that need custom structural logic (e.g. `mekhilta_derashbi_index.py`, `moreh_index.py`, `orot_index.py`). Use when adding a book whose structure can't be loaded through the standard JSON ingestion.

### `scripts/linker_books/`

Utilities for preparing book indexes for Linker v3 — bulk alt-title generation, commentary title munging, index modification for linker recognition, and LLM-based DH (dibur hamatchil) extraction. See `linker_books_utils.py` for shared helpers.

### `scripts/lexicon/`

Ingestion and cleanup for dictionary / wordform data: Strong's Enhanced Lexicon, Rashi's La'az glosses, Mishnah terms, Bible word forms. Used when adding a new lexicon or fixing wordform structure.

### `scripts/scheduled/`

Recurring jobs invoked by cron / k8s CronJobs. Includes:

- `generate_sitemaps.py` — rebuilds sitemap XMLs
- `reindex_elasticsearch_cronjob.py` / `_ES6.py` — ES reindexing
- `index_from_queue.py` — processes the ES indexing queue
- `recalculate_trends.py`, `recalculate_secondary_topic_data.py` — trend/topic aggregates
- `nation_builder_sync.py` — CRM sync
- `send_email_notifications.py` — daily/weekly digest mailer
- `webpages_cronjob.py`, `parse_rambi_webpages.py` — webpage link ingestion
- `regenerate_long_cached_data.py`, `metrics.py`

### `scripts/migrations/`

Formal one-shot schema/data migrations (e.g. `add_topic_images.py`, `migrate_good_to_promote_to_topic_pools.py`). Sparsely populated — most historical migrations live as ad-hoc scripts at the top level.

### `scripts/mishnah_map_validation/`

Validates the mapping between Mishnah references embedded in Talmud and standalone Mishnah refs (`mishnah_map_validation.py`, `ingest_new_links.py`).

### `scripts/workflowy/`

Integration with Workflowy outlines — `parse_index_and_version.py` turns a Workflowy export into an index + version document.

### `scripts/archive/`

Deprecated or historical scripts kept for reference (Onkelos link adders, old Mishneh Torah splitters, merge scripts for specific commentaries, Nation Builder tag sync, etc.). Do not rely on these working against current schema.

### `scripts/setup/`

Developer onboarding — currently only `setup_hooks.sh` for installing git hooks.

## Top-Level Scripts

The ~238 files at the root of `scripts/` are largely ad-hoc, one-off utilities. Broad categories by filename prefix:

- **`add_*`** — add fields, links, or related objects (e.g. `add_ramban_links.py`, `add_corpora.py`, `add_all_links.py`, `add_licenses.py`)
- **`fix_*`** — data corrections (e.g. `fix_bad_sheet_refs.py`, `fix_rashi_double_quotes.py`, `fix_jagged_arrays.py`)
- **`delete_*` / `clean_*`** — data cleanup (e.g. `delete_spam_users.py`, `delete_duplicate_profiles.py`, `delete_duplicate_links.py`, `clean_talmud.py`, `cleanup_linker_cache.py`)
- **`find_*`** — diagnostic queries (e.g. `find_broken_links.py`, `find_non_english_versions.py`, `find_unique_words.py`)
- **`check_*`** — validation (`check_kehot.py`, `check_english_hebrew_section_lengths.py`)
- **`export_*`** — data exports (`export_all.py`, `export_jps.py`, `export_users_not_in_salesforce.py`)
- **`convert_*` / `change_*`** — structural transformations (`convert_to_complex_text.py`, `change_address_types.py`)
- **`count_*` / `*_stats.py`** — reporting (`bavli_word_count.py`, `daf-yomi-stats.py`, `contributor_stats.py`)
- **Book-specific importers** — e.g. `arukh_hashulchan.py`, `bootstrap_topics.py`, `ImportAshlagTopics.py`, `catch_refs_yerushalmi_translation.py`

### Publishing new books from a cauldron to prod: `export_books` / `import_books`

Use this, not `move_draft_text.py` / `move_many_texts.sh`, to publish new books from a cauldron. Saving books
through the API saves one Index at a time, and every save makes every prod web process and Celery worker
rebuild its index maps and TOC at once; dozens in a row took every prod web pod down (2026-12-02).

Two Django management commands, each run as a Kubernetes job inside its own cluster:

```bash
# 1. In the cauldron: validate the books and write them to one file in a private bucket. Changes nothing.
scripts/k8s/run-book-copy.sh dev <cauldron> export_books --category "A/B/C"      # or --titles "X" "Y"
# 2. In prod: a dry run, then the real thing (~90 minutes, most of it waiting between pods)
scripts/k8s/run-book-copy.sh prod production import_books --latest <cauldron>
scripts/k8s/run-book-copy.sh prod production import_books gs://<bucket>/<file> --execute
# Later
scripts/k8s/run-book-copy.sh prod production import_books --list
scripts/k8s/run-book-copy.sh prod production import_books --resume <run>          # finish a run that stopped
scripts/k8s/run-book-copy.sh prod production import_books --undo <run> --execute  # remove what a run inserted
```

Run the script with no arguments for every option. The dry run ends with the `--execute` command for the exact file
it checked (step 2 above), so a newer export can't slip in between. The script only starts the job and shows its log; closing it, or the laptop, doesn't stop the job. To rehearse,
import into another cauldron (`dev <other cauldron> import_books ...`).

**Setup, once:** `cronJobs.bookCopy.enabled: true` in the Helm values of the cauldron and of prod. That adds a
suspended CronJob (the job template) and a service account that may list and delete pods. Exports go to
`gs://sefaria-mongo-backup/book_copy/` (private; `cronJobs.bookCopy.bucket`). Nothing deletes old ones.

- **Export** (`sefaria/helper/book_export.py`, ORM): validates the books, their versions and link refs, and
  lists what they need (terms, categories, author topics, base texts). `--titles` takes main titles only. Links that
  cite a book by an alternate title are included.
- **Plan** (`sefaria/helper/book_copy.py`, plain pymongo): a book is dropped if any of it is already on the
  destination, by title or by `_id` (a cauldron starts as a copy of prod, so the same `_id` under another title is a
  book renamed on prod since); if one of its titles or its sections' titles collides; if its base text or an author
  topic is missing; or if it (or its category, a version or its base text) is marked `unreleased`. Terms and
  categories already there are skipped, and so are links whose other ref is nowhere. The dry run stops here.
- **Insert**: raw documents, plus search-queue items. The run, and the `_id` and a hash of every document, are
  recorded first, in the destination's Mongo (`book_copy_runs`, `book_copy_run_ids`), so anyone can undo or
  resume it. Only one copy, undo or resume works at a time (`book_copy_locks`).
- **Refresh** (`sefaria/helper/book_refresh.py`), with no cache bump: drops the shared-cache keys a starting
  process reads; restarts the web pods one at a time (each checked to serve the books, then 10 minutes to warm
  up), then the autocomplete (`name`) and Celery (`tasks`, `find-refs`) pods; checks the shared TOC; re-stamps
  `data.js`; bans the titles in Varnish; updates the book search.

Gotchas: link queries must start with a plain `^title` prefix -- any `|` in a `$regex` makes Mongo scan all
links. Don't call `library.rebuild()` in this code: it bumps `index_map`, the fleet-wide rebuild this avoids. A
sleeping (scaled-to-zero) cauldron may need waking first: open its URL. Not copied: topic links, marked-up
chunks, manuscripts, history.

`--undo` deletes only documents that are still exactly what the run inserted. It deletes nothing at all, and lists
why, if a book, version or link of the run was edited since, versions or links were added to its books, or another
book is a commentary on one of them. To remove such a book anyway, delete it on the site, then undo. If something is
edited while the undo is deleting, it puts back what it deleted. It keeps terms and categories that were edited or
that other books use by then, and warns about sheets and topic links that cite the books. It does not remove segments
the search cron already indexed; they drop out at the next full search rebuild.

## Common Patterns

Nearly every script begins with:

```python
import django

django.setup()
from sefaria.model import *
```

From there they operate directly against the Mongo collections via model classes (`Index`, `Version`, `Ref`, `Link`, `UserProfile`, `Topic`, etc.) or the raw `sefaria.system.database.db` handle. Most accept command-line arguments via `argparse` or `sys.argv`; many support a `--dry-run` flag for destructive operations. Output is usually printed to stdout and/or written to a CSV alongside the script.

Scripts assume Django settings are available — i.e. `DJANGO_SETTINGS_MODULE` points at `sefaria.settings` and `sefaria/local_settings.py` is configured with a reachable Mongo instance.

## Running Scripts

From the project root, with the Sefaria virtualenv active and `local_settings.py` pointing at the target database:

```bash
python scripts/<script_name>.py [args]
```

Scheduled jobs are invoked identically but wired up through the Helm chart / k8s CronJobs rather than run by hand. For destructive scripts, prefer running against a staging database first and use `--dry-run` when the script supports it.
