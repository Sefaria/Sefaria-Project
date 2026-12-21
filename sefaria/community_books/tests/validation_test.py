import zipfile
from io import BytesIO
from unittest import mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from docx import Document as DocxDocument

from sefaria.community_books import validation
from sefaria.community_books.validation import (
    DOCUMENT_ENTRY,
    INVALID_DOCX_MESSAGE,
    MAX_COMPRESSION_RATIO,
    MAX_TOTAL_UNCOMPRESSED_SIZE,
    MAX_ZIP_ENTRIES,
    UploadValidationError,
    check_archive_entries,
    read_entry,
    validate_docx_upload,
)
from sefaria.system.exceptions import InputError


def _zip_bytes(entries, compression=zipfile.ZIP_DEFLATED):
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=compression) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buf.getvalue()


def _upload(content, name="book.docx"):
    return SimpleUploadedFile(name, content, content_type="application/octet-stream")


def _real_docx_bytes():
    doc = DocxDocument()
    doc.add_paragraph("Chapter One", style="Heading 2")
    doc.add_paragraph("Body text.")
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _info(name, file_size, compress_size):
    info = zipfile.ZipInfo(name)
    info.file_size = file_size
    info.compress_size = compress_size
    return info


class _UnreadableUpload:
    """An upload whose content must never be touched."""

    def __init__(self, name, size):
        self.name = name
        self.size = size
        self.read = mock.Mock(side_effect=AssertionError("content was read"))
        self.seek = mock.Mock(side_effect=AssertionError("content was sought"))


class TestUploadValidationErrorType:
    def test_is_an_input_error(self):
        assert issubclass(UploadValidationError, InputError)


class TestPresenceAndExtension:
    def test_missing_file_rejected(self):
        with pytest.raises(UploadValidationError, match="No file provided"):
            validate_docx_upload(None)

    def test_doc_extension_rejected_with_resave_hint(self):
        with pytest.raises(UploadValidationError, match="re-save your .doc file as .docx"):
            validate_docx_upload(_upload(_real_docx_bytes(), name="book.doc"))

    def test_other_extension_rejected(self):
        with pytest.raises(UploadValidationError, match=r"^Only .docx files are supported$"):
            validate_docx_upload(_upload(_real_docx_bytes(), name="book.pdf"))

    def test_extension_checked_before_content_is_read(self):
        upload = _UnreadableUpload("book.txt", size=10)
        with pytest.raises(UploadValidationError, match="Only .docx"):
            validate_docx_upload(upload)
        upload.read.assert_not_called()


class TestSize:
    def test_size_over_limit_rejected_before_reading(self):
        upload = _UnreadableUpload("book.docx", size=validation.MAX_FILE_SIZE + 1)
        with pytest.raises(UploadValidationError, match="under 10MB"):
            validate_docx_upload(upload)
        upload.read.assert_not_called()

    def test_size_at_limit_is_not_rejected_for_size(self):
        content = _real_docx_bytes()
        with mock.patch.object(validation, "MAX_FILE_SIZE", len(content)):
            validate_docx_upload(_upload(content))

    def test_declared_total_uncompressed_size_over_cap_rejected(self):
        infos = [
            _info(DOCUMENT_ENTRY, MAX_TOTAL_UNCOMPRESSED_SIZE // 2, MAX_TOTAL_UNCOMPRESSED_SIZE // 4),
            _info("word/other.xml", MAX_TOTAL_UNCOMPRESSED_SIZE // 2 + 1, MAX_TOTAL_UNCOMPRESSED_SIZE // 4),
        ]
        with pytest.raises(UploadValidationError, match=INVALID_DOCX_MESSAGE):
            check_archive_entries(infos)

    def test_declared_total_uncompressed_size_at_cap_allowed(self):
        infos = [
            _info(DOCUMENT_ENTRY, MAX_TOTAL_UNCOMPRESSED_SIZE // 2, MAX_TOTAL_UNCOMPRESSED_SIZE // 4),
            _info("word/other.xml", MAX_TOTAL_UNCOMPRESSED_SIZE // 2, MAX_TOTAL_UNCOMPRESSED_SIZE // 4),
        ]
        assert check_archive_entries(infos) is None


class TestMagic:
    def test_magic_mismatch_rejected(self):
        with pytest.raises(UploadValidationError, match=INVALID_DOCX_MESSAGE):
            validate_docx_upload(_upload(b"%PDF-1.7 not a zip"))

    def test_magic_ok_but_not_a_zip_rejected(self):
        with pytest.raises(UploadValidationError, match=INVALID_DOCX_MESSAGE):
            validate_docx_upload(_upload(b"PK\x03\x04fake docx bytes"))


class TestEntries:
    def test_missing_document_entry_rejected(self):
        content = _zip_bytes({"not_a_docx_part.txt": "hello"})
        with pytest.raises(UploadValidationError, match=INVALID_DOCX_MESSAGE):
            validate_docx_upload(_upload(content))

    def test_entries_over_limit_rejected(self):
        entries = {DOCUMENT_ENTRY: "<w:document/>"}
        entries.update({f"extra/{i}.xml": "x" for i in range(MAX_ZIP_ENTRIES)})
        with pytest.raises(UploadValidationError, match=INVALID_DOCX_MESSAGE):
            validate_docx_upload(_upload(_zip_bytes(entries)))

    def test_entries_at_limit_allowed(self):
        entries = {DOCUMENT_ENTRY: "<w:document/>"}
        entries.update({f"extra/{i}.xml": "x" for i in range(MAX_ZIP_ENTRIES - 1)})
        upload = _upload(_zip_bytes(entries))
        validate_docx_upload(upload)
        assert upload.tell() == 0


class TestCompressionRatio:
    def test_ratio_over_cap_rejected(self):
        infos = [_info(DOCUMENT_ENTRY, MAX_COMPRESSION_RATIO * 1000 + 1, 1000)]
        with pytest.raises(UploadValidationError, match=INVALID_DOCX_MESSAGE):
            check_archive_entries(infos)

    def test_ratio_at_cap_allowed(self):
        infos = [_info(DOCUMENT_ENTRY, MAX_COMPRESSION_RATIO * 1000, 1000)]
        assert check_archive_entries(infos) is None

    def test_ratio_with_zero_compressed_size_uses_one_byte(self):
        infos = [_info(DOCUMENT_ENTRY, MAX_COMPRESSION_RATIO + 1, 0)]
        with pytest.raises(UploadValidationError, match=INVALID_DOCX_MESSAGE):
            check_archive_entries(infos)

    def test_zip_bomb_rejected_without_decompressing(self):
        bomb = _zip_bytes({DOCUMENT_ENTRY: b"\0" * (20 * 1024 * 1024)})
        with (
            mock.patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("entry was decompressed")) as opened,
            pytest.raises(UploadValidationError, match=INVALID_DOCX_MESSAGE),
        ):
            validate_docx_upload(_upload(bomb))
        opened.assert_not_called()


class TestReadEntry:
    def test_reads_entry_under_cap(self):
        archive = zipfile.ZipFile(BytesIO(_zip_bytes({"a.xml": b"x" * 100})))
        assert read_entry(archive, "a.xml", max_bytes=100) == b"x" * 100

    def test_read_stops_at_byte_cap(self):
        archive = zipfile.ZipFile(BytesIO(_zip_bytes({"a.xml": b"x" * 1000})))
        with pytest.raises(UploadValidationError, match=INVALID_DOCX_MESSAGE):
            read_entry(archive, "a.xml", max_bytes=100)

    def test_oversized_document_entry_rejected_on_upload(self):
        content = _zip_bytes({DOCUMENT_ENTRY: b"x" * 2000}, compression=zipfile.ZIP_STORED)
        with (
            mock.patch.object(validation, "MAX_ENTRY_BYTES", 1000),
            pytest.raises(UploadValidationError, match=INVALID_DOCX_MESSAGE),
        ):
            validate_docx_upload(_upload(content))


class TestValidDocx:
    def test_real_docx_passes_and_is_rewound(self):
        upload = _upload(_real_docx_bytes())
        upload.read(10)
        validate_docx_upload(upload)
        assert upload.tell() == 0
