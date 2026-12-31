"""Sets of markup the census of the local dump has seen. Anything outside them is flagged (never silently accepted).

Tags and attributes are the sanitiser allow-list (sefaria/constants/model.py). The class sets come from
docs/text-data-model/reports/style_tail.md.
"""

KNOWN_TAGS = frozenset({"i", "b", "br", "u", "strong", "em", "big", "small", "img", "sup", "sub", "span", "a"})

KNOWN_ATTRIBUTES = {
    "sup": frozenset({"class"}),
    "span": frozenset({"class", "dir"}),
    "i": frozenset({"data-overlay", "data-value", "data-commentator", "data-order", "class", "data-label", "dir"}),
    "img": frozenset({"src", "alt", "class"}),
    "a": frozenset({"dir", "class", "href", "data-ref", "data-ven", "data-vhe", "data-scroll-link"}),
}

# class tokens that occur in the data (a multi-token class is checked token by token)
KNOWN_CLASS_TOKENS = frozenset(
    {
        "poetry",
        "indentAll",
        "indentAllDouble",
        "font1",
        "instruction",
        "it-text",
        "mediumGrey",
        "mam-spi-samekh",
        "mam-spi-pe",
        "mam-spi-invnun",
        "mam-kq-q",
        "mam-kq-k",
        "mam-kq",
        "mam-kq-trivial",
        "mam-implicit-maqaf",
        "H",
        "R",
        "N",
        "grey",
        "rtl",
        "ltr",
        "underline",
        "ref-link-color-1",
        "ref-link-color-2",
        "ref-link-color-3",
        "gemarra-regular",
        "info-text",
        "image-in-text",
        "refLink",
        "footnote",
        "footnote-marker",
        "endFootnote",
    }
)

# entities seen in the data (anything else that html.unescape knows is still decoded, but flagged)
KNOWN_ENTITIES = frozenset({"&amp;", "&lt;", "&gt;", "&nbsp;", "&thinsp;", "&lrm;", "&#x003E;"})

STYLE_NAMES = (
    "bold",
    "italic",
    "small",
    "big",
    "underline",
    "superscript",
    "subscript",
    "line_break",
    "image",
    "direction",
    "poetry_indent",
    "poetry_indent_double",
    "it_text",
    "instruction",
    "css_class",
    "raw_run",
)
MARKER_KINDS = ("commentator", "page_break", "citation")

# library default dibbur hamatchil separator pair (complete-model.md 4.2)
DEFAULT_DH_CLOSE = "."
DEFAULT_DH_SEPARATOR = " "
