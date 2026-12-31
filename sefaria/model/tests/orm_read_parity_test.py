"""
ORM read-path parity (golden-master) tests for the text storage layer: Index, schema nodes, Version, version
state, Ref, TextChunk / legacy text, links, TextRequestAdapter and library lookups.

Read-only. Marked ``parity`` and ``deep`` so the default CI selection (``-m "not deep and not failing"``)
skips them; without recorded snapshots every case SKIPS anyway.

    # record snapshots from the current (Mongo) implementation
    SEFARIA_PARITY_MODE=record venv/bin/pytest sefaria/model/tests/orm_read_parity_test.py -m parity -p no:randomly
    # compare (default mode)
    venv/bin/pytest sefaria/model/tests/orm_read_parity_test.py -m parity

Subjects and callables live in orm_read_parity_cases.py; snapshot / mode / backend machinery in
parity_harness.py. The whole-library pass is in orm_read_parity_library_test.py.
"""

import pytest

from sefaria.model.tests import orm_read_parity_cases as cases
from sefaria.model.tests.parity_harness import check

pytestmark = [pytest.mark.parity, pytest.mark.deep]

SUITE = "orm_read"
ALL_CASES = cases.all_cases()


@pytest.mark.parametrize(("case", "subject"), ALL_CASES, ids=[f"{c}:{s}" for c, s in ALL_CASES])
def test_orm_read_parity(case, subject):
    fn, _ = cases.CASES[case]
    check(SUITE, case, subject, lambda: fn(subject))
