import re
import unicodedata
from dataclasses import dataclass, field

from sefaria.utils.hebrew import encode_hebrew_numeral


class ParseError(Exception):
    pass


@dataclass
class Section:
    title: str
    content: list[str]
    word_count: int


@dataclass
class Chapter:
    title: str
    sections: list[Section]
    content: list[str]
    word_count: int


@dataclass
class ParseResult:
    chapters: list[Chapter]
    total_words: int
    structure_depth: int
    warnings: list[str] = field(default_factory=list)


def parse_document(file_obj, file_type: str, declared_depth: int) -> ParseResult:
    if file_type == "docx":
        return _parse_docx(file_obj, declared_depth)
    if file_type == "pdf":
        raise ParseError("PDF upload is not yet supported. Please upload a .docx file.")
    raise ParseError(f"Unsupported file type: {file_type}")


# The characters Index._validate rejects in a title (":.-\\/"), plus the comma, which would make
# "Title, 1" ambiguous with a citation. Index also requires ASCII, and a hyphen in the primary English title.
FORBIDDEN_TITLE_CHARS = ["/", "\\", ".", ":", ",", "-"]


def validate_title_en(title_en: str) -> str:
    """The stripped title, or ParseError if Index would refuse to save a book with it."""
    stripped = (title_en or "").strip()
    if not stripped:
        raise ParseError("The English title cannot be empty.")
    for char in FORBIDDEN_TITLE_CHARS:
        if char in stripped:
            raise ParseError(f"The English title cannot contain '{char}'.")
    if not stripped.isascii():
        raise ParseError("The English title may contain only simple English characters.")
    return stripped


def build_schema(depth: int, title_en: str, title_he: str) -> dict:
    title_en = validate_title_en(title_en)

    if depth == 1:
        address_types = ["Integer"]
        section_names = ["Chapter"]
    else:
        address_types = ["Integer", "Integer"]
        section_names = ["Chapter", "Section"]

    return {
        "nodeType": "JaggedArrayNode",
        "depth": depth,
        "addressTypes": address_types,
        "sectionNames": section_names,
        "key": title_en,
        "titles": [
            {"text": title_en, "lang": "en", "primary": True},
            {"text": title_he, "lang": "he", "primary": True},
        ],
    }


def build_jagged_array(parse_result: ParseResult) -> list:
    if parse_result.structure_depth == 1:
        return ["<br>".join(ch.content) for ch in parse_result.chapters]
    return [["<br>".join(sec.content) for sec in ch.sections] for ch in parse_result.chapters]


# Key of the alt structure; the Index names it in default_struct so the reader uses it as the contents.
ALT_STRUCT_NAME = "Chapters"
CHAPTER_FALLBACK = ("Chapter", "פרק")
SECTION_FALLBACK = ("Section", "סעיף")
# Characters a node title cannot carry: Index forbids ":.-\\/", a comma splits an alt ref ("Title, Chapter"),
# and an underscore is read back as a space. The dashes (and the Hebrew maqaf) read as a range.
_TITLE_UNSAFE = re.compile(r"[-\u2010-\u2015\u2212\u05be/\\.:,_]")


def build_alt_structs(parse_result: ParseResult, title_en: str, is_hebrew: bool) -> dict:
    """The author's headings as a titled alt structure over the book's numbered text.

    Each chapter of a one-level book is an ArrayMapNode on "Title N"; in a two-level book a chapter
    is a titled node holding one ArrayMapNode per section, on "Title N:M". The refs resolve only once
    the book's Version exists."""
    chapter_titles = _level_titles([ch.title for ch in parse_result.chapters], CHAPTER_FALLBACK, is_hebrew)
    nodes = []
    for number, (chapter, titles) in enumerate(zip(parse_result.chapters, chapter_titles), start=1):
        chapter_ref = f"{title_en} {number}"
        if parse_result.structure_depth == 1:
            nodes.append(_array_map_node(titles, chapter_ref))
            continue
        section_titles = _level_titles([sec.title for sec in chapter.sections], SECTION_FALLBACK, is_hebrew)
        sections = [
            _array_map_node(section, f"{chapter_ref}:{index}") for index, section in enumerate(section_titles, start=1)
        ]
        nodes.append({"titles": titles, "nodes": sections})
    return {ALT_STRUCT_NAME: {"nodes": nodes}}


def _array_map_node(titles: list, ref: str) -> dict:
    return {"nodeType": "ArrayMapNode", "depth": 0, "wholeRef": ref, "refs": [], "titles": titles}


def _level_titles(headings: list[str], fallback: tuple[str, str], is_hebrew: bool) -> list[list[dict]]:
    """Primary English and Hebrew titles for the headings of one level, unique within the level.

    English: the heading in ASCII with unsafe punctuation replaced, or "Chapter N" when that is empty or the book
    is Hebrew. Hebrew: the heading of a Hebrew book, otherwise (or when empty) "פרק" and a Hebrew numeral."""
    en_word, he_word = fallback
    en = [("" if is_hebrew else english_alt_title(h)) or f"{en_word} {n}" for n, h in enumerate(headings, start=1)]
    he = [
        (_title_safe(h) if is_hebrew else "") or f"{he_word} {encode_hebrew_numeral(n, punctuation=False)}"
        for n, h in enumerate(headings, start=1)
    ]
    return [
        [{"text": en_title, "lang": "en", "primary": True}, {"text": he_title, "lang": "he", "primary": True}]
        for en_title, he_title in zip(_unique(en), _unique(he))
    ]


def english_alt_title(heading: str) -> str:
    """A heading as an Index node accepts a primary English title: ASCII, no unsafe punctuation, single spaces."""
    spaced = _TITLE_UNSAFE.sub(" ", unicodedata.normalize("NFKD", heading or ""))
    return " ".join(spaced.encode("ascii", "ignore").decode("ascii").split())


def _title_safe(heading: str) -> str:
    """The heading with each character a node title cannot carry turned into a space, spaces collapsed."""
    return " ".join(_TITLE_UNSAFE.sub(" ", heading or "").split())


def _unique(titles: list[str]) -> list[str]:
    """Titles with a numeric suffix on each repeat, so no two in the list are equal."""
    taken = set(titles)
    seen = set()
    result = []
    for title in titles:
        candidate = title
        suffix = 2
        while candidate in seen or (candidate != title and candidate in taken):
            candidate = f"{title} {suffix}"
            suffix += 1
        seen.add(candidate)
        result.append(candidate)
    return result


def _detect_heading_level(para, use_markdown_fallback: bool) -> int:
    """Return 2 for H2, 3 for H3, 0 otherwise.
    Uses Word style name if the document has real heading styles, otherwise
    falls back to Markdown-style prefixes. A document is either
    style-structured or markdown-structured, never both."""
    style_name = (para.style.name or "").lower()
    if style_name == "heading 2":
        return 2
    if style_name == "heading 3":
        return 3
    if use_markdown_fallback:
        # Markdown fallback — check ### before ## to avoid false positives
        text = para.text
        if text.startswith("### "):
            return 3
        if text.startswith("## "):
            return 2
    return 0


def _has_real_heading_styles(doc) -> bool:
    for para in doc.paragraphs:
        style_name = (para.style.name or "").lower()
        if style_name in ("heading 2", "heading 3"):
            return True
    return False


def _check_forbidden_content(doc) -> None:
    """Raise ParseError if tables, images, or footnotes are present."""
    if doc.tables:
        raise ParseError("Tables are not allowed in uploaded documents.")

    for rel in doc.part.rels.values():
        if "image" in rel.reltype.lower():
            raise ParseError("Images are not allowed in uploaded documents.")

    try:
        from docx.oxml.ns import qn

        refs = doc.element.body.findall(f".//{qn('w:footnoteReference')}")
        if refs:
            raise ParseError("Footnotes are not allowed in uploaded documents.")
    except ImportError:
        pass


def _make_section(title: str, paragraphs: list[str]) -> Section:
    word_count = sum(len(p.split()) for p in paragraphs)
    return Section(title=title, content=paragraphs, word_count=word_count)


def _make_chapter(title: str, paragraphs: list[str], sections: list[Section], depth: int) -> Chapter:
    if depth == 2:
        if paragraphs:
            raise ParseError(
                f"Chapter '{title}' has body text before its first section heading "
                "(Heading 3 style or ### prefix). Move this text into a section, or "
                "add a section heading before it."
            )
        word_count = sum(s.word_count for s in sections)
        return Chapter(title=title, sections=sections, content=[], word_count=word_count)
    word_count = sum(len(p.split()) for p in paragraphs)
    return Chapter(title=title, sections=[], content=paragraphs, word_count=word_count)


def _validate_chapters(chapters: list[Chapter], declared_depth: int, has_h3: bool) -> None:
    if len(chapters) == 0:
        raise ParseError(
            "No headings found. The document must contain at least 2 chapter headings (Heading 2 style or ## prefix)."
        )
    if len(chapters) < 2:
        raise ParseError("Only one chapter found. The document must contain at least 2 chapters.")
    for ch in chapters:
        if not ch.title.strip():
            raise ParseError("A chapter heading has an empty title.")
    titles = [ch.title for ch in chapters]
    if len(titles) != len(set(titles)):
        raise ParseError("Duplicate chapter titles found. All chapter titles must be unique.")
    if declared_depth == 2 and not has_h3:
        raise ParseError("Depth-2 structure declared but no section headings (Heading 3 / ### prefix) found.")
    for ch in chapters:
        if not ch.sections:
            continue
        section_titles = [s.title for s in ch.sections]
        if len(section_titles) != len(set(section_titles)):
            raise ParseError(
                f"Duplicate section titles found in chapter '{ch.title}'. "
                "All section titles within a chapter must be unique."
            )


class _DocxBuilder:
    """Accumulates chapters and sections while walking docx paragraphs."""

    def __init__(self, declared_depth: int):
        self.declared_depth = declared_depth
        self.chapters: list[Chapter] = []
        self.has_h3 = False
        self.chapter_title: str = None
        self.chapter_paragraphs: list[str] = []
        self.chapter_sections: list[Section] = []
        self.section_title: str = None
        self.section_paragraphs: list[str] = []

    def flush_section(self):
        if self.section_title is not None:
            self.chapter_sections.append(_make_section(self.section_title, self.section_paragraphs))
        self.section_title = None
        self.section_paragraphs = []

    def flush_chapter(self):
        if self.chapter_title is not None:
            self.flush_section()
            self.chapters.append(
                _make_chapter(
                    self.chapter_title,
                    self.chapter_paragraphs,
                    self.chapter_sections,
                    self.declared_depth,
                )
            )
        self.chapter_title = None
        self.chapter_paragraphs = []
        self.chapter_sections = []

    def add_chapter_heading(self, text: str):
        title = text[3:] if text.startswith("## ") else text
        self.flush_chapter()
        self.chapter_title = title

    def add_section_heading(self, text: str):
        if self.chapter_title is None:
            raise ParseError(
                f"Section heading '{text}' appears before any chapter heading. "
                "Add a chapter heading (Heading 2 style or ## prefix) first."
            )
        if self.declared_depth == 1:
            raise ParseError(
                f"Section heading '{text}' (Heading 3 style or ### prefix) found, "
                "but this book was declared as a single-level structure. Remove "
                "the section heading or re-upload as a two-level book."
            )
        self.has_h3 = True
        title = text[4:] if text.startswith("### ") else text
        self.flush_section()
        self.section_title = title

    def add_body(self, text: str):
        if not text.strip():
            return
        if self.chapter_title is None:
            raise ParseError(
                "Body text found before the first chapter heading. Add a chapter "
                "heading (Heading 2 style or ## prefix) before any body text."
            )
        if self.section_title is not None:
            self.section_paragraphs.append(text)
        else:
            self.chapter_paragraphs.append(text)


def _parse_docx(file_obj, declared_depth: int) -> ParseResult:
    from docx import Document as DocxDocument

    doc = DocxDocument(file_obj)
    _check_forbidden_content(doc)

    use_markdown_fallback = not _has_real_heading_styles(doc)
    builder = _DocxBuilder(declared_depth)

    for para in doc.paragraphs:
        level = _detect_heading_level(para, use_markdown_fallback)
        if level == 2:
            builder.add_chapter_heading(para.text)
        elif level == 3:
            builder.add_section_heading(para.text)
        else:
            builder.add_body(para.text)

    builder.flush_chapter()
    chapters = builder.chapters

    _validate_chapters(chapters, declared_depth, builder.has_h3)
    total_words = sum(ch.word_count for ch in chapters)
    return ParseResult(
        chapters=chapters,
        total_words=total_words,
        structure_depth=declared_depth,
    )
