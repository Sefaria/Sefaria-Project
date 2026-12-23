"""
Golden-master ("parity") tests for the text read-path HTTP APIs: texts v1/v3, index, shape, versions, links, related,
name, terms, dictionary, bulktext, downloads and more (the corpus is in cases.py).

They pin today's responses so a re-implementation of text storage (Index, Version, links, version state) can prove it
serves the same bytes-that-matter. Every request is a GET; nothing is saved.

    # 1. Record snapshots from the current (Mongo) implementation -- one command:
    SEFARIA_PARITY_MODE=record venv/bin/pytest sefaria/tests/parity -m parity -q

    # 2. Compare against them (the default mode):
    venv/bin/pytest sefaria/tests/parity -m parity -q

Snapshots go to sefaria/tests/parity/snapshots/ (gitignored) or to $SEFARIA_PARITY_SNAPSHOT_DIR. They depend on the
local library dump, so with no snapshot on disk a compare test skips instead of failing; CI never has them. The tests
also carry the `deep` marker, so the CI selection (-m "not deep and not failing") leaves them out. To compare a
different transport, see BACKENDS in harness.py and set SEFARIA_PARITY_BACKEND; to compare the Postgres text storage,
set SEFARIA_TEXT_BACKEND=postgres (compare mode only; the accepted differences are in expected_differences.py).

Run it while nothing else writes to the database: library-wide responses (ToC, title lists, links of popular refs) pick
up records other suites create. Known throwaway titles are filtered (harness.DEFAULT_FIXTURE_TITLE_RE), new ones are
not. A run takes about 5-7 minutes on an idle machine, plus 1-2 minutes of library start-up.
"""

import datetime
import subprocess

import pytest
from django.test import override_settings

from sefaria.tests.parity import expected_differences, harness
from sefaria.tests.parity.cases import CASES

pytestmark = [pytest.mark.parity, pytest.mark.deep]


@pytest.fixture(scope="session")
def parity_backend(django_db_blocker):
    """
    Build the library caches the way a production web worker does at boot (reader.startup.init_library_cache), minus
    the linker, which no case uses. Without this some views fail (e.g. the v1 texts API needs the ToC tree).
    The Django database is unblocked for reads only: anonymous GETs read topic pools and similar admin-managed data.
    """
    from reader.startup import init_library_cache

    harness.check_text_backend(harness.mode())
    with django_db_blocker.unblock(), override_settings(ENABLE_LINKER=False):
        init_library_cache()
    backend = harness.get_backend()
    yield backend
    if harness.mode() == harness.RECORD:
        harness.write_manifest(_manifest(backend))


def _manifest(backend) -> dict:
    from sefaria.settings import SEFARIA_DB

    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False
        ).stdout.strip()
    except OSError:
        commit = None
    return {
        "recorded_at": datetime.datetime.now(datetime.UTC).isoformat(),
        "backend": backend.name,
        "text_backend": harness.text_backend(),
        "mongo_db": SEFARIA_DB,
        "git_commit": commit,
        "case_count": len(CASES),
        "format": harness.SNAPSHOT_FORMAT_VERSION,
    }


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_text_api_parity(case, parity_backend, django_db_blocker):
    if harness.mode() == harness.COMPARE and not harness.snapshot_path(case).exists():
        pytest.skip(f"No snapshot for this case in {harness.snapshot_dir()}. Record with SEFARIA_PARITY_MODE=record.")

    with django_db_blocker.unblock():
        raw = parity_backend.fetch(case)
    actual = harness.normalize(case, raw)

    if harness.mode() == harness.RECORD:
        harness.write_snapshot(case, actual, parity_backend.name)
        return

    snapshot = harness.read_snapshot(case)
    assert snapshot["format"] == harness.SNAPSHOT_FORMAT_VERSION, "Snapshot format changed; re-record the snapshots."
    assert snapshot["url"] == case.url, "The case changed since it was recorded; re-record the snapshots."
    expected = snapshot["response"]
    if expected != actual and harness.text_backend() != "mongo":
        from collections import Counter

        from sefaria.tests.parity.expected_rules import log_rule_use

        counts = Counter()
        actual, _used = expected_differences.accept(
            "http", case.id, "", harness.text_backend(), expected, actual, counts
        )
        if expected == actual:
            log_rule_use("http", case.id, "", counts)
        else:
            # the recompute oracles (sefaria/tests/parity/oracles.py): decided differences proved by repeating the
            # request with MongoDB's behaviour switched back
            from sefaria.tests.parity.oracles import explain_and_log

            def recompute():
                with django_db_blocker.unblock():
                    return harness.normalize(case, parity_backend.fetch(case))

            def matches(value):
                value, _used = expected_differences.accept("http", case.id, "", harness.text_backend(), expected, value)
                return value == expected

            if explain_and_log("http", case.id, "", recompute, matches, counts):
                actual = expected
    assert expected == actual, (
        f"GET {case.url} differs from the snapshot recorded with backend {snapshot['recorded_with']!r} "
        f"(this run: {parity_backend.name!r}, text storage {harness.text_backend()!r}).\n"
        f"{harness.diff(expected, actual)}"
    )
