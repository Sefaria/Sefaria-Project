"""
Clean up Halachipedia's records in the webpages collection.

The linker runs on every MediaWiki view of a Halachipedia page: old revisions (oldid=), diffs (diff=),
mobile and printable views, and links carrying tracking params. Each view has its own URL, so each one
became its own webpages record with the page's full set of refs. These records are roughly half of all
refs in the webpages collection.

This script:
  1. Adds `bad_urls` regexes for revision and diff URLs to the Halachipedia record in the websites
     collection, so WebPage.add_or_update_from_linker stops saving them. Their text differs from the
     current page, so they are excluded rather than merged.
  2. Adds the "mediawiki title only" normalization rule, so mobile, printable and tracking-param views
     of a page save to `index.php?title=X`.
  3. Deletes the revision and diff records from `webpages` and `webpages_text`.
  4. Merges the remaining records that now normalize to the same URL, in `webpages` (with
     dedupe_webpages, which sums linkerHits and keeps the most recent refs) and in `webpages_text`.

Dry run by default. Pass --execute to write.

    ./run scripts/clean_halachipedia_webpages.py              # report only
    ./run scripts/clean_halachipedia_webpages.py --execute    # update websites, delete and merge

Deletes run in batches (--batch-size, default 1000) with a pause between them (--pause, default 1s)
to keep the load on prod low.
"""

import argparse
import re
import time
from collections import defaultdict
from urllib.parse import parse_qs, unquote, urlparse

import django

django.setup()

from sefaria.helper.webpages import mediawiki_title_only, normalize_url  # noqa: E402
from sefaria.model.webpage import WebPageSet, WebSite, dedupe_webpages  # noqa: E402
from sefaria.system.cache import gen_cache  # noqa: E402
from sefaria.system.database import db  # noqa: E402

SITE_NAME = "Halachipedia"
NEW_NORMALIZATION_RULE = "mediawiki title only"

# Python `regex` (WebPage.should_be_excluded) and Mongo $regex (clean_webpages) both accept these.
# `(amp;)?` catches older records saved with an escaped `&amp;`.
# `diff=` needs the `=`, so `diff-type=` alone does not match.
# A printable view of a revision has `oldid=`; a printable view of the current page is merged by the
# normalization rule instead.
NEW_BAD_URLS = [
    r"halachipedia\.com\/.*[?&](amp;)?oldid=",
    r"halachipedia\.com\/.*[?&](amp;)?diff=",
]

DOMAIN_PREFIX = r"^https?:\/\/(www\.)?"
DOMAIN_QUERY = {"url": {"$regex": DOMAIN_PREFIX + r"halachipedia\.com"}}
EXCLUDE_QUERY = {"url": {"$regex": DOMAIN_PREFIX + "(" + "|".join(NEW_BAD_URLS) + ")"}}
REMAINING_QUERY = {"$and": [DOMAIN_QUERY, {"url": {"$not": re.compile("|".join(NEW_BAD_URLS))}}]}


def page_title(url):
    """The MediaWiki page a URL views, used only for reporting."""
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    if "title" in query:
        return query["title"][0].replace(" ", "_")
    match = re.match(r"/index\.php/(.+)", parsed.path)
    return unquote(match.group(1)) if match else None


def normalized_with_new_rule(url):
    """The URL a record will normalize to once the new rule is on the websites record."""
    return mediawiki_title_only(normalize_url(url))


def report():
    total = db.webpages.count_documents(DOMAIN_QUERY)
    kept_titles = set()
    excluded_titles = defaultdict(int)
    excluded_refs = 0
    normalized_groups = defaultdict(int)
    bad_re = re.compile("|".join(NEW_BAD_URLS))
    for doc in db.webpages.find(DOMAIN_QUERY, {"url": 1, "refs": 1}):
        title = page_title(doc["url"])
        if bad_re.search(doc["url"]):
            excluded_titles[title] += 1
            excluded_refs += len(doc.get("refs", []))
        else:
            kept_titles.add(title)
            normalized_groups[normalized_with_new_rule(doc["url"])] += 1

    excluded = sum(excluded_titles.values())
    remaining = total - excluded
    print(f"Halachipedia webpages: {total}")
    print(f"  revision/diff records to delete: {excluded} ({excluded_refs} refs)")
    print(f"  remaining records: {remaining}, which merge into {len(normalized_groups)} records")
    print(f"webpages_text revision/diff records to delete: {db.webpages_text.count_documents(EXCLUDE_QUERY)}")

    print("Most duplicated titles among deleted records:")
    for title, n in sorted(excluded_titles.items(), key=lambda kv: -kv[1])[:10]:
        print(f"  {n:6d}  {title}")

    print("Largest merges:")
    for url, n in sorted(normalized_groups.items(), key=lambda kv: -kv[1])[:10]:
        print(f"  {n:6d}  {url}")

    orphaned = sorted(t for t in excluded_titles if t not in kept_titles and t)
    print(
        f"{len(orphaned)} titles have only revision/diff records and will drop out until someone loads "
        f"the current page again:"
    )
    for title in orphaned:
        print(f"  {title}")


def update_website(execute):
    site = WebSite().load({"name": SITE_NAME})
    if site is None:
        raise SystemExit(f"No websites record named {SITE_NAME!r}")
    bad_urls = list(getattr(site, "bad_urls", []))
    rules = list(getattr(site, "normalization_rules", []))
    bad_urls_to_add = [r for r in NEW_BAD_URLS if r not in bad_urls]
    add_rule = NEW_NORMALIZATION_RULE not in rules
    print(f"\nCurrent bad_urls: {bad_urls}")
    print(f"Adding to bad_urls: {bad_urls_to_add or 'nothing, already present'}")
    print(f"Current normalization_rules: {rules}")
    print(f"Adding normalization rule: {NEW_NORMALIZATION_RULE if add_rule else 'nothing, already present'}")
    if execute and (bad_urls_to_add or add_rule):
        site.bad_urls = bad_urls + bad_urls_to_add
        site.normalization_rules = rules + ([NEW_NORMALIZATION_RULE] if add_rule else [])
        site.save()
        # normalize_url and should_be_excluded read the websites record through this cache
        gen_cache.invalidate("websites_data")
        print("websites record saved and websites_data cache invalidated")


def delete_in_batches(collection, query, batch_size, pause):
    """Deletes the records matching `query` by _id, `batch_size` at a time with `pause` seconds between
    batches, so the index writes (refs and expandedRefs are large multikey indexes) do not build up
    replication lag on prod. The _ids are collected first, so the deletes do not disturb the read cursor."""
    ids = [doc["_id"] for doc in collection.find(query, {"_id": 1})]
    deleted = 0
    for start in range(0, len(ids), batch_size):
        result = collection.delete_many({"_id": {"$in": ids[start : start + batch_size]}})
        deleted += result.deleted_count
        print(f"  {collection.name}: deleted {deleted}/{len(ids)}", flush=True)
        if start + batch_size < len(ids):
            time.sleep(pause)
    return deleted


def delete_excluded(batch_size, pause):
    print()
    deleted = delete_in_batches(db.webpages, EXCLUDE_QUERY, batch_size, pause)
    print(f"Deleted {deleted} revision/diff webpages records")
    deleted = delete_in_batches(db.webpages_text, EXCLUDE_QUERY, batch_size, pause)
    print(f"Deleted {deleted} revision/diff webpages_text records")


def dedupe_webpages_text():
    """webpages_text has no timestamp, so the record already at the normalized URL wins; otherwise the
    first variant found is renamed to it."""
    renamed = deleted = 0
    for doc in db.webpages_text.find(REMAINING_QUERY, {"url": 1}):
        norm = normalize_url(doc["url"])
        if norm == doc["url"]:
            continue
        if db.webpages_text.find_one({"url": norm}, {"_id": 1}):
            db.webpages_text.delete_one({"_id": doc["_id"]})
            deleted += 1
        else:
            db.webpages_text.update_one({"_id": doc["_id"]}, {"$set": {"url": norm}})
            renamed += 1
    print(f"webpages_text: {deleted} duplicates deleted, {renamed} renamed to their normalized URL")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--execute", action="store_true", help="write changes (default is a dry run)")
    parser.add_argument("--batch-size", type=int, default=1000, help="records deleted per batch (default 1000)")
    parser.add_argument("--pause", type=float, default=1.0, help="seconds to wait between delete batches (default 1)")
    args = parser.parse_args()

    report()
    update_website(args.execute)
    if not args.execute:
        print("\nDry run. Pass --execute to update the websites record, delete and merge.")
        return
    delete_excluded(args.batch_size, args.pause)
    print("\nMerging webpages that normalize to the same URL")
    dedupe_webpages(WebPageSet(REMAINING_QUERY), test=False)
    dedupe_webpages_text()


if __name__ == "__main__":
    main()
