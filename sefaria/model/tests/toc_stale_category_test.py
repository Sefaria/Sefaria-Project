"""
An index saved into a category that this process's TOC tree doesn't have (a stale tree) must not
crash the save: the index is already in Mongo by the time the TOC is updated.
"""

from types import SimpleNamespace

import sefaria.model.category as category
from sefaria.model import library


def test_update_title_reports_a_missing_category_instead_of_crashing():
    tree = category.TocTree.__new__(category.TocTree)
    tree._path_hash = {}
    index = SimpleNamespace(categories=["Mishnah", "Not In This Tree"], title="Some New Book")

    assert tree.update_title(index, recount=False) is False


def test_update_index_in_toc_rebuilds_the_tree_when_its_category_is_missing(monkeypatch):
    calls = []
    stale_tree = SimpleNamespace(update_title=lambda *a, **k: False)
    monkeypatch.setattr(library, "get_toc_tree", lambda *a, **k: stale_tree)
    monkeypatch.setattr(library, "rebuild_toc", lambda **kwargs: calls.append(kwargs))

    library.update_index_in_toc(SimpleNamespace(categories=["Mishnah"], title="Some New Book"))

    assert calls == [{}]  # a full rebuild, tree included


def test_update_index_in_toc_only_refreshes_derived_tocs_when_the_tree_was_updated(monkeypatch):
    calls = []
    fresh_tree = SimpleNamespace(update_title=lambda *a, **k: None)
    monkeypatch.setattr(library, "get_toc_tree", lambda *a, **k: fresh_tree)
    monkeypatch.setattr(library, "rebuild_toc", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr("sefaria.model.text.gen_cache.mark_fresh", lambda key: None)

    library.update_index_in_toc(SimpleNamespace(categories=["Mishnah"], title="Some New Book"))

    assert calls == [{"skip_toc_tree": True}]
