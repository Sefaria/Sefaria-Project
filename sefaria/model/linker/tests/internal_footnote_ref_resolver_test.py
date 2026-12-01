"""
Unit tests for InternalFootnoteRefResolver parsing logic. No DB: entry lookup, footnote maps and Ref creation are faked.
"""
import pytest

from sefaria.model.linker.internal_footnote_ref_resolver import (
    InternalFootnoteRefResolver,
    _choose_occurrence,
    build_footnote_maps,
    _cross_entry_context,
)

BOOK = "Encyclopedia Talmudit"


class FakeRef:
    def __init__(self, tref, sections=None):
        self._tref = tref
        self.sections = sections or []

    def normal(self):
        return self._tref


# entry -> {footnote number: [segments]}
FN_MAPS = {
    f"{BOOK}, אבות נזיקין": {n: [1 + n // 10] for n in range(1, 70)},
    f"{BOOK}, גזל": {n: [1 + n // 20] for n in range(1, 500)},
    f"{BOOK}, בית המקדש": {n: [1 + n // 20] for n in range(1, 500)},
    f"{BOOK}, ארץ ישראל": {331: [54, 148], 344: [57, 147]},
}


class FakeResolver(InternalFootnoteRefResolver):
    def __init__(self, current_entry=f"{BOOK}, אבות נזיקין"):
        super().__init__("he")
        self.current_entry = current_entry

    def _entry_ref(self, book_context_ref):
        return FakeRef(self.current_entry)

    def _lookup_entry(self, book_context_ref, entry_name, nums):
        tref = f"{BOOK}, {entry_name.replace('*', '').strip()}"
        if tref in FN_MAPS and all(n in FN_MAPS[tref] for n in nums):
            return FakeRef(tref)
        return None

    @staticmethod
    def _footnote_map(entry_tref):
        local = FN_MAPS.get(entry_tref, {})
        return local, {n: (occ[0] if len(occ) == 1 else None) for n, occ in local.items()}

    @staticmethod
    def _make_ref(tref):
        return tref


def fn(n, body):
    return f'<sup class="footnote-marker">{n}</sup><i class="footnote">{body}</i>'


def resolve(text, span, seg=6, resolver=None):
    """`span` is the NER span text; it must occur once in `text`"""
    resolver = resolver or FakeResolver()
    start = text.index(span)
    fn_start = text.rfind('<sup class="footnote-marker">', 0, start)
    fn_range = None
    if fn_start != -1 and text.find("</i>", fn_start) > start:
        fn_range = (fn_start, text.find("</i>", fn_start) + 4)
    return resolver.resolve(text, (start, start + len(span)), fn_range, FakeRef(f"{BOOK}, אבות נזיקין {seg}", [seg]))


@pytest.mark.parametrize(
    "text, span, expected",
    [
        # same entry
        ("גוף" + fn(43, "להסוברים שמוסר ומפגל מדרבנן, אינם אבות, עי' ציון 40."), "ציון 40", "אבות נזיקין 5"),
        ("גוף" + fn(43, "עי' לעיל ציון 12."), "לעיל ציון 12", "אבות נזיקין 2"),
        ("גוף" + fn(43, "עי' ראשונים שבציון 25."), "ראשונים שבציון 25", "אבות נזיקין 3"),
        ("גוף" + fn(43, "ועי' ציונים 3-25."), "ציונים 3-25", "אבות נזיקין 1-3"),
        ("גוף" + fn(43, "ועי' ציון 9"), "ציון 9", "אבות נזיקין 1"),
        ("גוף" + fn(43, "ועי' ציון 90."), "ציון 9", None),  # NER cut "90" -> no note 90 in this entry
        ("גוף" + fn(43, "ועי' ציון הבא."), "ציון הבא", "אבות נזיקין 5"),
        ("גוף" + fn(43, "ועי' ציון הקודם."), "ציון הקודם", "אבות נזיקין 5"),
        ("גוף" + fn(43, "עי' לעיל: גדרה, ושם ציון 24."), "ושם ציון 24", "אבות נזיקין 3"),
        ("גוף" + fn(43, "ראשונים הנ\"ל בציון 18."), "ראשונים הנ\"ל בציון 18", "אבות נזיקין 2"),
        # cross entry
        ("גוף" + fn(43, "וע\"ע גזל ציון 245."), "ציון 245", "גזל 13"),
        ("גוף" + fn(43, "וע' גזל ציון 245."), "גזל ציון 245", "גזל 13"),
        ("גוף" + fn(43, "ע\"ע גזל, בפרק המותרים, עמ' תפו ציון 426 וציון 427."), "וציון 427", "גזל 22"),
        ("גוף" + fn(43, "וע\"ע בית המקדש: מוראו, ציון 370."), "מוראו, ציון 370", "בית המקדש 19"),
        ("גוף" + fn(43, "וע\"ע גזל, כרך ו, ועי\"ש ציון 106."), "ועי\"ש ציון 106", "גזל 6"),
        ("וזה ע\"ע גזל*" + fn(43, "ציון 245."), "ציון 245", "גזל 13"),
        # not resolvable -> None
        ("גוף" + fn(43, "וע\"ע הנ\"ל ציון 39."), "ציון 39", None),
        ("גוף" + fn(43, "ועי' ציון הנ\"ל."), "ציון הנ\"ל", None),
        ("גוף" + fn(43, "מאירי שם, ושם ציון 7."), "ושם ציון 7", None),
        ("גוף" + fn(43, "וע\"ע לא קיים ציון 7."), "ציון 7", None),
        ("גוף" + fn(43, "ע\"ע, ובאורי הגר\"א שם, ועי' ציון 17."), "ציון 17", "אבות נזיקין 2"),
        ("גוף" + fn(43, "ועי' הירושלמי הנ\"ל ושבציונים 17."), "ושבציונים 17", "אבות נזיקין 2"),
        ("גוף" + fn(43, "עי' ציון 13. וע\"ש ציון 17."), "ציון 17", "אבות נזיקין 2"),
        ("גוף" + fn(43, "עי' רמב\"ם פ\"ה ה\"ב, וע\"ש ציון 17."), "ציון 17", None),
        ("גוף" + fn(43, "ראה ע\"ע, ציון 15."), "ציון 15", None),  # bare ע"ע = the starred entry: unknown here
        ("גוף" + fn(43, "וע\"ע טרפה (אדם) ציונים 7, 9."), "ציונים 7, 9", None),  # other entry (not in fake map)
        ("גוף" + fn(43, "וע\"ע כל העומד ל... ציון 7."), "ציון 7", None),
        ("גוף" + fn(43, "משנ\"ב ובשער הציון ס\"ק ג."), "ובשער הציון ס\"ק ג", None),
        ("גוף" + fn(43, "שו\"ת בנין ציון סי' ח."), "שו\"ת בנין ציון סי' ח", None),
    ],
)
def test_resolve(text, span, expected):
    out = resolve(text, span)
    assert out == (f"{BOOK}, {expected}" if expected else None)


def test_restarted_numbering_uses_direction_and_nearest_segment():
    r = FakeResolver(f"{BOOK}, ארץ ישראל")
    text = "גוף" + fn(400, "ועי' לעיל ציון 331.")
    assert resolve(text, "לעיל ציון 331", seg=148, resolver=r) == f"{BOOK}, ארץ ישראל 148"
    assert resolve(text, "לעיל ציון 331", seg=57, resolver=r) == f"{BOOK}, ארץ ישראל 54"


def test_choose_occurrence():
    assert _choose_occurrence([5], None, None) == 5
    assert _choose_occurrence([5, 50], None, None) is None
    assert _choose_occurrence([5, 50], 40, None) == 50
    assert _choose_occurrence([5, 50], 40, "back") == 5


def test_cross_entry_context():
    assert _cross_entry_context("וע\"ע גזל, כרך ו, ") == "גזל"
    assert _cross_entry_context("וע\"ע גזל. ועי' ") is None
    assert _cross_entry_context("וע\"ע גזל. ", allow_sentence_end=True) == "גזל"
    assert _cross_entry_context("רמב\"ם פ\"ה ה\"ב, ") is None
    assert _cross_entry_context("וע\"ע טרפה (אדם) ") == "טרפה (אדם)"
    assert _cross_entry_context("ראה ע\"ע, ") == ""
    assert _cross_entry_context("וע\"ע כל העומד ל... ") == "כל העומד ל"


def test_build_footnote_maps_thousands_and_restarts():
    markers = [(998, 1), (999, 1), (1000, 2), (1, 2), (2, 3), (999, 4), (2000, 4), (1, 5), (1, 6)]
    local_map, real_map = build_footnote_maps(markers)
    assert local_map[1] == [2, 5]  # in-entry citations use the mod-1000 number: all occurrences
    assert local_map[1000] == [2]
    assert real_map[1000] == 2
    assert real_map[1001] == 2  # other entries cite the real number
    assert real_map[1002] == 3
    assert real_map[2000] == 4
    assert real_map[2001] == 5
    local_map, real_map = build_footnote_maps([(1, 1), (2, 1), (453, 5), (1, 9), (2, 9)])
    assert local_map[1] == [1, 9]
    assert real_map[1] is None and real_map[453] == 5
