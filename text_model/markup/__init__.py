"""Split Sefaria segment HTML into plain text plus stand-off markup rows and rebuild it byte for byte."""

from .model import EditionRules, Flag, FootnoteRow, MarkerRow, ParsedString, StyleRow
from .parser import dh_pair, parse
from .renderer import render

__all__ = [
    "EditionRules",
    "Flag",
    "FootnoteRow",
    "MarkerRow",
    "ParsedString",
    "StyleRow",
    "dh_pair",
    "parse",
    "render",
]
