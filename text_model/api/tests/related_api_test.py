"""`/api/tm/related/<ref>` and `/api/tm/related/<ref>/websites` against the old `/api/related/<ref>` (as reader-next
asks it: `with_links=0&sheets=count`) and `/api/related/<ref>/websites`, both asked in this process on Postgres.

The truth is the old endpoint's lists, reduced to the fields reader-next reads of each item (inventory 3.14, 3.15):
the new answer must hold the same items in the same order, each anchored to the same place and filed under the same
segments of the ref. An old item names every segment its anchor covers, in the whole library; the new one names those
inside the ref asked (the only ones a reader of that ref looks up), so the old lists are cut to the ref's segments.

One decided difference is taken into account, not hidden (`_old_media`): the old read gives every audio clip of a ref
the source, license and description of the last recording it found (`get_media_for_ref` reads `media` after its
loop); the new one gives each clip its own recording's.
"""

import functools

import pytest

# book types of reader-next/fixtures/api/manifest.json, plus the edge cases
SECTIONS = [
    "Genesis 1",  # Torah chapter: topics, manuscripts, audio
    "Genesis 22",
    "Berakhot 2a",  # Talmud daf: manuscripts anchored to ranges over several dapim
    "Shabbat 31a",
    "Psalms 23",
    "Mishnah Berakhot 1",
    "Pirkei Avot 1",  # guides
    "Rashi on Genesis 1:1",  # commentary, depth 3
    "Ramban on Exodus 6:2",  # ref-topic links kept as written (no text at load)
    "Shulchan Arukh, Orach Chayim 1",  # alt structures
    "Mishneh Torah, Foundations of the Torah 1",
    "Pesach Haggadah, Kadesh",  # complex schema
    "Siddur Ashkenaz, Weekday, Shacharit, Preparatory Prayers, Modeh Ani",
    "Zohar, Bereshit 1",
    "Jastrow, אַבָּא I",  # dictionary entry
    "Ben Yehuda Dictionary, אבה",  # dictionary with manuscript pages
    "The Jewish Spiritual Heroes, Volume I; The Creators of the Mishna, Hillel 1",  # topics on a node
    "Exodus 20",
    "Leviticus 19",
    "Genesis 1:30-2:3",  # spanning
    "Genesis 1:1",  # a segment
    "Genesis 1:1-5",  # a range
    "Sefer HaChinukh 1",
    "Rashi on Genesis 1:3",  # an address with no text
]
WEB_REFS = [
    "Genesis 1:1",
    "Genesis 1:27",
    "Genesis 1:2",
    "Genesis 1:3",
    "Leviticus 19:18",
    "Deuteronomy 6:4",
    "Exodus 19:6",
    "Psalms 23:1",
    "Judges 1:1",  # pages citing the whole book (a node anchor)
    "Berakhot 2a:1",
    "Mishnah Sanhedrin 4:5",
    "Midrash Tanchuma, Bereshit 1:1",
    "Zohar, Bereshit 1:1",
    "Rashi on Genesis 1:1:1",
    "Jastrow, אַבָּא I 1",
    "Pesach Haggadah, Kadesh 2",
]


def _url(ref):
    return ref.replace(" ", "_")


@functools.cache
def _answers(api, tref):
    old_status, old = api.get(f"/api/related/{_url(tref)}", with_links=0, sheets="count")
    new_status, new = api.get(f"/api/tm/related/{_url(tref)}")
    assert old_status == 200, old
    assert "error" not in old, old
    assert new_status == 200, new
    return old, new


def _expanded(item, segments):
    """The segments of the ref an old item is filed under by reader-next's `groupByRef`, as indexes."""
    index_of = {name: i for i, name in enumerate(segments)}
    refs = item.get("anchorRefExpanded")
    if refs is None:
        refs = [item["anchorRef"]]  # an audio clip: anchored to one segment (every media target is a chunk)
    return sorted({index_of[r] for r in refs if r in index_of})


def _old_topics(old, segments):
    out = []
    for t in old["topics"]:
        source = t.get("dataSource")
        filed = _expanded(t, segments)
        if not filed:
            # anchored only to addresses that have no text (a link kept as written, "Ramban on Exodus 6:2:2"): the
            # old answer lists it under segment refs nothing shows; the new one leaves it out
            assert not set(t["anchorRefExpanded"]) & set(segments)
            continue
        out.append(
            {
                "topic": t["topic"],
                "title": t["title"],
                "pr": (t.get("order") or {}).get("pr"),
                "description": t.get("description") or {},
                "dataSource": None if not source else {"en": source["en"], "he": source["he"]},
                "anchorRef": t["anchorRef"],
                "segments": filed,
            }
        )
    return out


def _new_topics(new):
    out = []
    for link in new["topicLinks"]:
        topic = new["topics"][link["topic"]]
        out.append(
            {
                "topic": topic["slug"],
                "title": topic["title"],
                "pr": link.get("pr"),
                "description": topic.get("description", {}),
                "dataSource": new["dataSources"][link["dataSource"]] if "dataSource" in link else None,
                "anchorRef": link["anchorRef"],
                "segments": link["segments"],
            }
        )
    return out


MANUSCRIPT = {
    "title": "title",
    "he_title": "heTitle",
    "description": "description",
    "he_description": "heDescription",
    "license": "license",
    "source": "source",
}


def _old_manuscripts(old, segments):
    return [
        {
            "manuscript_slug": m["manuscript_slug"],
            "page_id": m["page_id"],
            "image_url": m["image_url"],
            "thumbnail_url": m["thumbnail_url"],
            "manuscript": {k: m["manuscript"].get(k) for k in MANUSCRIPT},
            "anchorRef": m["anchorRef"],
            "segments": _expanded(m, segments),
        }
        for m in old["manuscripts"]
    ]


def _new_manuscripts(new):
    out = []
    for page in new["manuscriptPages"]:
        manuscript = new["manuscripts"][page["manuscript"]]
        out.append(
            {
                "manuscript_slug": manuscript["slug"],
                "page_id": page["pageId"],
                "image_url": page["image"],
                "thumbnail_url": page["thumbnail"],
                "manuscript": {old: manuscript.get(new_key) for old, new_key in MANUSCRIPT.items()},
                "anchorRef": page["anchorRef"],
                "segments": page["segments"],
            }
        )
    return out


RECORDING = {
    "source": "source",
    "source_he": "sourceHe",
    "source_site": "sourceSite",
    "license": "license",
    "description": "description",
    "description_he": "descriptionHe",
}


def _old_media(old, segments, with_recording):
    out = []
    for m in old["media"]:
        clip = {
            "media_url": m["media_url"],
            "start_time": m["start_time"],
            "end_time": m["end_time"],
            "anchorRef": m["anchorRef"],
            "segments": _expanded(m, segments),
        }
        if with_recording:
            clip.update({k: m.get(k) for k in RECORDING})
        out.append(clip)
    return out


def _new_media(new, with_recording):
    out = []
    for c in new["mediaClips"]:
        recording = new["media"][c["media"]]
        clip = {
            "media_url": recording["url"],
            "start_time": c["start"],
            "end_time": c["end"],
            "anchorRef": c["anchorRef"],
            "segments": c["segments"],
        }
        if with_recording:
            clip.update({old: recording.get(new_key) for old, new_key in RECORDING.items()})
        out.append(clip)
    return out


@pytest.mark.parametrize("tref", SECTIONS)
def test_segments_are_the_refs_segments(api, tref):
    from sefaria.model import Ref

    old, new = _answers(api, tref)
    oref = Ref(tref)
    assert new["ref"] == oref.normal()
    assert new["heRef"] == oref.he_normal()
    assert new["book"] == oref.index.title
    # the ref's segments that have text, in reading order: every one is a segment of the ref for the old classes
    every = [r.normal() for r in oref.all_segment_refs()]
    assert [s for s in every if s in set(new["segments"])] == new["segments"]
    # and nothing the old answer files under a segment of the ref is filed under one the new answer does not have
    filed = {r for key in ("topics", "manuscripts", "guides") for item in old[key] for r in item["anchorRefExpanded"]}
    assert filed & set(every) <= set(new["segments"])


@pytest.mark.parametrize("tref", SECTIONS)
def test_topics(api, tref):
    old, new = _answers(api, tref)
    assert _new_topics(new) == _old_topics(old, new["segments"])
    assert all(link["segments"] for link in new["topicLinks"])
    # tables hold each topic and data source once, and only those a link names
    assert len({t["slug"] for t in new["topics"]}) == len(new["topics"])
    assert {link["topic"] for link in new["topicLinks"]} == set(range(len(new["topics"])))
    assert {link["dataSource"] for link in new["topicLinks"] if "dataSource" in link} == set(
        range(len(new["dataSources"]))
    )


@pytest.mark.parametrize("tref", SECTIONS)
def test_manuscripts(api, tref):
    old, new = _answers(api, tref)
    assert _new_manuscripts(new) == _old_manuscripts(old, new["segments"])
    assert {p["manuscript"] for p in new["manuscriptPages"]} == set(range(len(new["manuscripts"])))


@pytest.mark.parametrize("tref", SECTIONS)
def test_media(api, tref):
    old, new = _answers(api, tref)
    # the clips, their times and anchors; the recording's own fields only where the old answer's are right: when
    # every clip of the ref is of one recording (see the module docstring)
    one_recording = len(new["media"]) <= 1
    assert _new_media(new, one_recording) == _old_media(old, new["segments"], one_recording)
    assert {c["media"] for c in new["mediaClips"]} == set(range(len(new["media"])))


@pytest.mark.parametrize("tref", SECTIONS)
def test_guides(api, tref):
    old, new = _answers(api, tref)
    # the reader counts the guides of the segments shown: those anchored inside the ref
    expected = [(g["anchorRef"], _expanded(g, new["segments"])) for g in old["guides"]]
    assert [(g["anchorRef"], g["segments"]) for g in new["guides"]] == [e for e in expected if e[1]]


def test_the_spread_has_every_kind(api):
    """The comparisons above are not all of empty lists."""
    seen = {"topicLinks": 0, "manuscriptPages": 0, "mediaClips": 0, "guides": 0}
    for tref in SECTIONS:
        _old, new = _answers(api, tref)
        for key in seen:
            seen[key] += len(new[key])
    assert all(seen.values()), seen


def test_an_address_without_text_has_nothing(api):
    _old, new = _answers(api, "Rashi on Genesis 1:3")
    assert new["segments"] == []
    assert [new[k] for k in ("topicLinks", "manuscriptPages", "mediaClips", "guides")] == [[], [], [], []]


def test_only_the_fields_the_reader_reads(api):
    _old, new = _answers(api, "Genesis 1")
    assert set(new) == {
        "ref", "heRef", "book", "segments", "topics", "dataSources", "topicLinks", "manuscripts", "manuscriptPages",
        "media", "mediaClips", "guides",
    }  # fmt: skip
    assert set(new["topicLinks"][0]) <= {"topic", "dataSource", "pr", "anchorRef", "segments"}
    assert set(new["topics"][0]) <= {"slug", "title", "description"}
    assert set(new["manuscriptPages"][0]) == {
        "manuscript",
        "pageId",
        "image",
        "thumbnail",
        "anchorRef",
        "segments",
    }
    assert set(new["mediaClips"][0]) == {"media", "start", "end", "anchorRef", "segments"}


# ---- web pages -------------------------------------------------------------------------------------------------------

PAGE_FIELDS = ("url", "title", "description", "linkerHits", "domain", "siteName", "favicon", "authors", "articleSource")


def _old_pages(old, segments):
    return [
        {**{k: p.get(k) for k in PAGE_FIELDS}, "anchorRef": p["anchorRef"], "segments": _expanded(p, segments)}
        for p in old
    ]


def _new_pages(new):
    out = []
    for p in new["pages"]:
        site = new["sites"][p["site"]]
        page = {k: p.get(k) for k in PAGE_FIELDS}
        page.update(domain=site["domain"], siteName=site["name"], favicon=site["favicon"])
        page.update(anchorRef=p["anchorRef"], segments=p["segments"])
        out.append(page)
    return out


@functools.cache
def _web(api, tref):
    old_status, old = api.get(f"/api/related/{_url(tref)}/websites")
    new_status, new = api.get(f"/api/tm/related/{_url(tref)}/websites")
    assert old_status == 200, old
    assert isinstance(old, list), old
    assert new_status == 200, new
    return old, new


@pytest.mark.parametrize("tref", WEB_REFS)
def test_web_pages(api, tref):
    from sefaria.model import Ref

    old, new = _web(api, tref)
    oref = Ref(tref)
    assert new["ref"] == oref.normal()
    assert new["segments"] == [oref.normal()]
    assert new["total"] == len(old)
    assert new["offset"] == 0
    assert _new_pages(new) == _old_pages(old, new["segments"])
    assert all(p["segments"] for p in new["pages"])
    assert {p["site"] for p in new["pages"]} == set(range(len(new["sites"])))


def test_the_web_spread_has_pages(api):
    counts = {tref: _web(api, tref)[1]["total"] for tref in WEB_REFS}
    assert sum(1 for n in counts.values() if n) >= 8, counts


def test_web_pages_of_a_range_of_segments(api):
    """A range is answered as its segments together (the old endpoint, asked for a range, looks the range's own ref
    up among segment refs; reader-next asks it once per segment): every page of one of the segments once, anchored at
    one of its targets in the range and filed under the segments that target covers."""
    status, new = api.get("/api/tm/related/Genesis_1:1-3/websites")
    assert status == 200
    assert new["segments"] == ["Genesis 1:1", "Genesis 1:2", "Genesis 1:3"]
    singles = [{p["url"] for p in _web(api, tref)[0]} for tref in new["segments"]]
    assert {p["url"] for p in new["pages"]} == set().union(*singles)
    assert len(new["pages"]) == new["total"] == len({p["url"] for p in new["pages"]})
    for p in new["pages"]:
        assert p["segments"]
        assert all(p["url"] in singles[i] for i in p["segments"]), p
    assert any(len(p["segments"]) > 1 for p in new["pages"])


def test_web_pages_come_a_page_at_a_time(api):
    _old, whole = _web(api, "Genesis 1:1")
    assert whole["total"] > 7
    listed = []
    for offset in range(0, whole["total"], 5):
        status, part = api.get("/api/tm/related/Genesis_1:1/websites", offset=offset, limit=5)
        assert status == 200
        assert (part["total"], part["offset"], part["limit"]) == (whole["total"], offset, 5)
        assert {p["site"] for p in part["pages"]} == set(range(len(part["sites"])))
        listed += _new_pages(part)
    assert listed == _new_pages(whole)


# ---- errors ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/api/tm/related/{}", "/api/tm/related/{}/websites"])
def test_a_book_or_ref_that_does_not_exist_is_404(api, path):
    for tref in ("No Such Book 3", "Genesis 99", "Genesis 1:99:5"):
        status, body = api.get(path.format(_url(tref)))
        assert status == 404, (tref, body)
        assert body["code"] == "not_found"
        assert body["error"]


def test_web_pages_of_a_section_are_a_bad_request(api):
    for tref in ("Genesis 1", "Genesis", "Rashi on Genesis 1:1"):
        status, body = api.get(f"/api/tm/related/{_url(tref)}/websites")
        assert status == 400, (tref, body)
        assert body["code"] == "bad_request"


def test_a_bad_page_is_a_bad_request(api):
    status, body = api.get("/api/tm/related/Genesis_1:1/websites", limit="many")
    assert status == 400
    assert body["code"] == "bad_request"
