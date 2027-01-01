from unittest.mock import patch

from sefaria.model.media import Media, get_bundled_word_timings, get_media_for_ref


def make_media(source, url, clips):
    return Media(
        {
            "media_url": url,
            "source": source,
            "source_he": source + " he",
            "media_type": "Torah Reading",
            "license": source + " license",
            "source_site": source + ".org",
            "description": source,
            "description_he": source,
            "ref": clips,
        }
    )


def clip(ref, start, end, **extra):
    return {"sefaria_ref": ref, "start_time": start, "end_time": end, **extra}


def get_media(tref, records):
    with patch("sefaria.model.media.MediaSet", return_value=records):
        return get_media_for_ref(tref)


def test_each_clip_keeps_its_own_recording():
    records = [
        make_media("A", "a.mp3", [clip("Genesis 1:1", 0, 5), clip("Genesis 1:2", 5, 9)]),
        make_media("B", "b.mp3", [clip("Genesis 1:1", 1, 7)]),
    ]
    results = get_media("Genesis 1:1", records)
    assert [(r["source"], r["media_url"], r["license"], r["start_time"]) for r in results] == [
        ("A", "a.mp3", "A license", 0),
        ("B", "b.mp3", "B license", 1),
    ]


def test_word_timings_are_sent_only_where_there_are_any():
    words = [[0, 2], [2, 5]]
    records = [make_media("A", "a.mp3", [clip("Genesis 1:1", 0, 5, words=words), clip("Genesis 1:2", 5, 9)])]
    first, second = get_media("Genesis 1", records)
    assert first["words"] == words
    assert "words" not in second


def test_bundled_word_timings_fill_in_for_a_record_without_any():
    (source, url), timings = next(iter(get_bundled_word_timings().items()))
    own = [[0, 2], [2, 5]]
    clips = [clip("Genesis 1:1", 0, 5), clip("Genesis 1:2", 5, 9, words=own), clip("Genesis 2:1", 9, 12)]
    first, second = get_media("Genesis 1", [make_media(source, url, clips[:2])])
    assert first["words"] == timings["Genesis 1:1"]
    assert second["words"] == own
    (outside,) = get_media("Genesis 2:1", [make_media(source, url, clips[2:])])
    assert "words" not in outside
    (other,) = get_media("Genesis 1:1", [make_media(source, "other.mp3", clips[:1])])
    assert "words" not in other


def test_normalize_handles_a_list_of_clips():
    media = make_media("A", "a.mp3", [clip("Gen. 1:1", 0, 5)])
    media._normalize()
    assert media.ref[0]["sefaria_ref"] == "Genesis 1:1"
