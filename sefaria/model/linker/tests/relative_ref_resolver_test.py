import pytest

from sefaria.model.linker import relative_ref_resolver as rrr


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("לעיל", True),
        ("להלן.", True),
        ("ולעיל", True),
        ("דלהלן", True),
        ("לעיל:", True),
        ("בפרקים הבאים", True),
        ("לעיל ולהלן", True),
        ('הנ"ל', False),  # "ע"ע הנ"ל" points at an entry
        ("בציון הקודם", False),  # points at a footnote
        ('ע"ז', False),
        ("יד רמה", False),
    ],
)
def test_is_unresolvable_relative(text, expected):
    class FakeRawRef:
        pass

    raw_ref = FakeRawRef()
    raw_ref.text = text
    assert rrr.is_unresolvable_relative(raw_ref) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("לעיל", True),
        ('הנ"ל', True),
        ("בציון הקודם", True),
        ('ע"ז', False),
        ("יד רמה", False),
        ('וק"נ', False),
    ],
)
def test_is_relative_expression(text, expected):
    assert rrr.is_relative_expression(text) == expected


def test_clean_heading():
    assert rrr._clean_heading("א. גדרו ועונשו.") == "גדרו ועונשו"
    assert rrr._clean_heading("בשבת (2)") == "בשבת"


def test_match_at_skips_nikkud():
    text = "עי' לעיל: אִסּור עשה, ועוד"
    start = text.index("א")
    end = rrr._match_at(text, start, "אסור עשה")
    assert end is not None and text[end] == ","
    assert rrr._match_at(text, start, "אסור לאו") is None
