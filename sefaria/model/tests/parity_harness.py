"""
Golden-master ("parity") snapshot machinery for the text-storage migration.

Not collected by pytest (the filename does not match the ``python_files`` globs in pytest.ini); it is
imported by the ``*_parity*_test.py`` modules next to it, and is deliberately generic so other parity
suites (e.g. HTTP-level ones) can reuse it.

Modes -- environment variable ``SEFARIA_PARITY_MODE`` (shared with the HTTP parity suite):

* ``compare`` (default): recompute every case and diff it against its snapshot. A case with no
  snapshot SKIPS, so a checkout without recorded snapshots (CI) stays green.
* ``record``: (re)write every snapshot from the current implementation.

Snapshot location -- ``SEFARIA_ORM_PARITY_SNAPSHOT_DIR`` (default ``sefaria/model/tests/parity_snapshots/``, kept
out of git by a ``.gitignore`` the harness writes into it). Snapshots depend on the local DB dump, so they are never
committed.

Storage backend -- ``SEFARIA_TEXT_BACKEND`` (``mongo`` default, or ``postgres``), shared with the HTTP suite
(``sefaria.tests.parity.harness.text_backend``). ``sefaria/conftest.py`` applies it to
``settings.TEXT_STORAGE_BACKEND`` before the model is imported; :func:`configure_backend` (the single place every
parity test goes through) checks that it did. Snapshots are recorded with ``mongo`` only; a compare on ``postgres``
accepts exactly the reviewed differences of ``sefaria/tests/parity/expected_differences.py`` and nothing else. The
value is written into every snapshot's metadata.

Canonical form (:func:`canon`) is JSON-able and loss-free for everything the read path returns:

* ``Ref`` -> ``{"$ref": normal()}``; ``Index`` -> ``{"$index": title}``; ``Version`` ->
  ``{"$version": [title, versionTitle, language]}``; schema nodes -> ``{"$node": [class, index title,
  full title]}``; ``JaggedArray`` -> ``{"$ja": array}``.
* sets/frozensets -> ``{"$set": sorted members}``; tuples -> lists; dict key order is irrelevant
  (snapshots are dumped with ``sort_keys``). List order is preserved -- callers that know a list's order
  is undefined (Mongo natural order) must wrap it in :func:`multiset`.
* Mongo ``ObjectId`` values are storage-specific surrogate keys: ``_id`` keys holding one (or its 24-hex
  string form) are dropped
  and any other ``ObjectId`` value becomes ``"$oid"``. Nothing else (dates included) is masked.
* exceptions -> ``{"$exception": class name, "message": ...}`` (hex addresses normalized), so current
  error behaviour is pinned too. Writes attempted during a read (see :func:`read_only`) surface as
  ``{"$write_blocked": "<collection>.<method>"}``.
* anything else raises :class:`Uncanonicalizable`, which fails the test instead of silently losing data.

Large values are stored compacted (:func:`compact`): any list/string whose JSON is bigger than
``INLINE_BYTES`` becomes a digest with its length, head, tail and per-bucket hashes, so a diff still
points at the index range that changed.
"""

import contextlib
import datetime
import functools
import hashlib
import json
import math
import os
import re
import threading
from pathlib import Path

import pytest

# The mode switch is shared with the HTTP parity suite (sefaria/tests/parity), so one SEFARIA_PARITY_MODE drives
# both. Snapshots are NOT shared: that suite's snapshot directory gets wiped and re-recorded wholesale, so this
# suite keeps its own (SEFARIA_ORM_PARITY_SNAPSHOT_DIR, default sefaria/model/tests/parity_snapshots/, which
# ignores itself through a generated .gitignore).
from sefaria.tests.parity import expected_differences
from sefaria.tests.parity.harness import COMPARE, MODE_ENV, RECORD, check_text_backend, mode, text_backend

SNAPSHOT_DIR_ENV = "SEFARIA_ORM_PARITY_SNAPSHOT_DIR"
DEFAULT_SNAPSHOT_DIR = Path(__file__).resolve().parent / "parity_snapshots"
BACKEND_ENV = "SEFARIA_TEXT_BACKEND"
EXCLUDE_ENV = "SEFARIA_PARITY_EXCLUDE_RE"

HARNESS_VERSION = 1
INLINE_BYTES = 48 * 1024
DIGEST_BUCKETS = 32
MAX_DIFF_LINES = 40

# Records created by other test suites (concurrently, on the same DB) must not leak into snapshots.
# Default: "ZZ..." titles, the write-path suite's "WPChar ..." records, the fixed titles the existing model tests
# create (text_test.py), and anything containing "test" except the real words Testament/Testimony. No real library
# title matches (checked against the local dump). Same intent as the HTTP suite's SEFARIA_PARITY_FIXTURE_TITLE_RE.
DEFAULT_EXCLUDE_RE = (
    r"^ZZ|^Third Attempt|^Bartenura \(The Next Generation\)|^Old Commentator Record|(?i:wpchar|test(?!ament|imon))"
)


def snapshot_root():
    return Path(os.environ.get(SNAPSHOT_DIR_ENV) or DEFAULT_SNAPSHOT_DIR)


def _ensure_root():
    root = snapshot_root()
    root.mkdir(parents=True, exist_ok=True)
    ignore = root / ".gitignore"
    if not ignore.exists():
        ignore.write_text("# local parity snapshots: depend on the local DB dump, never commit\n*\n", encoding="utf-8")


def backend():
    return text_backend()


@functools.lru_cache(maxsize=1)
def configure_backend():
    """
    The storage-backend check every case goes through: the settings serve the backend ``SEFARIA_TEXT_BACKEND`` asks
    for (applied by sefaria/conftest.py before the model was imported), and only ``mongo`` records snapshots.
    """
    return check_text_backend(mode())


@functools.lru_cache(maxsize=1)
def exclude_re():
    return re.compile(os.environ.get(EXCLUDE_ENV, DEFAULT_EXCLUDE_RE))


def is_excluded(title):
    return bool(title) and bool(exclude_re().search(title))


# ---------------------------------------------------------------------------------------------------------
# Read-only guard
# ---------------------------------------------------------------------------------------------------------


class ParityWriteBlocked(RuntimeError):
    pass


_WRITE_METHODS = (
    "insert_one",
    "insert_many",
    "update_one",
    "update_many",
    "replace_one",
    "delete_one",
    "delete_many",
    "find_one_and_update",
    "find_one_and_replace",
    "find_one_and_delete",
    "bulk_write",
    "drop",
)
_guard_state = threading.local()
_guard_installed = False


def _install_write_guard():
    global _guard_installed
    if _guard_installed:
        return
    from pymongo.collection import Collection

    for name in _WRITE_METHODS:
        original = getattr(Collection, name)

        def guarded(self, *args, __original=original, __name=name, **kwargs):
            if getattr(_guard_state, "depth", 0):
                raise ParityWriteBlocked(f"{self.name}.{__name}")
            return __original(self, *args, **kwargs)

        setattr(Collection, name, guarded)
    _guard_installed = True


@contextlib.contextmanager
def read_only():
    """Inside this block any pymongo write raises ParityWriteBlocked, so parity cases can never mutate the DB."""
    _install_write_guard()
    _guard_state.depth = getattr(_guard_state, "depth", 0) + 1
    try:
        yield
    finally:
        _guard_state.depth -= 1


# ---------------------------------------------------------------------------------------------------------
# Canonicalization
# ---------------------------------------------------------------------------------------------------------


class Uncanonicalizable(TypeError):
    pass


_HEX_ADDR = re.compile(r"0x[0-9a-fA-F]{6,}")
_OID_STR = re.compile(r"[0-9a-f]{24}")


def _json(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def sha(obj):
    """Stable short hash of a canonical value."""
    return hashlib.sha256(_json(obj).encode("utf-8")).hexdigest()[:24]


def multiset(items):
    """Canonicalize an iterable whose order is not defined by the implementation (e.g. Mongo natural order)."""
    return {"$multiset": sorted((canon(x) for x in items), key=_json)}


def exception_record(e):
    if isinstance(e, ParityWriteBlocked):
        return {"$write_blocked": str(e)}
    return {"$exception": type(e).__name__, "message": _HEX_ADDR.sub("0x?", str(e))[:2000]}


def capture(fn, *args, **kwargs):
    """Run fn and return its canonical result, or a canonical record of the exception it raised."""
    try:
        result = fn(*args, **kwargs)
    except Uncanonicalizable:
        raise
    except Exception as e:  # noqa: BLE001 -- pinning the exact current error behaviour is the point
        return exception_record(e)
    return canon(result)


def probe(**fns):
    """{name: capture(fn)} -- each attribute is captured independently so one exception does not hide the rest."""
    return {name: capture(fn) for name, fn in fns.items()}


def canon(obj):
    from bson import ObjectId

    from sefaria.datatype.jagged_array import JaggedArray
    from sefaria.model.abstract import AbstractMongoRecord
    from sefaria.model.schema import TreeNode
    from sefaria.model.text import AbstractIndex, Ref, Version

    if obj is None or isinstance(obj, (bool, str)):
        return obj
    if isinstance(obj, int):
        return obj
    if isinstance(obj, float):
        if not math.isfinite(obj):
            return {"$float": repr(obj)}
        return round(obj, 9)
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            # surrogate Mongo keys, also when already stringified for the client (e.g. get_links)
            if k == "_id" and (isinstance(v, ObjectId) or (isinstance(v, str) and _OID_STR.fullmatch(v))):
                continue
            out[str(k)] = canon(v)
        return out
    if isinstance(obj, (list, tuple)):
        return [canon(x) for x in obj]
    if isinstance(obj, (set, frozenset)):
        return {"$set": sorted((canon(x) for x in obj), key=_json)}
    if isinstance(obj, Ref):
        return {"$ref": obj.normal()}
    if isinstance(obj, ObjectId):
        return "$oid"
    if isinstance(obj, (datetime.datetime, datetime.date)):
        return {"$datetime": obj.isoformat()}
    if isinstance(obj, JaggedArray):
        return {"$ja": canon(obj.array())}
    if isinstance(obj, AbstractIndex):
        return {"$index": obj.title}
    if isinstance(obj, Version):
        return {"$version": [obj.title, obj.versionTitle, obj.language]}
    if isinstance(obj, TreeNode):
        index = getattr(obj, "index", None)
        try:
            full = obj.full_title("en")
        except Exception as e:  # noqa: BLE001
            full = exception_record(e)
        return {"$node": [type(obj).__name__, getattr(index, "title", None), full]}
    if isinstance(obj, AbstractMongoRecord):
        return {"$record": type(obj).__name__, "contents": canon(obj.contents())}
    raise Uncanonicalizable(f"no canonical form for {type(obj).__module__}.{type(obj).__qualname__}")


def document(value):
    """Mark a value to be stored whole, never compacted (so the expected-difference rules can see inside it)."""
    return {"$document": value}


def compact(obj):
    """Replace oversized lists/strings by a digest that still localizes differences (deterministic). Values marked
    with `document()` are kept whole."""
    if isinstance(obj, dict) and "$document" in obj:
        return obj
    if isinstance(obj, (dict, list, str)) and len(_json(obj).encode("utf-8")) <= INLINE_BYTES:
        return obj
    if isinstance(obj, dict):
        return {k: compact(v) for k, v in obj.items()}
    if isinstance(obj, str):
        return {"$digest": sha(obj), "len": len(obj), "head": obj[:200], "tail": obj[-200:]}
    if isinstance(obj, list):
        if len(obj) <= 64:
            return [compact(x) for x in obj]
        size = math.ceil(len(obj) / DIGEST_BUCKETS)
        return {
            "$digest": sha(obj),
            "len": len(obj),
            "bucket_size": size,
            "buckets": [sha(obj[i : i + size])[:12] for i in range(0, len(obj), size)],
            "head": compact(obj[:5]),
            "tail": compact(obj[-5:]),
        }
    return obj


# ---------------------------------------------------------------------------------------------------------
# Snapshot IO and diffing
# ---------------------------------------------------------------------------------------------------------


def _slug(text):
    text = str(text)
    readable = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")[:60] or "x"
    return f"{readable}-{hashlib.sha1(text.encode('utf-8')).hexdigest()[:10]}"


def snapshot_path(suite, case, subject):
    return snapshot_root() / suite / _slug(case) / f"{_slug(subject)}.json"


def _short(v, limit=300):
    s = _json(v)
    return s if len(s) <= limit else s[: limit - 3] + "..."


def diff(expected, actual, path="$", out=None):
    """List of human-readable difference lines between two canonical values."""
    out = [] if out is None else out
    if len(out) >= MAX_DIFF_LINES:
        return out
    if (
        isinstance(expected, dict)
        and isinstance(actual, dict)
        and "buckets" in expected
        and expected.get("bucket_size") == actual.get("bucket_size")
        and len(expected["buckets"]) == len(actual.get("buckets", []))
    ):
        # compacted list of the same length: say which index ranges changed
        size = expected["bucket_size"]
        changed = [i for i, (e, a) in enumerate(zip(expected["buckets"], actual["buckets"])) if e != a]
        ranges = ", ".join(f"[{i * size}:{(i + 1) * size}]" for i in changed[:10])
        out.append(f"{path}: compacted list of {expected.get('len')} items differs in item ranges {ranges}")
        for k in ("head", "tail"):
            if expected.get(k) != actual.get(k):
                diff(expected.get(k), actual.get(k), f"{path}.{k}", out)
        return out
    if isinstance(expected, dict) and isinstance(actual, dict):
        for k in sorted(set(expected) | set(actual)):
            if k not in actual:
                out.append(f"{path}.{k}: missing now (was {_short(expected[k])})")
            elif k not in expected:
                out.append(f"{path}.{k}: new key (now {_short(actual[k])})")
            elif expected[k] != actual[k]:
                diff(expected[k], actual[k], f"{path}.{k}", out)
            if len(out) >= MAX_DIFF_LINES:
                break
        return out
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            out.append(f"{path}: length {len(expected)} -> {len(actual)}")
        for i, (e, a) in enumerate(zip(expected, actual)):
            if e != a:
                diff(e, a, f"{path}[{i}]", out)
            if len(out) >= MAX_DIFF_LINES:
                break
        if len(expected) > len(actual):
            out.append(f"{path}: dropped tail {_short(expected[len(actual) :])}")
        elif len(actual) > len(expected):
            out.append(f"{path}: extra tail {_short(actual[len(expected) :])}")
        return out
    if expected != actual:
        out.append(f"{path}: {_short(expected)} -> {_short(actual)}")
    return out


# The library-wide fingerprints carry their own normal forms (orm_read_parity_library_test.py); recomputing a shard of
# ~400 works under the oracles costs minutes and cannot explain differences that differ per work.
NO_ORACLE_SUITES = ("orm_read_library",)
# ...except these cases of them, single library-wide link aggregates that a recompute explains (links oracle)
ORACLE_CASES_OF_NO_ORACLE_SUITES = (("orm_read_library", "link_aggregates"),)


def _explained_by_oracles(suite, case, subject, expected, compute, counts=None) -> bool:
    """The recompute oracles of sefaria/tests/parity/oracles.py: decided differences proved by recomputing the case
    with MongoDB's behaviour switched back (version tie-break, stored version state, dash-form dibbur hamatchil)."""
    from sefaria.tests.parity.oracles import explain_and_log

    def recompute():
        with read_only():
            return json.loads(_json(compact(capture(compute))))

    def matches(value):
        value, _used = expected_differences.accept(suite, case, subject, backend(), expected, value)
        return value == expected

    return explain_and_log(suite, case, subject, recompute, matches, counts)


def check(suite, case, subject, compute):
    """
    Record or compare one case. ``compute`` returns a canonical value (use canon/capture/probe/multiset).
    """
    configure_backend()
    path = snapshot_path(suite, case, subject)
    current_mode = mode()
    if current_mode == COMPARE and not path.exists():
        pytest.skip(f"no parity snapshot at {path} (record with {MODE_ENV}={RECORD})")

    # Ref instances are cached process-wide and memoize navigation results (_next/_prev), which
    # recalibrate_next_prev_refs() mutates; whether a case sees such a memo depends on earlier cases and LRU
    # eviction. Start every case from an empty Ref cache so results do not depend on test order.
    from sefaria.model.text import Ref

    Ref.clear_cache()
    with read_only():
        actual = compact(capture(compute))
    # round-trip through JSON so recorded and recomputed values have identical types
    actual = json.loads(_json(actual))

    if current_mode == RECORD:
        _ensure_root()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "meta": {
                "suite": suite,
                "case": case,
                "subject": subject,
                "backend": backend(),
                "harness_version": HARNESS_VERSION,
            },
            "result": actual,
        }
        tmp = path.with_suffix(".tmp")
        tmp.write_text(_json(payload), encoding="utf-8")
        tmp.replace(path)
        return actual

    expected = json.loads(path.read_text(encoding="utf-8"))["result"]
    if expected != actual and backend() != "mongo":
        from collections import Counter

        from sefaria.tests.parity.expected_rules import log_rule_use

        counts = Counter()
        actual, _used = expected_differences.accept(suite, case, subject, backend(), expected, actual, counts)
        if expected == actual:
            log_rule_use(suite, case, subject, counts)
        elif (
            suite not in NO_ORACLE_SUITES or (suite, case) in ORACLE_CASES_OF_NO_ORACLE_SUITES
        ) and _explained_by_oracles(suite, case, subject, expected, compute, counts):
            actual = expected
    if expected != actual:
        # keep the value for offline analysis (next to the snapshot, git-ignored with it)
        path.with_suffix(".actual.json").write_text(_json(actual), encoding="utf-8")
        lines = diff(expected, actual)
        pytest.fail(
            f"parity mismatch for {suite}/{case}[{subject!r}] (snapshot {path}, backend {backend()}):\n  "
            + "\n  ".join(lines or ["<values differ but no structural diff found>"]),
            pytrace=False,
        )
    return actual
