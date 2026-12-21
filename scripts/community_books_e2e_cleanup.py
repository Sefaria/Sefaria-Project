"""Delete the community books an e2e run created, by run-id title prefix.

    python scripts/community_books_e2e_cleanup.py [--prefix e2e-] [--count-only]

Books are removed through the model (Index.delete, which cascades to versions and version
states), then the originals the submitters uploaded are removed from local storage. The script
refuses any database that is not in ALLOWED_DATABASES and prints the number of matching books
left, so a clean run prints 0.
"""

import argparse
import os
import re
import shutil
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

DEFAULT_PREFIX = "e2e-"
MIN_PREFIX_LENGTH = 4
LOCAL_HOSTS = ("localhost", "127.0.0.1")
# database name -> hosts it may be reached on (None: any host). "sefaria" is also the production
# name, so it is allowed on the local e2e Mongo only; the cauldron's restored database is named
# "<SEFARIA_DB>-<deployEnv>" (helm-chart restore.dynamicName).
ALLOWED_DATABASES: dict[str, tuple[str, ...] | None] = {
    "sefaria": LOCAL_HOSTS,
    "sefaria-community-books": None,
}


class RefusedError(Exception):
    pass


@dataclass(frozen=True)
class CommunityBookRef:
    title: str
    submitted_by: int


class BookRepository(Protocol):
    def find_by_prefix(self, prefix: str) -> list[CommunityBookRef]: ...

    def delete(self, title: str) -> None: ...


def check_database_allowed(db_name: str, host: str) -> None:
    if db_name not in ALLOWED_DATABASES:
        raise RefusedError(f"Refusing to clean database {db_name!r}: allowed are {sorted(ALLOWED_DATABASES)}")
    hosts = ALLOWED_DATABASES[db_name]
    if hosts is not None and host not in hosts:
        raise RefusedError(f"Refusing to clean database {db_name!r} on host {host!r}: allowed hosts are {hosts}")


def check_prefix(prefix: str) -> None:
    if len(prefix) < MIN_PREFIX_LENGTH:
        raise RefusedError(f"Refusing prefix {prefix!r}: it must be at least {MIN_PREFIX_LENGTH} characters")


def title_matches_prefix(title: str, prefix: str) -> bool:
    return title.startswith(prefix)


def prefix_pattern(prefix: str) -> str:
    return "^" + re.escape(prefix)


def remove_stored_originals(root: Path, submitter_ids: Iterable[int]) -> int:
    """Remove each submitter's upload folder under the local storage root; returns folders removed."""
    removed = 0
    for user_id in sorted(set(submitter_ids)):
        folder = Path(root) / "uploads" / str(int(user_id))
        if folder.is_dir():
            shutil.rmtree(folder)
            removed += 1
    return removed


def cleanup(
    repo: BookRepository,
    prefix: str,
    remove_originals: Callable[[Iterable[int]], int],
) -> int:
    """Delete every book whose title starts with prefix; returns how many matching books are left."""
    check_prefix(prefix)
    books = repo.find_by_prefix(prefix)
    for book in books:
        repo.delete(book.title)
    remove_originals(book.submitted_by for book in books)
    return len(repo.find_by_prefix(prefix))


class ModelRepository:
    """Community books in the live database, deleted through the model so its dependencies run."""

    def find_by_prefix(self, prefix: str) -> list[CommunityBookRef]:
        from sefaria.model import IndexSet

        query = {"communityBook": {"$exists": True}, "title": {"$regex": prefix_pattern(prefix)}}
        return [
            CommunityBookRef(title=idx.title, submitted_by=idx.communityBook.get("submittedBy"))
            for idx in IndexSet(query)
        ]

    def delete(self, title: str) -> None:
        from sefaria.model import Index, VersionSet

        idx = Index().load({"title": title})
        if idx is None:
            return
        VersionSet({"title": title}).delete()
        idx.delete()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--prefix", default=DEFAULT_PREFIX, help="run-id title prefix (default %(default)s)")
    parser.add_argument("--count-only", action="store_true", help="print how many books match; delete nothing")
    args = parser.parse_args(argv)

    # Run as `python scripts/...py` from anywhere: put the repo root on the path and set up Django.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")
    import django

    django.setup()
    # Read the target from settings before sefaria.system.database connects to it.
    from sefaria.settings import MONGO_HOST, SEFARIA_DB

    try:
        check_database_allowed(SEFARIA_DB, MONGO_HOST)
        check_prefix(args.prefix)
    except RefusedError as error:
        print(error, file=sys.stderr)
        return 2

    repo = ModelRepository()
    if args.count_only:
        print(len(repo.find_by_prefix(args.prefix)))
        return 0

    from django.conf import settings

    local_root = Path(getattr(settings, "COMMUNITY_BOOKS_LOCAL_ROOT", "/tmp/community-books"))
    remove = (
        (lambda ids: remove_stored_originals(local_root, ids))
        if getattr(settings, "COMMUNITY_BOOKS_STORAGE", "gcs") == "local"
        else (lambda ids: 0)
    )
    print(cleanup(repo, args.prefix, remove))
    return 0


if __name__ == "__main__":
    sys.exit(main())
