"""Checks an uploaded .docx before it is parsed.

Every archive check reads only the zip central directory (declared sizes), so a
zip bomb is rejected without being decompressed. The one entry that is read,
word/document.xml, is read in chunks under a byte cap."""

import zipfile

from sefaria.system.exceptions import InputError

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB, compressed upload
MAX_ZIP_ENTRIES = 500
MAX_TOTAL_UNCOMPRESSED_SIZE = 100 * 1024 * 1024  # 100 MB declared across all entries
MAX_COMPRESSION_RATIO = 100
MAX_ENTRY_BYTES = 50 * 1024 * 1024
DOCX_MAGIC = b"PK\x03\x04"
DOCUMENT_ENTRY = "word/document.xml"
READ_CHUNK_SIZE = 64 * 1024

INVALID_DOCX_MESSAGE = "File does not appear to be a valid .docx document"


class UploadValidationError(InputError):
    pass


def validate_docx_upload(uploaded_file) -> None:
    """Raise UploadValidationError unless uploaded_file looks like a safe .docx.

    Leaves the file positioned at its start."""
    if not uploaded_file:
        raise UploadValidationError("No file provided")
    _check_extension(uploaded_file.name)
    if uploaded_file.size > MAX_FILE_SIZE:
        raise UploadValidationError("File must be under 10MB")
    try:
        _check_magic(uploaded_file)
        _check_archive(uploaded_file)
    finally:
        uploaded_file.seek(0)


def _check_extension(name: str) -> None:
    if name.endswith(".docx"):
        return
    if name.endswith(".doc"):
        raise UploadValidationError("Only .docx files are supported. Please re-save your .doc file as .docx.")
    raise UploadValidationError("Only .docx files are supported")


def _check_magic(file_obj) -> None:
    file_obj.seek(0)
    if file_obj.read(len(DOCX_MAGIC)) != DOCX_MAGIC:
        raise UploadValidationError(INVALID_DOCX_MESSAGE)


def _check_archive(file_obj) -> None:
    file_obj.seek(0)
    try:
        with zipfile.ZipFile(file_obj) as archive:
            infos = archive.infolist()
            check_archive_entries(infos)
            read_entry(archive, DOCUMENT_ENTRY, max_bytes=MAX_ENTRY_BYTES)
    except zipfile.BadZipFile as e:
        raise UploadValidationError(INVALID_DOCX_MESSAGE) from e


def check_archive_entries(infos: list[zipfile.ZipInfo]) -> None:
    """Validate the central directory: entry count, required entry, declared
    total size and per-entry compression ratio. Nothing is decompressed."""
    if len(infos) > MAX_ZIP_ENTRIES:
        raise UploadValidationError(INVALID_DOCX_MESSAGE)
    if DOCUMENT_ENTRY not in {info.filename for info in infos}:
        raise UploadValidationError(INVALID_DOCX_MESSAGE)
    if sum(info.file_size for info in infos) > MAX_TOTAL_UNCOMPRESSED_SIZE:
        raise UploadValidationError(INVALID_DOCX_MESSAGE)
    for info in infos:
        if info.file_size > MAX_COMPRESSION_RATIO * max(info.compress_size, 1):
            raise UploadValidationError(INVALID_DOCX_MESSAGE)


def read_entry(archive: zipfile.ZipFile, name: str, max_bytes: int = MAX_ENTRY_BYTES) -> bytes:
    """Read one archive entry, stopping with UploadValidationError as soon as
    more than max_bytes come out, whatever its header declares."""
    chunks = []
    total = 0
    with archive.open(name) as entry:
        while chunk := entry.read(READ_CHUNK_SIZE):
            total += len(chunk)
            if total > max_bytes:
                raise UploadValidationError(INVALID_DOCX_MESSAGE)
            chunks.append(chunk)
    return b"".join(chunks)
