"""
sefaria/system/varnish/wrapper.py invalidate_ref: the new reader's /api/related purge and ban must never stop the existing
purges and bans. Ref and the Varnish calls are stubbed, so no library data or Varnish is needed.
"""

import json
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from sefaria.model import Ref
from sefaria.system.varnish import wrapper

LEGACY_BANS = [
    "/api/texts/RE",
    "/api/v3/texts/RE",
    "/api/links/RE",
    "/api/related/RE",
]


def _ref():
    oref = MagicMock(spec=Ref)
    oref.index_node.depth = 0  # already a section ref: no section_ref() call
    oref.url.return_value = "Genesis.1"
    oref.normal.return_value = "Genesis 1"
    oref.is_range.return_value = False
    oref.all_context_refs.return_value = [MagicMock(**{"normal.return_value": "Genesis"})]
    return oref


@pytest.fixture
def varnish():
    with (
        patch.object(wrapper, "ban_url") as ban,
        patch.object(wrapper, "purge_url") as purge,
        patch.object(wrapper, "url_regex", return_value="RE"),
    ):
        yield ban, purge


def test_new_reader_urls_are_purged_and_banned_after_the_legacy_ones(varnish):
    ban, purge = varnish
    wrapper.invalidate_ref(_ref(), purge=True)
    banned = [c.args[0] for c in ban.call_args_list]
    assert banned[:4] == LEGACY_BANS
    assert len(banned) == 6 and banned[4].startswith("/api/related/(Genesis%201")
    assert banned[5].startswith("/api/tm/(passage|links|related)/(")
    purged = [c.args[0] for c in purge.call_args_list]
    assert purged[-1].endswith("/api/related/Genesis%201?with_links=0&sheets=count")


@pytest.mark.parametrize(
    "failing", ["related_client_sections", "client_url_regex", "encode_uri_component", "tm_url_regex"]
)
def test_a_failure_in_the_new_reader_part_still_runs_every_legacy_purge_and_ban(varnish, failing):
    ban, purge = varnish
    with patch.object(wrapper, failing, side_effect=RuntimeError("odd ref")):
        wrapper.invalidate_ref(_ref(), purge=True)
    assert [c.args[0] for c in ban.call_args_list][:4] == LEGACY_BANS
    purged = [c.args[0] for c in purge.call_args_list]
    assert any(u.endswith("/api/related/Genesis.1?with_sheet_links=0") for u in purged)
    assert any(u.endswith("/api/links/Genesis.1?with_text=1") for u in purged)


# ---- the text model's reads, /api/tm/ -------------------------------------------------------------------------------

REPO = Path(__file__).resolve().parents[3]


def _as_varnish_reads(ban):
    """The patterns banned, with the hyper-slashing undone."""
    return [re.compile(c.args[0].replace("\\\\", "\\")) for c in ban.call_args_list if "/api/tm/" in c.args[0]]


def test_an_edit_of_a_section_bans_its_text_model_urls(varnish):
    ban, _ = varnish
    wrapper.invalidate_ref(_ref())
    (pattern,) = _as_varnish_reads(ban)
    for url in (
        "/api/tm/passage/Genesis_1",
        "/api/tm/passage/Genesis_1?translation=english%7CThe+Koren+Jerusalem+Bible",
        "/api/tm/passage/Genesis",  # its first section
        "/api/tm/links/Genesis_1/summary",
        "/api/tm/links/Genesis_1%3A3?name=Rashi&category=Commentary&offset=20&limit=20&text=1",
        "/api/tm/links/Genesis_1%3A3-5/summary",
        "/api/tm/related/Genesis_1%3A3/websites?limit=1000",
        "/api/tm/related/Genesis.1.3",
        "/api/tm/related/Genesis%201:3",
        "/api/tm/passage/Genesis_1-2",
    ):
        assert pattern.search(url), url
    for url in (
        "/api/tm/passage/Genesis_10",
        "/api/tm/passage/Genesis_2",
        "/api/tm/links/Rashi_on_Genesis_1%3A3",
        "/api/tm/links/Genesis_Rabbah_1",
        "/api/tm/book/Genesis",
        "/api/related/Genesis_1",
    ):
        assert not pattern.search(url), url


@pytest.mark.parametrize("title", ["Genesis", "Mishneh Torah, Foundations of the Torah"])
def test_a_change_of_a_book_bans_its_text_model_urls(varnish, title):
    ban, _ = varnish
    wrapper.invalidate_title(title)
    patterns = _as_varnish_reads(ban)
    path = title.replace(" ", "_").replace(",", "%2C")
    for url in (f"book/{path}", f"book/{path}?topics=0", f"book-meta/{path}", f"passage/{path}_2%3A1", f"links/{path}"):
        assert any(p.search(f"/api/tm/{url}") for p in patterns), url
    for url in ("book/Rashi_on_Genesis", "book/Genesis_Rabbah", "passage/Genesis_Rabbah_1", "book/Exodus"):
        assert not any(p.search(f"/api/tm/{url}") for p in patterns), url


def test_varnish_keeps_only_the_text_model_reads_that_edits_invalidate():
    """The condition of varnish-config.yaml against the URLs the reader sends (the recorded fixtures)."""
    config = (REPO / "helm-chart/sefaria/templates/configmap/varnish-config.yaml").read_text(encoding="utf-8")
    (kept,) = re.findall(r'req\.url ~"(\^/api/tm/[^"]*)"', config)
    urls = {
        url
        for requests in (REPO / "reader-next/fixtures/api-tm").glob("*/requests*.json")
        for url in json.loads(requests.read_text(encoding="utf-8"))
    }
    names = {"passage", "links", "related", "book", "book-meta"}
    assert {url.split("/")[3].split("?")[0] for url in urls} > names
    for url in urls | {"/api/tm/random", "/api/tm/topics/pool/library?n=10", "/api/tm/topics", "/api/tm/terms"}:
        assert bool(re.match(kept, url)) == (url.split("/")[3].split("?")[0] in names), url
