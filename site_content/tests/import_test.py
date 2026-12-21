"""import_strapi_content against a synthetic snapshot shaped like the real 2026-11-16 one."""

import copy
import io
import json

import pytest
from django.core.management import CommandError, call_command
from django.test import override_settings

from site_content.cache import get_content_version
from site_content.models import (
    JobPosting,
    Message,
    Product,
    ProductCallToAction,
    ProductLocale,
    SidebarAd,
    TeamMember,
)
from site_content.strapi_import import (
    GraphQLSource,
    MediaHandler,
    SnapshotSource,
    StrapiImporter,
    is_placeholder_url,
    known_media_urls,
)

pytestmark = pytest.mark.django_db

CDN = "https://cdn.example/"


def meta(doc_id, locale="en"):
    return {
        "documentId": doc_id,
        "locale": locale,
        "createdAt": "2024-01-01T10:00:00.000Z",
        "updatedAt": "2024-01-02T10:00:00.000Z",
        "publishedAt": "2024-01-02T10:00:00.000Z",
    }


AUDIENCE = {
    "shouldDeployOnMobile": True,
    "showToNewVisitors": True,
    "showToReturningVisitors": True,
    "showToSustainers": False,
    "showToNonSustainers": True,
    "showToDonor": None,
    "showToNonDonor": None,
}


def banner(doc_id, locale="en", **kw):
    row = {
        **meta(doc_id, locale),
        "internalBannerName": f"name-{doc_id}",
        "bannerText": f"text {locale}\n\nmore",
        "buttonText": "Donate",
        "buttonURL": "https://donate.example/x",
        "mobileButtonURL": None,
        "bannerStartDate": "2030-01-01T00:00:00.000Z",
        "bannerEndDate": "2030-01-10T00:00:00.000Z",
        "showDelay": 1,
        "bannerBackgroundColor": "#CB6158",
        **AUDIENCE,
        "countriesToTarget": None,
    }
    row.update(kw)
    return row


def modal(doc_id, locale="en", **kw):
    row = {
        **meta(doc_id, locale),
        "internalModalName": f"modal-{doc_id}",
        "modalHeader": None,
        "modalText": f"**modal** {locale}",
        "buttonText": "Go",
        "buttonURL": "https://example.org/m",
        "mobileButtonURL": "https://example.org/mobile",
        "modalStartDate": "2030-01-01T00:00:00.000Z",
        "modalEndDate": "2030-01-10T00:00:00.000Z",
        "showDelay": 0,
        **AUDIENCE,
        "countriesToTarget": {"countryMode": "exclude", "countries": [{"name": "United Kingdom", "code": "GB"}]},
    }
    row.update(kw)
    return row


def media(name):
    return {"url": CDN + name, "alternativeText": None, "name": name, "mime": "image/svg+xml"}


def sidebar_ad(doc_id, locale="en", **kw):
    row = {
        **meta(doc_id, locale),
        "internalCampaignId": f"camp-{doc_id}",
        "startTime": "2030-01-01T00:00:00.000Z",
        "endTime": "2030-02-01T00:00:00.000Z",
        "title": "Title",
        "bodyText": "Body",
        "buttonText": "More",
        "buttonURL": "https://www.example.org/topics/x",
        "buttonIcon": media("icon_abc.svg"),
        "buttonAboveOrBelow": "below",
        "debug": False,
        "keywords": "a,!b",
        "isNewsletterSubscriptionInputForm": None,
        "newsletterMailingLists": [{"newsletterName": "Weekly"}],
        "sidebarAdBackgroundColor": None,
    }
    row.update(kw)
    return row


def product(doc_id, locale="en", rank=1000, ctas=(), **kw):
    row = {
        **meta(doc_id, locale),
        "title": f"Product {doc_id}",
        "url": None,
        "type": None,
        "description": "**desc**",
        "rectanglion": media(f"rect_{doc_id}.svg"),
        "rank": rank,
        "call_to_actions": [{"documentId": c, "text": "t", "url": "u", "locale": locale, "icon": None} for c in ctas],
    }
    row.update(kw)
    return row


def cta(doc_id, product_id, locale="en", **kw):
    row = {
        **meta(doc_id, locale),
        "url": "https://www.example.org/x",
        "text": f"cta {locale}",
        "icon": None,
        "product": {"documentId": product_id, "title": "p"} if product_id else None,
    }
    row.update(kw)
    return row


def team(doc_id, locale="en", **kw):
    row = {
        **meta(doc_id, locale),
        "teamName": f"Person {doc_id} {locale}",
        "teamTitle": "Engineer",
        "isTeamBoardMember": False,
        "teamMemberImage": media(f"photo_{doc_id}.jpg"),
    }
    row.update(kw)
    return row


def job(doc_id, **kw):
    row = {
        "documentId": doc_id,
        "createdAt": "2024-01-01T10:00:00.000Z",
        "updatedAt": "2024-01-01T10:00:00.000Z",
        "publishedAt": "2024-01-01T10:00:00.000Z",
        "jobDescription": "Engineer",
        "jobLink": "https://x.breezy.hr/p/1",
        "jobDepartmentCategory": "HR_and_Operations",
        "jobPostingStartDate": "2024-01-01T00:00:00.000Z",
        "jobPostingEndDate": "2031-01-01T00:00:00.000Z",
    }
    row.update(kw)
    return row


def snapshot_files():
    return {
        "banners-published.json": {
            "data": {
                "en_banners": [banner("b1"), banner("b2", showDelay=None, bannerBackgroundColor="red")],
                "he_banners": [banner("b1", "he")],
                "total_connection": {"pageInfo": {"total": 2}},
            }
        },
        "supp-banners-showTo-published.json": {
            "data": {
                "en_banners": [{"documentId": "b1", "locale": "en", "showTo": "logged_in_only"}],
                "he_banners": [],
            }
        },
        "modals-published.json": {
            "data": {
                "en_modals": [
                    modal("m1"),
                    modal("m-reversed", modalEndDate="2029-12-31T00:00:00.000Z"),
                ],
                "he_modals": [modal("m-he-only", "he", modalHeader="כותרת")],
            }
        },
        "supp-modals-showTo-published.json": {
            "data": {
                "en_modals": [
                    {"documentId": "m1", "locale": "en", "showTo": "both_logged_in_and_logged_out"},
                    {"documentId": "m-reversed", "locale": "en", "showTo": "logged_out_only"},
                ],
                "he_modals": [{"documentId": "m-he-only", "locale": "he", "showTo": "both_logged_in_and_logged_out"}],
            }
        },
        "sidebar-ads-published.json": {
            "data": {
                "en_sidebarAds": [sidebar_ad("s1"), sidebar_ad("s2", buttonIcon=None)],
                "he_sidebarAds": [sidebar_ad("s1", "he"), sidebar_ad("s-he", "he")],
            }
        },
        "supp-sidebarAds-pageType-published.json": {
            "data": {
                "en_sidebarAds": [{"documentId": "s1", "locale": "en", "pageType": "book_toc"}],
                "he_sidebarAds": [],
            }
        },
        "products-published.json": {
            "data": {
                "en_products": [product("p1", rank=2000, ctas=["c2", "c1"]), product("p2", rank=1000)],
                "he_products": [product("p1", "he", rank=1, ctas=["c1"]), product("p-he", "he", rank=5, ctas=["c3"])],
            }
        },
        "cta-labels-published.json": {
            "data": {
                "en_ctaLabels": [cta("c1", "p1"), cta("c2", "p1", icon=media("cta_icon.svg")), cta("c-orphan", None)],
                "he_ctaLabels": [cta("c1", "p1", "he"), cta("c3", "p-he", "he")],
            }
        },
        "job-postings-published.json": {
            "data": {
                "jobPostings": [
                    job("j1"),
                    job("j2", jobDepartmentCategory=None, jobPostingStartDate=None, jobPostingEndDate=None),
                ]
            }
        },
        "team-members-published.json": {
            "data": {
                "en_teamMembers": [
                    team("t1"),
                    team("t2", teamTitle=None, isTeamBoardMember=True, teamMemberImage=None),
                ],
                "he_teamMembers": [team("t1", "he"), team("t-he-only", "he")],
            }
        },
    }


def write_snapshot(root, files=None):
    directory = root / "graphql-direct"
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in (files or snapshot_files()).items():
        (directory / name).write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    return root


@pytest.fixture
def snapshot(tmp_path):
    return write_snapshot(tmp_path / "snapshot")


class FakeUploader:
    def __init__(self, fail=()):
        self.calls = []
        self.fail = set(fail)

    def url_for(self, name):
        return f"https://storage.googleapis.com/test-bucket/site-content/{name}"

    def upload(self, path, name):
        if name in self.fail:
            raise OSError("upload refused")
        with open(path, "rb") as f:
            self.calls.append((name, f.read()))
        return self.url_for(name)


def run(source, **kwargs):
    return StrapiImporter(source, **kwargs).run()


def test_import_creates_everything(snapshot):
    report = run(SnapshotSource(snapshot))
    counts = report.counts
    assert dict(counts["banners"].source) == {"en": 2, "he": 1}
    assert dict(counts["modals"].source) == {"en": 2, "he": 1}
    assert dict(counts["jobPostings"].source) == {None: 2}
    assert counts["banners"].created == 2
    assert counts["modals"].created == 3
    assert counts["sidebarAds"].created == 3
    assert counts["products"].created == 3
    assert counts["ctaLabels"].created == 3
    assert counts["ctaLabels"].skipped == 1
    assert counts["jobPostings"].created == 2
    assert counts["teamMembers"].created == 2
    assert counts["teamMembers"].skipped == 1
    assert Message.objects.filter(kind="banner").count() == 2
    assert Message.objects.filter(kind="modal").count() == 3
    assert all(m.updated_by == "strapi-import" for m in Message.objects.all())


def test_banner_fields_and_locales(snapshot):
    run(SnapshotSource(snapshot))
    b1 = Message.objects.get(strapi_document_id="b1")
    assert b1.kind == "banner" and b1.enabled
    assert b1.internal_name == "name-b1"
    assert b1.show_to == "logged_in_only"
    assert b1.background_color == "#CB6158"
    assert b1.created_at.isoformat().startswith("2024-01-01T10:00:00")
    assert sorted(b1.locales.values_list("locale", flat=True)) == ["en", "he"]
    en = b1.locales.get(locale="en")
    assert en.text == "text en\n\nmore"
    assert (en.button_url, en.mobile_button_url, en.header) == ("https://donate.example/x", "", "")
    assert (b1.show_to_sustainers, b1.show_to_donor, b1.show_to_non_donor) == (False, False, False)


def test_null_and_invalid_fields_get_defaults_and_are_reported(snapshot):
    report = run(SnapshotSource(snapshot))
    b2 = Message.objects.get(strapi_document_id="b2")
    assert b2.show_to == "both_logged_in_and_logged_out"
    assert b2.show_delay == 1
    assert b2.background_color == ""
    reported = {(t, d, f) for t, d, _, f, _, _, _ in report.defaults}
    assert ("banners", "b2", "showTo") in reported
    assert ("banners", "b2", "showDelay") in reported
    assert ("banners", "b2", "bannerBackgroundColor") in reported
    assert ("banners", "b1", "showToDonor") in reported
    assert ("sidebarAds", "s2", "pageType") in reported
    assert ("sidebarAds", "s1", "showTo") in reported
    assert ("jobPostings", "j2", "jobDepartmentCategory") in reported
    assert ("banners", "b1", "showTo") not in reported
    text = "\n".join(report.lines())
    assert "banners.showTo: 1" in text
    assert "b2 showTo: None -> 'both_logged_in_and_logged_out'" in text


def test_reversed_window_is_imported_disabled(snapshot):
    report = run(SnapshotSource(snapshot))
    reversed_modal = Message.objects.get(strapi_document_id="m-reversed")
    assert reversed_modal.enabled is False
    assert reversed_modal.end_at > reversed_modal.start_at
    assert any(d == "m-reversed" and f == "end" for _, d, _, f, _, _, _ in report.defaults)


def test_hebrew_only_documents(snapshot):
    run(SnapshotSource(snapshot))
    he_modal = Message.objects.get(strapi_document_id="m-he-only")
    assert list(he_modal.locales.values_list("locale", flat=True)) == ["he"]
    assert he_modal.locales.get().header == "כותרת"
    assert list(SidebarAd.objects.get(strapi_document_id="s-he").locales.values_list("locale", flat=True)) == ["he"]
    assert ProductLocale.objects.get(product__strapi_document_id="p-he").locale == "he"
    assert not TeamMember.objects.filter(strapi_document_id="t-he-only").exists()


def test_sidebar_ads_products_jobs_team(snapshot):
    run(SnapshotSource(snapshot))
    s1 = SidebarAd.objects.get(strapi_document_id="s1")
    assert (s1.page_type, s1.button_position, s1.keywords) == ("book_toc", "below", "a,!b")
    assert s1.newsletter_lists == ["Weekly"]
    assert s1.button_icon_url == CDN + "icon_abc.svg"
    assert s1.is_newsletter_form is False
    assert s1.locales.get(locale="en").show_to == "all"

    p1 = Product.objects.get(strapi_document_id="p1")
    assert p1.rank == 2000.0
    assert [c.strapi_document_id for c in p1.call_to_actions.all()] == ["c2", "c1"]
    assert sorted(
        ProductCallToAction.objects.get(strapi_document_id="c1").locales.values_list("locale", flat=True)
    ) == ["en", "he"]
    assert ProductCallToAction.objects.get(strapi_document_id="c2").icon_url == CDN + "cta_icon.svg"
    assert ProductCallToAction.objects.get(strapi_document_id="c3").product.strapi_document_id == "p-he"
    assert not ProductCallToAction.objects.filter(strapi_document_id="c-orphan").exists()

    j1 = JobPosting.objects.get(strapi_document_id="j1")
    assert j1.department == "HR and Operations" and j1.title == "Engineer"
    j2 = JobPosting.objects.get(strapi_document_id="j2")
    assert (j2.start_at, j2.end_at, j2.department) == (None, None, "Engineering")

    t2 = TeamMember.objects.get(strapi_document_id="t2")
    assert t2.is_board_member and t2.image_url == ""
    assert t2.locales.get(locale="en").title == ""


def test_job_postings_missing_a_date_are_imported_disabled(tmp_path):
    files = snapshot_files()
    files["job-postings-published.json"]["data"]["jobPostings"].append(job("j-no-end", jobPostingEndDate=None))
    report = run(SnapshotSource(write_snapshot(tmp_path / "s", files)))
    assert JobPosting.objects.get(strapi_document_id="j1").enabled is True
    for doc_id in ("j2", "j-no-end"):
        assert JobPosting.objects.get(strapi_document_id=doc_id).enabled is False
    notes = {d: note for t, d, _, f, _, _, note in report.defaults if t == "jobPostings" and f == "enabled"}
    assert notes == {"j2": "no jobPostingStartDate or jobPostingEndDate", "j-no-end": "no jobPostingEndDate"}
    second = run(SnapshotSource(write_snapshot(tmp_path / "s", files)))
    assert second.counts["jobPostings"].unchanged == 3


def test_rerun_is_idempotent(snapshot):
    run(SnapshotSource(snapshot))
    versions = dict(Message.objects.values_list("strapi_document_id", "version"))
    totals = [m.objects.count() for m in (Message, SidebarAd, Product, ProductCallToAction, JobPosting, TeamMember)]
    report = run(SnapshotSource(snapshot))
    for key, counts in report.counts.items():
        assert counts.created == 0, key
        assert counts.updated == 0, key
    assert report.counts["banners"].unchanged == 2
    assert dict(Message.objects.values_list("strapi_document_id", "version")) == versions
    assert [
        m.objects.count() for m in (Message, SidebarAd, Product, ProductCallToAction, JobPosting, TeamMember)
    ] == totals


def test_rerun_updates_in_place(tmp_path, snapshot):
    run(SnapshotSource(snapshot))
    original = Message.objects.get(strapi_document_id="b1")
    files = snapshot_files()
    files["banners-published.json"]["data"]["en_banners"][0]["bannerText"] = "new text"
    files["banners-published.json"]["data"]["he_banners"] = []
    files["cta-labels-published.json"]["data"]["en_ctaLabels"].pop(1)
    changed = write_snapshot(tmp_path / "changed", files)
    report = run(SnapshotSource(changed))
    updated = Message.objects.get(strapi_document_id="b1")
    assert updated.pk == original.pk
    assert updated.version == original.version + 1
    assert list(updated.locales.values_list("locale", flat=True)) == ["en"]
    assert updated.locales.get().text == "new text"
    assert report.counts["banners"].updated == 1
    assert not ProductCallToAction.objects.filter(strapi_document_id="c2").exists()


def test_dry_run_writes_nothing(snapshot):
    uploader = FakeUploader()
    version_before = get_content_version()
    report = StrapiImporter(
        SnapshotSource(snapshot),
        media=MediaHandler(uploader=uploader, media_dir=snapshot / "media", dry_run=True),
        dry_run=True,
    ).run()
    assert report.counts["banners"].created == 2
    for model in (Message, SidebarAd, Product, ProductCallToAction, JobPosting, TeamMember):
        assert model.objects.count() == 0
    assert uploader.calls == []
    assert report.media["would_upload"] > 0
    assert get_content_version() == version_before
    assert report.lines()[0].endswith("(dry run, nothing written)")


def test_import_bumps_content_version(snapshot):
    before = get_content_version()
    run(SnapshotSource(snapshot))
    assert get_content_version() > before


def test_media_uploaded_from_media_dir_then_reused(snapshot):
    media_dir = snapshot / "media"
    media_dir.mkdir()
    (media_dir / "icon_abc.svg").write_bytes(b"<svg/>")
    for name in ("rect_p1.svg", "rect_p2.svg", "rect_p-he.svg", "cta_icon.svg", "photo_t1.jpg"):
        (media_dir / name).write_bytes(name.encode())
    uploader = FakeUploader()
    fetched = []
    handler = MediaHandler(uploader=uploader, media_dir=media_dir, fetch=lambda url: fetched.append(url) or b"x")
    report = run(SnapshotSource(snapshot), media=handler)
    uploaded = dict(uploader.calls)
    assert uploaded["icon_abc.svg"] == b"<svg/>"
    assert len(uploader.calls) == len(uploaded), "each file uploaded once"
    assert fetched == []
    assert SidebarAd.objects.get(strapi_document_id="s1").button_icon_url == uploader.url_for("icon_abc.svg")
    assert ProductLocale.objects.get(product__strapi_document_id="p1", locale="en").image_url == uploader.url_for(
        "rect_p1.svg"
    )
    assert report.media["uploaded"] == len(uploaded)

    second = FakeUploader()
    report = run(
        SnapshotSource(snapshot),
        media=MediaHandler(uploader=second, media_dir=media_dir, known_urls=known_media_urls()),
    )
    assert second.calls == []
    assert report.media["already_uploaded"] > 0
    assert all(c.unchanged and not c.updated for c in report.counts.values() if c.documents)


def test_media_downloaded_when_missing_and_failures_keep_original(snapshot):
    uploader = FakeUploader(fail={"photo_t1.jpg"})
    fetched = []
    handler = MediaHandler(uploader=uploader, media_dir=None, fetch=lambda url: fetched.append(url) or b"bytes")
    report = run(SnapshotSource(snapshot), media=handler)
    assert CDN + "icon_abc.svg" in fetched
    assert ("icon_abc.svg", b"bytes") in uploader.calls
    assert TeamMember.objects.get(strapi_document_id="t1").image_url == CDN + "photo_t1.jpg"
    assert report.media["failed"] == 1
    assert any("photo_t1.jpg" in message for _, _, message in report.problems)


def test_skip_media_keeps_urls(snapshot):
    report = run(SnapshotSource(snapshot), media=MediaHandler(skip=True))
    assert TeamMember.objects.get(strapi_document_id="t1").image_url == CDN + "photo_t1.jpg"
    assert report.media["kept_original"] > 0


def test_bad_row_is_skipped_without_stopping_the_import(tmp_path):
    files = snapshot_files()
    files["banners-published.json"]["data"]["en_banners"].append(banner("b-nodates", bannerStartDate=None))
    files["banners-published.json"]["data"]["en_banners"].append(banner("b-notext", bannerText=None))
    files["banners-published.json"]["data"]["en_banners"].append(banner("b-long", internalBannerName="x" * 300))
    report = run(SnapshotSource(write_snapshot(tmp_path / "s", files)))
    assert report.counts["banners"].created == 2
    assert report.counts["banners"].skipped == 3
    problems = {d: m for _, d, m in report.problems}
    assert "missing start or end date" in problems["b-nodates"]
    assert "no usable locale" in problems["b-notext"]
    assert "failed validation" in problems["b-long"]
    assert Message.objects.filter(strapi_document_id="b1").exists()


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://example.com", True),
        ("https://www.example.com/x", True),
        ("www.example.com", True),
        ("HTTP://Example.COM/", True),
        ("https://www.example.org/x", False),
        ("https://notexample.com/", False),
        ("/example.com", False),
    ],
)
def test_is_placeholder_url(url, expected):
    assert is_placeholder_url(url) is expected


def test_placeholder_urls_are_blanked_and_reported(tmp_path):
    files = snapshot_files()
    data = files["cta-labels-published.json"]["data"]
    data["en_ctaLabels"].append(cta("c-placeholder", "p1", url="https://example.com"))
    data["he_ctaLabels"].append(cta("c-placeholder", "p1", "he", url="www.example.com"))
    data["en_ctaLabels"].append(cta("c-half", "p1", url="https://www.example.com/x"))
    data["he_ctaLabels"].append(cta("c-half", "p1", "he"))
    report = run(SnapshotSource(write_snapshot(tmp_path / "s", files)))
    assert not ProductCallToAction.objects.filter(strapi_document_id="c-placeholder").exists()
    half = ProductCallToAction.objects.get(strapi_document_id="c-half")
    assert list(half.locales.values_list("locale", flat=True)) == ["he"]
    notes = {(d, loc): (raw, applied, note) for t, d, loc, f, raw, applied, note in report.defaults if f == "url"}
    assert notes == {
        ("c-placeholder", "en"): ("https://example.com", "", "placeholder URL"),
        ("c-placeholder", "he"): ("www.example.com", "", "placeholder URL"),
        ("c-half", "en"): ("https://www.example.com/x", "", "placeholder URL"),
    }


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


class FakeSession:
    def __init__(self, files):
        self.files = files
        self.queries = []

    def post(self, url, json, timeout, headers):
        query = json["query"]
        self.queries.append((url, query))
        status = "draft" if "status: DRAFT" in query else "published"
        if "notNull" in query:
            supp = self.files.get(f"supp-banners-showTo-{status}.json")
            if "banners" in query and supp:
                return FakeResponse(copy.deepcopy(supp))
            return FakeResponse({"data": {}})
        for name, content in self.files.items():
            if name.startswith("supp-") or not name.endswith(f"-{status}.json"):
                continue
            keys = [k for k in content["data"] if k != "total_connection"]
            if all(f"{k}:" in query for k in keys):
                return FakeResponse(copy.deepcopy(content))
        if status == "draft":
            return FakeResponse({"data": {}})
        raise AssertionError(f"unexpected query {query[:80]}")


def test_graphql_source_reads_published_rows_and_supplementary_fields():
    session = FakeSession(snapshot_files())
    source = GraphQLSource("https://strapi.example/", session=session)
    report = run(source)
    assert all(url == "https://strapi.example/graphql" for url, _ in session.queries)
    assert all("pagination: { limit: -1 }" in q for _, q in session.queries)
    assert any("status: PUBLISHED" in q for _, q in session.queries)
    assert any("showTo: { notNull: true }" in q for _, q in session.queries)
    assert any("pageType: { notNull: true }" in q for _, q in session.queries)
    assert Message.objects.get(strapi_document_id="b1").show_to == "logged_in_only"
    assert report.counts["banners"].created == 2


def test_graphql_errors_abort():
    class ErrorSession:
        def post(self, *args, **kwargs):
            return FakeResponse({"errors": [{"message": "boom"}]})

    with pytest.raises(RuntimeError, match="boom"):
        run(GraphQLSource("https://strapi.example", session=ErrorSession()))
    assert Message.objects.count() == 0


def draft_files():
    """A published modal with an unpublished Hebrew draft, plus draft-only documents of each switchable type."""
    files = snapshot_files()
    files["modals-draft.json"] = {
        "data": {
            "en_modals": [
                {**modal("m1", modalText="edited, not yet published"), "publishedAt": None},
                {
                    **modal(
                        "m-old", modalStartDate="2020-01-01T00:00:00.000Z", modalEndDate="2020-02-01T00:00:00.000Z"
                    ),
                    "publishedAt": None,
                },
                {**modal("m-draft-future"), "publishedAt": None},
                {**modal("m-draft-empty", modalText=None), "publishedAt": None},
            ],
            "he_modals": [{**modal("m1", "he"), "publishedAt": None}],
        }
    }
    files["supp-modals-showTo-draft.json"] = {
        "data": {"en_modals": [{"documentId": "m-old", "locale": "en", "showTo": "logged_out_only"}], "he_modals": []}
    }
    files["banners-draft.json"] = {
        "data": {"en_banners": [{**banner("b-draft"), "publishedAt": None}], "he_banners": []}
    }
    files["sidebar-ads-draft.json"] = {
        "data": {"en_sidebarAds": [{**sidebar_ad("s-draft"), "publishedAt": None}], "he_sidebarAds": []}
    }
    files["products-draft.json"] = {
        "data": {"en_products": [{**product("p-draft"), "publishedAt": None}], "he_products": []}
    }
    files["job-postings-draft.json"] = {"data": {"jobPostings": [{**job("j-draft"), "publishedAt": None}]}}
    files["cta-labels-draft.json"] = {
        "data": {"en_ctaLabels": [{**cta("c-draft", "p1"), "publishedAt": None}], "he_ctaLabels": []}
    }
    return files


def test_draft_only_documents_are_imported_switched_off(tmp_path):
    report = run(SnapshotSource(write_snapshot(tmp_path, draft_files())))
    old = Message.objects.get(strapi_document_id="m-old")
    assert old.enabled is False
    assert old.show_to == "logged_out_only"
    assert old.internal_name == "modal-m-old"
    assert Message.objects.get(strapi_document_id="m-draft-future").enabled is False
    assert Message.objects.get(strapi_document_id="b-draft").enabled is False
    assert SidebarAd.objects.get(strapi_document_id="s-draft").enabled is False
    assert Product.objects.get(strapi_document_id="p-draft").enabled is False
    assert JobPosting.objects.get(strapi_document_id="j-draft").enabled is False
    counts = report.counts
    assert counts["modals"].drafts_off == 2
    assert counts["banners"].drafts_off == 1
    assert counts["sidebarAds"].drafts_off == 1
    assert counts["products"].drafts_off == 1
    assert counts["jobPostings"].drafts_off == 1
    assert dict(counts["modals"].draft_source) == {"en": 4, "he": 1}
    assert ("modals", "m-draft-empty", "skipped draft: no usable locale") in report.problems


def test_published_documents_keep_their_published_version(tmp_path):
    report = run(SnapshotSource(write_snapshot(tmp_path, draft_files())))
    m1 = Message.objects.get(strapi_document_id="m1")
    assert m1.enabled is True
    assert [loc.text for loc in m1.locales.all()] == ["**modal** en"]
    assert ("modals", "m1", "[he] not imported: draft locale of a published document") in report.problems
    assert report.counts["modals"].drafts_off == 2


def test_call_to_action_and_team_drafts_are_not_read(tmp_path):
    run(SnapshotSource(write_snapshot(tmp_path, draft_files())))
    assert not ProductCallToAction.objects.filter(strapi_document_id="c-draft").exists()


def test_missing_draft_files_read_as_no_drafts(snapshot):
    report = run(SnapshotSource(snapshot))
    assert all(c.drafts_off == 0 for c in report.counts.values())
    assert all(sum(c.draft_source.values()) == 0 for c in report.counts.values())


def test_rerun_with_drafts_is_idempotent(tmp_path):
    root = write_snapshot(tmp_path, draft_files())
    run(SnapshotSource(root))
    report = run(SnapshotSource(root))
    assert report.counts["modals"].created == 0
    assert report.counts["modals"].updated == 0
    assert Message.objects.get(strapi_document_id="m-old").enabled is False


def test_graphql_source_reads_drafts_read_only():
    session = FakeSession(draft_files())
    run(GraphQLSource("https://strapi.example/", session=session))
    draft_queries = [q for _, q in session.queries if "status: DRAFT" in q]
    assert any("en_modals: modals(" in q for q in draft_queries)
    assert not any("teamMembers" in q or "ctaLabels" in q for q in draft_queries)
    assert all(q.startswith("query {") for _, q in session.queries)
    assert Message.objects.get(strapi_document_id="m-old").enabled is False


def test_command_dry_run_prints_summary(snapshot):
    out = io.StringIO()
    call_command("import_strapi_content", snapshot_dir=str(snapshot), skip_media=True, dry_run=True, stdout=out)
    text = out.getvalue()
    assert "dry run" in text
    assert "banners: source en=2 he=1; documents=2 created=2" in text
    assert "drafts_imported_off=0" in text
    assert "Defaults applied:" in text
    assert Message.objects.count() == 0


@override_settings(SITE_CONTENT_IMAGE_BUCKET=None)
def test_command_requires_bucket_unless_media_skipped(snapshot):
    with pytest.raises(CommandError, match="SITE_CONTENT_IMAGE_BUCKET"):
        call_command("import_strapi_content", snapshot_dir=str(snapshot), stdout=io.StringIO())


def test_command_writes(snapshot):
    call_command(
        "import_strapi_content", snapshot_dir=str(snapshot / "graphql-direct"), skip_media=True, stdout=io.StringIO()
    )
    assert Message.objects.count() == 5
