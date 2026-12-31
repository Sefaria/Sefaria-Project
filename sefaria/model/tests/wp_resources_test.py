"""
Write-path characterization: external resources -- WebSite, WebPage (and the linker's
``add_or_update_from_linker`` / ``/api/linker-track``), Manuscript, ManuscriptPage, Media, Guide and
Passage: create / update / delete, the validation and normalisation each class does, what a ref
of a resource makes findable (``expandedRefs``, ``expanded_refs``, ``ref_list``), and what an
index rename or delete does to them.

Observed through the model classes and their sets only. Records are synthetic: websites named
``WPChar ...`` with hosts ``wpchar-....test``, manuscripts with ``wpchar-`` slugs, and refs into
``WPChar`` works (see write_path_support); they are removed by key at teardown.
"""

import datetime
import json

import pytest
from django.test import Client

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.model.guide import Guide, GuideSet
from sefaria.model.manuscript import Manuscript, ManuscriptPage, ManuscriptPageSet
from sefaria.model.media import Media, get_media_for_ref
from sefaria.model.passage import Passage, PassageSet
from sefaria.model.tests.write_path_support import (
    BACKEND,
    TEST_UID,
    TitleRegistry,
    make_simple_index,
    purge_resources,
    unique_host,
    unique_name,
    vtitle,
)
from sefaria.model.webpage import WebPage, WebSite, get_webpages_for_ref
from sefaria.system.cache import gen_cache
from sefaria.system.database import db
from sefaria.system.exceptions import DuplicateRecordError, InputError, ManuscriptError


def _make_book(reg, kind="Res"):
    """A depth-2 book with en text in chapters 1-2 (three segments each)."""
    title, he = reg.new(kind)
    make_simple_index(title, he)
    for ch in (1, 2):
        tracker.modify_text(
            TEST_UID, model.Ref(f"{title} {ch}"), vtitle("Res En"), "en", ["a", "b", "c"], direction="ltr"
        )
    return title


@pytest.fixture(scope="module")
def book():
    """One book for the tests that only point at it."""
    reg = TitleRegistry()
    title = _make_book(reg)
    yield title
    purge_resources()
    reg.purge()


@pytest.fixture
def titles():
    reg = TitleRegistry()
    yield reg
    purge_resources()
    reg.purge()


@pytest.fixture
def own_book(titles):
    """A book of the test's own (renamed or deleted by it)."""
    return _make_book(titles, "ResOwn")


@pytest.fixture
def cleanup(book):
    yield
    purge_resources()


def _site(host, **attrs):
    d = {"name": f"WPChar Site {host}", "domains": [host], "is_whitelisted": True}
    d.update(attrs)
    site = WebSite(d).save()
    gen_cache.invalidate_local("websites_data")
    return site


def _segs(book, chapter, n=3):
    return [f"{book} {chapter}:{i}" for i in range(1, n + 1)]


# ---------------------------------------------------------------------------------------------
# websites
# ---------------------------------------------------------------------------------------------


class TestWebSite:
    def test_create_load_update_delete(self, cleanup):
        host = unique_host()
        site = _site(
            host,
            bad_urls=[rf"{host}/tag/.+"],
            normalization_rules=["remove url params"],
            title_branding=["WPChar Brand"],
            initial_title_branding=False,
            linker_installed=True,
            exclude_from_tracking="#comments",
            whitelist_selectors=[".post"],
        )
        loaded = WebSite().load({"domains": host})
        assert loaded.name == f"WPChar Site {host}"
        assert (loaded.domains, loaded.is_whitelisted, loaded.linker_installed) == ([host], True, True)
        assert loaded.bad_urls == [rf"{host}/tag/.+"]
        assert loaded.normalization_rules == ["remove url params"]
        assert (loaded.title_branding, loaded.initial_title_branding) == (["WPChar Brand"], False)
        assert (loaded.exclude_from_tracking, loaded.whitelist_selectors) == ("#comments", [".post"])
        assert loaded._id == site._id

        other = unique_host("alias")
        loaded.domains = [host, other]
        loaded.is_whitelisted = False
        loaded.save()
        again = WebSite().load({"domains": other})
        assert again._id == site._id
        assert (again.domains, again.is_whitelisted) == ([host, other], False)

        again.delete()
        assert WebSite().load({"domains": host}) is None

    def test_required_attributes(self, cleanup):
        with pytest.raises(InputError):
            WebSite({"name": "WPChar Site without domains", "is_whitelisted": True}).save()

    def test_num_webpages(self, cleanup, book):
        host = unique_host()
        _site(host)
        for name in ("a", "b"):
            WebPage({"url": f"https://{host}/{name}", "title": "WPChar T", "refs": [f"{book} 1:1"]}).save()
        assert WebSite().load({"domains": host}).get_num_webpages() == 2
        WebPage({"url": f"https://{host}/c", "title": "WPChar T", "refs": [f"{book} 1:1"]}).save()
        loaded = WebSite().load({"domains": host})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: `num_webpages` is a count of the site's pages; it is not stored (complete-model.md
            # 6.1), so it is counted whenever it is asked for and cannot go stale
            assert not hasattr(loaded, "num_webpages")
            assert loaded.get_num_webpages() == 3
        else:
            assert loaded.num_webpages == 2
            assert loaded.get_num_webpages() == 2  # the stored count, until something clears it

    def test_site_decides_what_a_page_shows(self, cleanup, book):
        """A page's site name, favicon and `whitelisted` come from the website of its host, also for a site saved
        after the page."""
        host = unique_host()
        url = f"https://blog.{host}/post"
        WebPage({"url": url, "title": "WPChar page", "refs": [f"{book} 1:1"]}).save()
        page = WebPage().load(url)
        assert (page.site_name, page.whitelisted, page.favicon) == (f"blog.{host}", False, None)
        _site(host)
        page = WebPage().load(url)
        assert (page.site_name, page.whitelisted) == (f"WPChar Site {host}", True)
        assert page.favicon == f"https://www.google.com/s2/favicons?domain={host}"
        assert page.get_website() is None  # (the record of a host is found by the exact domain only)
        assert page.get_website(dict_only=True) == {}
        if BACKEND == "postgres":
            # the stored website of each page agrees with its derivation (the websites' domains)
            from text_model.repository.write_resources import webpage_website_differences
            from text_model.repository.write_unit import write_unit

            with write_unit("test-check") as unit:
                assert webpage_website_differences(unit.execute, f"%{host}%") == []
                stored = unit.execute("SELECT website_id FROM webpage WHERE url = %s", (url,))
            assert stored == [(WebSite().load({"domains": host})._id,)]


# ---------------------------------------------------------------------------------------------
# webpages
# ---------------------------------------------------------------------------------------------


class TestWebPageFromLinker:
    def test_new_page_is_normalized_and_saved(self, cleanup, book):
        host = unique_host()
        _site(host, title_branding=["WPChar Brand"])
        status, page = WebPage.add_or_update_from_linker(
            {
                "url": f"http://www.{host}/dvar?utm_source=x#top",
                "title": "A Dvar Torah | WPChar Brand",
                "description": "About &amp; around",
                "refs": [f"{book} 1.1", f"{book} 2", "Not A Ref 4:5"],
            }
        )
        assert status == "saved"
        loaded = WebPage().load(f"https://{host}/dvar")
        assert loaded is not None and loaded._id == page._id
        assert loaded.url == f"https://{host}/dvar"
        assert loaded.title == "A Dvar Torah"
        # CHARACTERIZATION: the linker's clean-up turns `&amp;` into `&`, and the save's sanitizer escapes it again
        assert loaded.description == "About &amp; around"
        assert sorted(loaded.refs) == [f"{book} 1:1", f"{book} 2"]
        assert sorted(loaded.expandedRefs) == [f"{book} 1:1", *_segs(book, 2)]
        assert loaded.linkerHits == 1
        assert isinstance(loaded.lastUpdated, datetime.datetime)
        assert abs((datetime.datetime.now() - loaded.lastUpdated).total_seconds()) < 600
        assert (loaded.domain, loaded.site_name, loaded.whitelisted) == (host, f"WPChar Site {host}", True)

    def test_same_data_again_is_not_saved(self, cleanup, book):
        data = {"url": f"https://{unique_host()}/a", "title": "WPChar T", "description": "d", "refs": [f"{book} 1:1"]}
        assert WebPage.add_or_update_from_linker(dict(data))[0] == "saved"
        status, page = WebPage.add_or_update_from_linker(dict(data))
        assert status == "excluded"
        assert page.linkerHits == 1
        assert WebPage().load(data["url"]).linkerHits == 1

    def test_changed_data_updates_the_page(self, cleanup, book):
        data = {"url": f"https://{unique_host()}/a", "title": "WPChar T", "description": "d", "refs": [f"{book} 1:1"]}
        first = WebPage.add_or_update_from_linker(dict(data))[1]
        data["refs"] = [f"{book} 1:2-3"]
        data["title"] = ""
        status, second = WebPage.add_or_update_from_linker(dict(data))
        assert status == "saved"
        loaded = WebPage().load(data["url"])
        assert loaded._id == first._id == second._id
        assert loaded.title == "WPChar T"  # an empty title does not replace the stored one
        assert loaded.refs == [f"{book} 1:2-3"]
        assert sorted(loaded.expandedRefs) == [f"{book} 1:2", f"{book} 1:3"]
        assert loaded.linkerHits == 2

    def test_without_valid_refs_is_excluded(self, cleanup, book):
        url = f"https://{unique_host()}/none"
        assert WebPage.add_or_update_from_linker({"url": url, "title": "WPChar T", "refs": ["Not A Ref 4:5"]}) == (
            "excluded",
            None,
        )
        assert WebPage().load(url) is None

    def test_excluded_title_and_bad_url(self, cleanup, book):
        host = unique_host()
        _site(host, bad_urls=[rf"{host}/tag/.+"])
        refs = [f"{book} 1:1"]
        for url, title in (
            (f"https://{host}/archive", "Archive Page 2 of 31"),
            (f"https://{host}/tag/parasha", "WPChar tagged"),
            (f"https://{host}/search?q=x", "WPChar search"),
        ):
            assert WebPage.add_or_update_from_linker({"url": url, "title": title, "refs": refs})[0] == "excluded"
            assert WebPage().load(url) is None

    def test_page_that_becomes_excluded_is_deleted(self, cleanup, book):
        url = f"https://{unique_host()}/gone"
        WebPage.add_or_update_from_linker({"url": url, "title": "WPChar T", "refs": [f"{book} 1:1"]})
        assert WebPage().load(url) is not None
        assert WebPage.add_or_update_from_linker({"url": url, "title": "Page Not Found", "refs": [f"{book} 1:1"]}) == (
            "excluded",
            None,
        )
        assert WebPage().load(url) is None

    def test_invalid_url_is_excluded(self, cleanup, book):
        assert WebPage.add_or_update_from_linker(
            {"url": "wpchar-not-a-url", "title": "WPChar T", "refs": [f"{book} 1:1"]}
        ) == ("excluded", None)

    def test_long_url(self, cleanup, book):
        url = f"https://{unique_host()}/" + "x" * 1100
        status, page = WebPage.add_or_update_from_linker({"url": url, "title": "WPChar T", "refs": [f"{book} 1:1"]})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: no index key limit on Postgres; a long URL is a webpage like any other (the loader
            # merges `webpages_long_urls` into WEBPAGE, complete-model.md 6.1)
            assert status == "saved"
            assert WebPage().load(url).refs == [f"{book} 1:1"]
        else:
            assert (status, page) == ("excluded", None)
            assert WebPage().load(url) is None
            assert db.webpages_long_urls.count_documents({"url": url}) == 1

    @pytest.mark.django_db
    def test_linker_tracking_api(self, cleanup, book):
        url = f"https://{unique_host()}/api"
        data = {"url": url, "title": "WPChar API", "description": "d", "refs": [f"{book} 1:3"]}
        client = Client()
        r = client.post("/api/linker-track", {"json": json.dumps(data)})
        assert (r.status_code, json.loads(r.content)) == (200, {"status": "saved"})
        assert WebPage().load(url).refs == [f"{book} 1:3"]
        r = client.post("/api/linker-track", {"json": json.dumps(data)})
        assert json.loads(r.content) == {"status": "excluded"}
        assert json.loads(client.get("/api/linker-track").content) == {"error": "Method not implemented."}
        assert json.loads(client.post("/api/linker-track", {}).content) == {
            "error": "Missing 'json' parameter in post data."
        }


class TestWebPageModel:
    def test_save_update_delete(self, cleanup, book):
        url = f"https://{unique_host()}/direct"
        page = WebPage(
            {
                "url": url,
                "title": "WPChar <b>bold</b> <script>x</script>",
                "refs": [f"{book} 1:1"],
                "authors": ["A. Writer"],
                "type": "article",
                "articleSource": {"title": "WPChar Journal", "related_parts": "12"},
            }
        ).save()
        loaded = WebPage().load(url)
        assert loaded.title == "WPChar <b>bold</b> &lt;script&gt;x&lt;/script&gt;"
        assert (loaded.authors, loaded.type) == (["A. Writer"], "article")
        assert loaded.articleSource == {"title": "WPChar Journal", "related_parts": "12"}
        assert loaded.linkerHits == 0
        assert loaded.description == ""

        loaded.refs = [f"{book} 2:1", f"{book} 1"]
        loaded.save()
        again = WebPage().load({"url": url})
        assert again._id == page._id
        assert sorted(again.refs) == [f"{book} 1", f"{book} 2:1"]
        assert sorted(again.expandedRefs) == [*_segs(book, 1), f"{book} 2:1"]

        again.delete()
        assert WebPage().load(url) is None

    def test_validation(self, cleanup, book):
        base = {"title": "WPChar T", "refs": [f"{book} 1:1"]}
        with pytest.raises(AssertionError):
            WebPage({**base, "url": f"https://{unique_host()}/t", "type": "blog"}).save()
        with pytest.raises(AssertionError):
            WebPage({**base, "url": f"https://{unique_host()}/s", "articleSource": {"title": "x"}}).save()
        with pytest.raises(AssertionError):
            WebPage(
                {**base, "url": f"https://{unique_host()}/k", "type": "article", "articleSource": {"name": "x"}}
            ).save()
        from django.core.exceptions import ValidationError

        with pytest.raises(ValidationError):
            WebPage({**base, "url": "wpchar-not-a-url"}).save()

    def test_second_page_of_a_url(self, cleanup, book):
        url = f"https://{unique_host()}/twice"
        WebPage({"url": url, "title": "WPChar one", "refs": [f"{book} 1:1"]}).save()
        second = WebPage({"url": url, "title": "WPChar two", "refs": [f"{book} 1:2"]})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: a URL is the key of a webpage (unique, complete-model.md 6.1); MongoDB stores a
            # second document with the same URL (what `dedupe_identical_urls` later merges)
            with pytest.raises(DuplicateRecordError):
                second.save()
            assert WebPage().load(url).title == "WPChar one"
        else:
            second.save()
            assert model.WebPageSet({"url": url}).count() == 2

    def test_refs_without_text(self, cleanup, book):
        """A segment and a section the book has no text for: both are kept as refs of the page."""
        url = f"https://{unique_host()}/empty"
        WebPage({"url": url, "title": "WPChar T", "refs": [f"{book} 5:1", f"{book} 7"]}).save()
        loaded = WebPage().load(url)
        assert sorted(loaded.refs) == [f"{book} 5:1", f"{book} 7"]
        assert loaded.expandedRefs == [f"{book} 5:1"]

    def test_found_by_ref(self, cleanup, book):
        host, other = unique_host(), unique_host("plain")
        _site(host)
        WebPage.add_or_update_from_linker(
            {
                "url": f"https://{host}/a",
                "title": "WPChar A",
                "description": "d",
                "refs": [f"{book} 1", f"{book} 2:1-2"],
            }
        )
        WebPage.add_or_update_from_linker({"url": f"https://{other}/b", "title": "WPChar B", "refs": [f"{book} 1:2"]})
        found = get_webpages_for_ref(f"{book} 1:2")
        assert [(p["url"], p["anchorRef"], p["anchorRefExpanded"]) for p in found] == [
            (f"https://{host}/a", f"{book} 1", [f"{book} 1:2"])
        ]  # the page of the site that is not whitelisted is not shown
        assert found[0]["siteName"] == f"WPChar Site {host}"
        assert found[0]["title"] == "WPChar A"
        assert [p["anchorRef"] for p in get_webpages_for_ref(f"{book} 2:2")] == [f"{book} 2:1-2"]
        assert get_webpages_for_ref(f"{book} 2:3") == []
        with pytest.raises(InputError):
            get_webpages_for_ref(f"{book} 1")

    def test_index_rename(self, titles, own_book):
        url = f"https://{unique_host()}/rename"
        WebPage({"url": url, "title": "WPChar T", "refs": [f"{own_book} 1:1", f"{own_book} 2"]}).save()
        new_title = titles.add(own_book + " Renamed")
        idx = model.library.get_index(own_book)
        idx.set_title(new_title)
        idx.save()
        loaded = WebPage().load(url)
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: a page's refs point at chunks and anchors, so they follow the work (Decided 58);
            # MongoDB has no cascade into webpages and keeps the old title in `refs`
            assert sorted(loaded.refs) == [f"{new_title} 1:1", f"{new_title} 2"]
            assert sorted(loaded.expandedRefs) == [f"{new_title} 1:1", *_segs(new_title, 2)]
        else:
            assert sorted(loaded.refs) == [f"{own_book} 1:1", f"{own_book} 2"]

    def test_index_delete_keeps_the_page(self, titles, own_book):
        url = f"https://{unique_host()}/deleted"
        WebPage({"url": url, "title": "WPChar T", "refs": [f"{own_book} 1:1", f"{own_book} 2"]}).save()
        model.library.get_index(own_book).delete()
        loaded = WebPage().load(url)
        # no cascade deletes a webpage: it keeps its refs as they were written
        assert sorted(loaded.refs) == [f"{own_book} 1:1", f"{own_book} 2"]
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: the segment list is computed, and a ref of a work that is gone expands to nothing;
            # MongoDB keeps the stale stored list
            assert loaded.expandedRefs == []
        else:
            assert sorted(loaded.expandedRefs) == [f"{own_book} 1:1", *_segs(own_book, 2)]


# ---------------------------------------------------------------------------------------------
# manuscripts
# ---------------------------------------------------------------------------------------------


def _manuscript(**attrs):
    title, _he = unique_name("Manuscript")
    d = {
        "title": title,
        "he_title": "כתב יד בדיקה",
        "source": "WPChar library",
        "description": "a fixture manuscript",
        "he_description": "כתב יד",
    }
    d.update(attrs)
    return Manuscript().load_from_dict(d).save()


def _page(slug, page_id, refs=(), expand=True):
    page = ManuscriptPage().load_from_dict(
        {
            "manuscript_slug": slug,
            "page_id": page_id,
            "image_url": f"https://wpchar-img.test/{page_id}.jpg",
            "thumbnail_url": f"https://wpchar-img.test/{page_id}.thumb.jpg",
            "contained_refs": list(refs),
        }
    )
    if expand:
        page.set_expanded_refs()
    return page


class TestManuscript:
    def test_create_load_update_delete(self, cleanup):
        m = _manuscript(license="CC0")
        assert m.slug == m.title.lower().replace(" ", "-")
        assert m.slug.startswith("wpchar-manuscript-")
        loaded = Manuscript().load({"slug": m.slug})
        assert (loaded.title, loaded.he_title, loaded.source) == (m.title, "כתב יד בדיקה", "WPChar library")
        assert (loaded.description, loaded.he_description, loaded.license) == ("a fixture manuscript", "כתב יד", "CC0")
        loaded.description = "changed"
        loaded.save()
        again = Manuscript().load({"slug": m.slug})
        assert (again._id, again.description) == (m._id, "changed")
        again.delete()
        assert Manuscript().load({"slug": m.slug}) is None

    def test_duplicate_title_rejected(self, cleanup):
        m = _manuscript()
        with pytest.raises(DuplicateRecordError) as e:
            _manuscript(title=m.title)
        assert str(e.value) == f"Record with the title {m.title} already exists"

    def test_title_is_required(self, cleanup):
        with pytest.raises(InputError):
            Manuscript().load_from_dict({"he_title": "x", "source": "x", "description": "x"}).save()


class TestManuscriptPage:
    def test_create_and_find_by_ref(self, cleanup, book):
        m = _manuscript()
        page = _page(m.slug, "1r", [f"{book} 1", f"{book} 2:1-2"]).save()
        loaded = ManuscriptPage().load({"manuscript_slug": m.slug, "page_id": "1r"})
        assert loaded._id == page._id
        assert loaded.contained_refs == [f"{book} 1", f"{book} 2:1-2"]
        assert sorted(loaded.expanded_refs) == [*_segs(book, 1), f"{book} 2:1", f"{book} 2:2"]
        assert loaded.image_url == "https://wpchar-img.test/1r.jpg"
        assert loaded.get_manuscript().slug == m.slug

        assert [p.page_id for p in ManuscriptPageSet.load_by_ref(model.Ref(f"{book} 2:2"))] == ["1r"]
        assert ManuscriptPageSet.load_by_ref(model.Ref(f"{book} 2:3")).count() == 0
        for_client = ManuscriptPageSet.load_set_for_client(f"{book} 1:2")
        assert len(for_client) == 1
        assert (for_client[0]["anchorRef"], for_client[0]["anchorRefExpanded"]) == (f"{book} 1", [f"{book} 1:2"])
        assert for_client[0]["manuscript"]["slug"] == m.slug
        assert "contained_refs" not in for_client[0]

    def test_expanded_refs_follow_the_contained_refs(self, cleanup, book):
        """A page saved without `set_expanded_refs()`."""
        m = _manuscript()
        _page(m.slug, "2v", [f"{book} 1"], expand=False).save()
        loaded = ManuscriptPage().load({"manuscript_slug": m.slug, "page_id": "2v"})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: `expanded_refs` is computed from the contained refs on read, never stored, so it
            # cannot be out of step with them; MongoDB stores what the caller set (here nothing)
            assert sorted(loaded.expanded_refs) == _segs(book, 1)
            assert ManuscriptPageSet.load_by_ref(model.Ref(f"{book} 1:1")).count() == 1
        else:
            assert loaded.expanded_refs == []
            assert ManuscriptPageSet.load_by_ref(model.Ref(f"{book} 1:1")).count() == 0

    def test_validation(self, cleanup, book):
        m = _manuscript()
        with pytest.raises(ManuscriptError) as e:
            _page("wpchar-no-such-manuscript", "1r", [f"{book} 1"]).save()
        assert str(e.value) == "Manuscript missing in database"
        with pytest.raises(ManuscriptError):
            _page(m.slug, "1r", ["Not A Ref 4"], expand=False).save()
        with pytest.raises(ManuscriptError) as e:
            _page(m.slug, "1r", [f"{book} 1", f"{book} 1:2"]).save()
        assert "Overlap between contained refs" in str(e.value)
        with pytest.raises(InputError):  # `page_id` is required
            ManuscriptPage().load_from_dict({"manuscript_slug": m.slug, "image_url": "x", "thumbnail_url": "y"}).save()
        assert ManuscriptPageSet({"manuscript_slug": m.slug}).count() == 0

    def test_duplicate_page_rejected(self, cleanup, book):
        m = _manuscript()
        _page(m.slug, "1r", [f"{book} 1"]).save()
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: the class's own duplicate check never matches (it queries a field the documents
            # do not have), so MongoDB's unique index answers with pymongo's DuplicateKeyError; on Postgres the
            # unique key of the table is reported as the DuplicateRecordError the class means to raise
            expected = DuplicateRecordError
        else:
            from pymongo.errors import DuplicateKeyError

            expected = DuplicateKeyError
        with pytest.raises(expected):
            _page(m.slug, "1r", [f"{book} 2"]).save()
        assert ManuscriptPageSet({"manuscript_slug": m.slug}).count() == 1

    def test_add_and_remove_ref(self, cleanup, book):
        m = _manuscript()
        _page(m.slug, "1r", [f"{book} 1"]).save()
        page = ManuscriptPage().load({"manuscript_slug": m.slug, "page_id": "1r"})
        with pytest.raises(ManuscriptError):
            page.add_ref(f"{book} 1:3")
        page.add_ref(f"{book} 2:1")
        page.save()
        page = ManuscriptPage().load({"manuscript_slug": m.slug, "page_id": "1r"})
        assert page.contained_refs == [f"{book} 1", f"{book} 2:1"]
        assert sorted(page.expanded_refs) == [*_segs(book, 1), f"{book} 2:1"]
        page.remove_ref(f"{book} 1")
        page.save()
        page = ManuscriptPage().load({"manuscript_slug": m.slug, "page_id": "1r"})
        assert (page.contained_refs, page.expanded_refs) == ([f"{book} 2:1"], [f"{book} 2:1"])
        with pytest.raises(ValueError):
            page.remove_ref(f"{book} 1")
        page.delete()
        assert ManuscriptPage().load({"manuscript_slug": m.slug, "page_id": "1r"}) is None

    def test_manuscript_title_change_moves_its_pages(self, cleanup, book):
        m = _manuscript()
        old_slug = m.slug
        _page(old_slug, "1r", [f"{book} 1"]).save()
        _page(old_slug, "1v", [f"{book} 2"]).save()
        m = Manuscript().load({"slug": old_slug})
        m.title = m.title + " Second"
        m.save()
        assert m.slug == old_slug + "-second"
        assert Manuscript().load({"slug": old_slug}) is None
        assert ManuscriptPageSet({"manuscript_slug": old_slug}).count() == 0
        assert sorted(p.page_id for p in ManuscriptPageSet({"manuscript_slug": m.slug})) == ["1r", "1v"]
        assert ManuscriptPageSet.load_set_for_client(f"{book} 2:1")[0]["manuscript"]["slug"] == m.slug

    def test_manuscript_delete_deletes_its_pages(self, cleanup, book):
        m = _manuscript()
        _page(m.slug, "1r", [f"{book} 1"]).save()
        _page(m.slug, "1v", [f"{book} 2"]).save()
        Manuscript().load({"slug": m.slug}).delete()
        assert Manuscript().load({"slug": m.slug}) is None
        assert ManuscriptPageSet({"manuscript_slug": m.slug}).count() == 0
        assert ManuscriptPageSet.load_by_ref(model.Ref(f"{book} 1:1")).count() == 0

    def test_index_rename_follows(self, titles, own_book):
        m = _manuscript()
        _page(m.slug, "1r", [f"{own_book} 1"]).save()
        new_title = titles.add(own_book + " Renamed")
        idx = model.library.get_index(own_book)
        idx.set_title(new_title)
        idx.save()
        page = ManuscriptPage().load({"manuscript_slug": m.slug, "page_id": "1r"})
        assert page.contained_refs == [f"{new_title} 1"]
        assert sorted(page.expanded_refs) == _segs(new_title, 1)
        assert ManuscriptPageSet.load_by_ref(model.Ref(f"{new_title} 1:3")).count() == 1


# ---------------------------------------------------------------------------------------------
# media
# ---------------------------------------------------------------------------------------------


def _media_doc(url, refs):
    return {
        "media_url": url,
        "source": "WPChar Readings",
        "source_he": "קריאות בדיקה",
        "media_type": "Torah Reading",
        "license": "CC-BY",
        "source_site": "https://wpchar-media.test",
        "description": "a reading",
        "description_he": "קריאה",
        "ref": refs,
    }


class TestMedia:
    def test_save_with_a_list_of_refs_is_refused(self, cleanup, book):
        """CHARACTERIZATION: `Media._normalize` passes `ref` (a list of {sefaria_ref, start_time, end_time}) to
        `Ref()`, so a media record as the library holds them cannot be saved through the class on either backend
        (the 378 records were written by an import script)."""
        url = f"https://{unique_host('media')}/a.mp3"
        refs = [{"sefaria_ref": f"{book} 1:1", "start_time": "0", "end_time": "15.72"}]
        with pytest.raises(Exception) as e:  # noqa: PT011 -- whatever Ref() raises for a list; pinned below
            Media(_media_doc(url, refs)).save()
        assert not isinstance(e.value, NotImplementedError)  # (not a refusal of the storage backend)
        assert get_media_for_ref(f"{book} 1:1") == []

    @pytest.mark.skipif(BACKEND != "postgres", reason="the storage step of Postgres, which Media.save never reaches")
    def test_storage_step_on_postgres(self, cleanup, book):
        """What `Media.save` would store if its normalisation let a record through: the rows a loaded media record
        has (MEDIA, one target per ref with its times), found by ref and deleted through the class."""
        url = f"https://{unique_host('media')}/a.mp3"
        refs = [
            {"sefaria_ref": f"{book} 1:1", "start_time": "0", "end_time": "15.72"},
            {"sefaria_ref": f"{book} 1:2-3", "start_time": "15.72", "end_time": "40"},
        ]
        media = Media(_media_doc(url, refs))
        media._write_postgres(True)
        loaded = Media().load({"_id": media._id})
        assert (loaded.media_url, loaded.source, loaded.media_type) == (url, "WPChar Readings", "Torah Reading")
        assert loaded.ref == refs
        # (a ref finds the media whose refs are it or lie below it: a segment does not find a range around it)
        found = get_media_for_ref(f"{book} 1:1")
        assert [(m["anchorRef"], m["start_time"], m["end_time"], m["media_url"]) for m in found] == [
            (f"{book} 1:1", "0", "15.72", url)
        ]
        assert get_media_for_ref(f"{book} 1:2") == []
        assert [m["anchorRef"] for m in get_media_for_ref(f"{book} 1")] == [f"{book} 1:1", f"{book} 1:2-3"]
        loaded.ref = refs[:1]
        loaded._write_postgres(False)
        assert Media().load({"_id": media._id}).ref == refs[:1]
        assert [m["anchorRef"] for m in get_media_for_ref(f"{book} 1")] == [f"{book} 1:1"]
        Media().load({"_id": media._id}).delete()
        assert Media().load({"_id": media._id}) is None


# ---------------------------------------------------------------------------------------------
# guides
# ---------------------------------------------------------------------------------------------

QUESTIONS = [
    {
        "question": "What is the fixture about?",
        "commentaries": [{"commentaryRef": "Rashi on Genesis 1:1:1", "summaryText": "A summary."}],
    }
]


class TestGuide:
    def test_create_load_update_delete(self, cleanup, book):
        guide = Guide({"ref": f"{book} 1.1-2", "questions": QUESTIONS}).save()
        assert guide.ref == f"{book} 1:1-2"
        loaded = Guide().load_by_ref(model.Ref(f"{book} 1:1-2"))
        assert loaded._id == guide._id
        assert loaded.questions == QUESTIONS
        assert loaded.expanded_refs == [f"{book} 1:1", f"{book} 1:2"]
        contents = loaded.contents()
        assert (contents["anchorRef"], contents["anchorRefExpanded"]) == (
            f"{book} 1:1-2",
            [f"{book} 1:1", f"{book} 1:2"],
        )
        for_client = GuideSet.load_set_for_client(f"{book} 1:2")
        assert [(g["ref"], g["questions"]) for g in for_client] == [(f"{book} 1:1-2", QUESTIONS)]
        assert GuideSet.load_set_for_client(f"{book} 1:3") == []

        loaded.questions = [{"question": "Another?", "commentaries": []}]
        loaded.ref = f"{book} 2"
        loaded.save()
        again = Guide().load_by_ref(model.Ref(f"{book} 2"))
        assert again._id == guide._id
        assert again.questions == [{"question": "Another?", "commentaries": []}]
        assert again.expanded_refs == _segs(book, 2)
        assert Guide().load_by_ref(model.Ref(f"{book} 1:1-2")) is None

        again.delete()
        assert Guide().load_by_ref(model.Ref(f"{book} 2")) is None
        assert GuideSet.load_set_for_client(f"{book} 2:1") == []

    def test_validation(self, cleanup, book):
        with pytest.raises(InputError):
            Guide({"ref": "Not A Ref 4", "questions": QUESTIONS}).save()
        with pytest.raises(InputError):
            Guide({"ref": f"{book} 1:1"}).save()  # `questions` is required


# ---------------------------------------------------------------------------------------------
# passages
# ---------------------------------------------------------------------------------------------


class TestPassage:
    def test_create_load_update_delete(self, cleanup, book):
        passage = Passage({"full_ref": f"{book} 1:1-2", "type": "passage", "source": "WPChar"}).save()
        assert passage.ref_list == [f"{book} 1:1", f"{book} 1:2"]
        wide = Passage({"full_ref": f"{book} 1:1-2:1", "type": "Sugya"}).save()
        assert wide.ref_list == [*_segs(book, 1), f"{book} 2:1"]

        loaded = Passage().load({"full_ref": f"{book} 1:1-2"})
        assert loaded._id == passage._id
        assert (loaded.type, loaded.source, loaded.ref_list) == ("passage", "WPChar", [f"{book} 1:1", f"{book} 1:2"])
        assert sorted(p.full_ref for p in PassageSet({"ref_list": f"{book} 1:2"})) == [
            f"{book} 1:1-2",
            f"{book} 1:1-2:1",
        ]
        # the shortest passage that contains the segment
        assert Passage.containing_segment(model.Ref(f"{book} 1:2")).full_ref == f"{book} 1:1-2"
        assert Passage.containing_segment(model.Ref(f"{book} 2:1")).full_ref == f"{book} 1:1-2:1"
        assert Passage.containing_segment(model.Ref(f"{book} 2:2")) is None

        loaded.full_ref = f"{book} 2:2-3"
        loaded.type = "Mishnah"
        loaded.save()
        again = Passage().load({"full_ref": f"{book} 2:2-3"})
        assert again._id == passage._id
        assert (again.type, again.ref_list) == ("Mishnah", [f"{book} 2:2", f"{book} 2:3"])
        assert Passage().load({"full_ref": f"{book} 1:1-2"}) is None

        again.delete()
        wide.delete()
        assert PassageSet({"ref_list": f"{book} 1:1"}).count() == 0

    def test_validation(self, cleanup, book):
        with pytest.raises(AssertionError):
            Passage({"full_ref": f"{book} 1:1-2", "type": "paragraph"}).save()
        with pytest.raises(InputError):
            Passage({"full_ref": "Not A Ref 4", "type": "passage"}).save()
        assert PassageSet({"ref_list": f"{book} 1:1"}).count() == 0

    def test_two_passages_of_one_ref(self, cleanup, book):
        Passage({"full_ref": f"{book} 1:1-2", "type": "passage"}).save()
        second = Passage({"full_ref": f"{book} 1:1-2", "type": "Sugya"})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: a passage is its range (`passage.anchor_id` is unique, complete-model.md section 5);
            # MongoDB stores a second document for the same range
            with pytest.raises(DuplicateRecordError):
                second.save()
            assert PassageSet({"ref_list": f"{book} 1:1"}).count() == 1
        else:
            second.save()
            assert PassageSet({"ref_list": f"{book} 1:1"}).count() == 2

    def test_same_as_is_not_kept(self, cleanup, book):
        Passage({"full_ref": f"{book} 1:1-2", "type": "Mishnah", "same_as": ["Mishnah Berakhot 1:1"]}).save()
        loaded = Passage().load({"full_ref": f"{book} 1:1-2"})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: `same_as` is not migrated (no document has it; the loader's
            # `passage_same_as_dropped`), so a saved one is recorded as a problem and not stored
            assert not hasattr(loaded, "same_as")
        else:
            assert loaded.same_as == ["Mishnah Berakhot 1:1"]

    def test_index_delete(self, titles, own_book):
        passage = Passage({"full_ref": f"{own_book} 1:1-2", "type": "passage"}).save()
        model.library.get_index(own_book).delete()
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: a passage is a range of chunks of the work and goes with it; MongoDB has no
            # cascade and keeps a passage whose `full_ref` no longer parses
            assert Passage().load({"_id": passage._id}) is None
        else:
            assert Passage().load({"full_ref": f"{own_book} 1:1-2"}) is not None
