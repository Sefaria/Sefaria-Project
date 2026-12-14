"""Shared helpers for the Jastrow abbreviation experiment (Ezra Brand's bekiut.com list)."""

import csv
import re
import unicodedata

APOSTROPHES = re.compile(r"[’‘ʼʻ`´]")


def match_key(text: str) -> str:
    """Loose key for matching an expansion to a term title: no accents, apostrophes unified, lowercase."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = APOSTROPHES.sub("'", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text.rstrip(".")


def linker_key(title: str) -> str:
    """
    The key the linker actually looks a title up by (match_template.normalize_title_key).
    Use it to decide whether a term "already has" a title: stored titles are NOT run through the text
    normalizer, so a stored "Ḥull." never matches input text, which the normalizer turns into "Hull.".
    """
    return (title or "").casefold()


def read_reviewed_rows(path: str) -> dict[str, list[str]]:
    """slug -> abbreviations, from rows of the mapping CSV marked include=y."""
    by_slug: dict[str, list[str]] = {}
    with open(path, newline="", encoding="utf-8") as fin:
        for row in csv.DictReader(fin):
            if row.get("include", "").strip().lower() not in ("y", "yes", "1"):
                continue
            slug = row.get("slug", "").strip()
            if not slug:
                raise ValueError(f"Row for {row['abbreviation']!r} is included but has no slug")
            by_slug.setdefault(slug, []).append(row["abbreviation"])
    return by_slug
