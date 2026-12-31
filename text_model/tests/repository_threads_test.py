"""The Postgres face's connection under threads (a threaded server): every thread reads on its own connection, so
concurrent reads neither serialise nor share cursor or error state. Reads the local text model database (skipped
when it is not reachable)."""

import threading
import time

import psycopg2
import pytest

from text_model.repository import library_docs


@pytest.fixture
def reader_or_skip():
    try:
        return library_docs.Reader()
    except psycopg2.OperationalError as error:
        pytest.skip(f"text_model database not reachable: {error}")


def test_each_thread_reads_on_its_own_connection(reader_or_skip):
    results, errors = {}, []
    start = threading.Barrier(8)

    def read(i):
        try:
            start.wait()
            reader = library_docs.Reader()
            again = library_docs.Reader()
            pid, _ = reader.fetch("SELECT pg_backend_pid(), pg_sleep(0.3)")[0]
            (n,) = again.fetch("SELECT count(*) FROM work WHERE work_id %% 8 = %s", (i,))[0]
            if i == 3:  # an error on one thread must not affect the others
                try:
                    reader.fetch("SELECT 1 / 0")
                except psycopg2.DataError:
                    pass
            (one,) = reader.fetch("SELECT 1")[0]
            results[i] = (pid, reader.connection is again.connection, n, one)
        except Exception as e:  # noqa: BLE001 -- collected and asserted below
            errors.append(e)

    threads = [threading.Thread(target=read, args=(i,)) for i in range(8)]
    started = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.monotonic() - started

    assert errors == []
    assert len({pid for pid, *_ in results.values()}) == 8  # 8 threads, 8 backends
    assert all(same for _, same, _, _ in results.values())  # one connection per thread, reused within it
    assert all(one == 1 for *_, one in results.values())
    (total,) = reader_or_skip.fetch("SELECT count(*) FROM work")[0]
    assert sum(n for _, _, n, _ in results.values()) == total
    assert elapsed < 8 * 0.3  # the sleeps ran in parallel, not one after another on a shared connection
