import pytest
from ne_span import NEDoc, NESpan, RefPartType

from sefaria.model.linker.raw_ref_cleaner import HebrewRawRefCleaner
from sefaria.model.linker.ref_part import RawRef, RawRefPart


def make_raw_ref(text: str, parts: list[tuple[str, str]]) -> RawRef:
    span_doc = NEDoc(text)
    pos, raw_parts = 0, []
    for part_text, part_type in parts:
        start = text.index(part_text, pos)
        raw_parts.append(RawRefPart(RefPartType[part_type], NESpan(span_doc, start, start + len(part_text), part_type)))
        pos = start + len(part_text)
    return RawRef(NESpan(NEDoc(text), 0, len(text)), "he", raw_parts)


@pytest.mark.parametrize(
    "text,parts",
    [
        ("ראשונים", [("ראשונים", "NAMED")]),
        ("ואחרונים", [("ואחרונים", "NAMED")]),
        ("ראשונים הנ\"ל", [("ראשונים", "NAMED"), ("הנ\"ל", "NUMBERED")]),
        ("ראשונים דלהלן", [("ראשונים דלהלן", "NAMED")]),
        ("ושא\"ר שם", [("ושא\"ר", "NAMED"), ("שם", "IBID")]),
        ("שי\"ס", [("שי\"ס", "NAMED")]),
        ("בד'", [("בד'", "NAMED")]),
        ("דעה א", [("דעה", "NAMED"), ("א", "NUMBERED")]),
        ("בכת\"י מינכן", [("בכת\"י מינכן", "NAMED")]),
        (",", []),
    ],
)
def test_dropped(text, parts):
    assert HebrewRawRefCleaner().clean_one(make_raw_ref(text, parts)) is None


@pytest.mark.parametrize(
    "text,parts,expected_text,expected_parts",
    [
        (
            "בד' הרמב\"ם מזוזה פ\"ה ה\"א",
            [("בד'", "NAMED"), ("הרמב\"ם", "NAMED"), ("מזוזה", "NAMED"), ("פ\"ה", "NUMBERED"), ("ה\"א", "NUMBERED")],
            "הרמב\"ם מזוזה פ\"ה ה\"א",
            ["הרמב\"ם", "מזוזה", "פ\"ה", "ה\"א"],
        ),
        (
            "בד' הרמב\"ם שם",
            [("בד' הרמב\"ם", "NAMED"), ("שם", "IBID")],
            "הרמב\"ם שם",
            ["הרמב\"ם", "שם"],
        ),
        ("ברייתא שם", [("ברייתא", "NAMED"), ("שם", "IBID")], "שם", ["שם"]),
        (
            "ברייתא מנחות כא ב",
            [("ברייתא מנחות", "NAMED"), ("כא", "NUMBERED"), ("ב", "NUMBERED")],
            "מנחות כא ב",
            ["מנחות", "כא", "ב"],
        ),
        (
            "ב\"ח סוס\"י יב",
            [("ב\"ח", "NAMED"), ("סוס\"י", "NAMED"), ("יב", "NUMBERED")],
            "ב\"ח סוס\"י יב",
            ["ב\"ח", "סוס\"י יב"],
        ),
    ],
)
def test_cleaned(text, parts, expected_text, expected_parts):
    cleaned = HebrewRawRefCleaner().clean_one(make_raw_ref(text, parts))
    assert cleaned.text == expected_text
    assert [p.text for p in cleaned.raw_ref_parts] == expected_parts


@pytest.mark.parametrize(
    "text,parts",
    [
        ("ברייתא דמלאכת המשכן פ\"י", [("ברייתא דמלאכת המשכן", "NAMED"), ("פ\"י", "NUMBERED")]),
        ("דעת זקנים שמות א א", [("דעת זקנים", "NAMED"), ("שמות", "NAMED"), ("א", "NUMBERED"), ("א", "NUMBERED")]),
        ("דברי חיים סי' ב", [("דברי חיים", "NAMED"), ("סי' ב", "NUMBERED")]),
        ("בד' פהמ\"ש שם", [("בד'", "NAMED"), ("שם", "IBID")]),  # NER skipped פהמ"ש: leave alone
        ("רש\"י ברכות לא א", [("רש\"י", "NAMED"), ("ברכות", "NAMED"), ("לא", "NUMBERED"), ("א", "NUMBERED")]),
    ],
)
def test_untouched(text, parts):
    raw_ref = make_raw_ref(text, parts)
    assert HebrewRawRefCleaner().clean_one(raw_ref) is raw_ref
