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

### Copying new books from a cauldron to prod: `copy_books_to_prod.py`

Use this, not `move_draft_text.py` / `move_many_texts.sh`, to publish new books from a cauldron. Saving books
through the API saves one Index at a time, and every save makes every prod web process and Celery worker
rebuild its index maps and TOC at once; dozens in a row took every prod web pod down (2026-12-02).

Run from a laptop. Logic in `sefaria/helper/book_copy.py` (plain pymongo); the scripts run inside pods are
files in `sefaria/helper/book_copy_pod_scripts/`. Kubernetes access uses the official `kubernetes` client with
the kubeconfig contexts `kubectl` uses; SSH uses `paramiko` (host key checked against `~/.ssh/known_hosts`,
never written).

1. **Validate on the cauldron with the ORM**, in a scratch pod cloned from its web pod (a second library
   inside a live web container OOM-killed it): the books, their versions and link refs, and what they need
   (terms from schema and alt structs, category terms, `collective_title`, author topics, category paths).
2. **Check the destination** (raw pymongo; cauldron Mongo by Kubernetes port-forward, prod Mongo by SSH
   through the jump host): a book is dropped if its index, texts, vstate or links exist there, a title
   collides, its base text is missing, or an author topic is missing; terms and categories already there are
   skipped. Links whose other ref is nowhere are skipped. Dry run stops here.
3. **`--execute`**: raw inserts (term, category, index, vstate, texts, links, search-queue items), ids
   recorded in `~/.sefaria/book_copy/<timestamp>/run.json`.
4. **Refresh without a cache bump**: drop the shared-cache keys a starting process reads, restart the web
   pods one at a time (each checked to serve the books from its own gunicorn, then 10 minutes to warm up --
   ~70 minutes on prod), check every pod and the TOC, re-stamp `data.js`, ban the titles in Varnish.
   If the shared TOC lacks the books (a text saved on a not-yet-restarted process publishes that process's old
   TOC), one more pod is restarted to rebuild it.

```bash
export SEFARIA_PROD_JUMP=<user>@<jump host>        # not in the repo (public)
python scripts/copy_books_to_prod.py --cauldron <name> -f <key, chmod 600> --category "A/B/C"   # dry run
... --execute
python scripts/copy_books_to_prod.py --undo <run dir> -f <key>    # remove what a run inserted, refresh
python scripts/copy_books_to_prod.py --resume <run dir>           # finish a run that stopped part way
... --to-cauldron <other cauldron>                                # rehearse anywhere but prod; no key
```

Gotchas: link queries must start with a plain `^title` prefix -- any `|` in a `$regex` makes Mongo scan all
links. A sleeping (scaled-to-zero) cauldron has no web pod; open its URL first. Not copied: topic links,
marked-up chunks, manuscripts, history. Needs `SharedCacheMiddleware` adopting the shared `last_cached` (else
browsers keep an old `data.js` TOC).

Tasks and name-service pods are not restarted; they learn the books on their next restart. Until then, a version
POSTed through the API runs on a tasks pod and publishes that pod's old TOC, so the new books drop out of the
site's TOC: `/admin/reset/toc` puts them back.

`--undo` keeps terms and categories that other books use by then, refuses if another book is a commentary on one
of the run's books, and warns about versions and links added since. It does not remove search documents the cron
already indexed; they drop out at the next full search rebuild.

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
