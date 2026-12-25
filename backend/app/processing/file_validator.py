"""Checks on uploaded bytes. The extension must be allowed and must match the content."""

import io
import re
import threading
import zipfile

import pymupdf

MIME_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv",
}
# PyMuPDF is not thread-safe, and requests run on several threads.
PYMUPDF_LOCK = threading.Lock()
# Control characters that never appear in a text file.
_BINARY_BYTES = re.compile(rb"[\x00-\x08\x0e-\x1f]")


def content_matches(extension: str, content: bytes) -> bool:
    match extension:
        case "pdf":
            # Some generators put a few bytes before the header, and readers accept that.
            return b"%PDF-" in content[:1024]
        case "jpg" | "jpeg":
            return content.startswith(b"\xff\xd8\xff")
        case "png":
            return content.startswith(b"\x89PNG\r\n\x1a\n")
        case "xlsx":
            return _is_xlsx(content)
        case "csv":
            return not _BINARY_BYTES.search(content)
    return False


def _is_xlsx(content: bytes) -> bool:
    # Only the archive's index is read. Nothing is unpacked.
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            return "xl/workbook.xml" in archive.namelist()
    except (zipfile.BadZipFile, ValueError, NotImplementedError):
        return False


def count_pdf_pages(content: bytes) -> int | None:
    """Return None for a damaged or password-protected PDF. Extraction reports those later."""
    try:
        with PYMUPDF_LOCK, pymupdf.open(stream=content, filetype="pdf") as pdf:
            return None if pdf.needs_pass else pdf.page_count or None
    except (RuntimeError, ValueError):
        return None
