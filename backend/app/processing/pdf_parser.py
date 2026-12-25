"""Turns a PDF or an image into text, page by page. The stored file is only read."""

from dataclasses import dataclass
from pathlib import Path

import pymupdf

from app.processing import ocr_adapter
from app.processing.file_validator import PYMUPDF_LOCK

READABLE_EXTENSIONS = {"pdf", "jpg", "jpeg", "png"}
MAX_PAGES = 20
MAX_CHARACTERS = 60_000
# A page with less text than this and a picture on it is treated as a scan.
MIN_CHARACTERS = 20


@dataclass(frozen=True)
class PageText:
    number: int
    text: str
    method: str  # "pdf_text" or "ocr"
    # The same words in the file's own order, which keeps a wrapped table cell in one piece.
    # Only used to check that a value is really in the document.
    original_order: str = ""


class UnreadableDocumentError(Exception):
    """The message is safe to show to the user."""

    def __init__(self, status: str, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def read_pages(
    content: bytes, extension: str, tessdata_dir: Path | None
) -> tuple[list[PageText], list[int]]:
    """Return the pages that have text, and the numbers of the pages that could not be read."""
    pages, unread = [], []
    try:
        with PYMUPDF_LOCK:
            document = pymupdf.open(stream=content, filetype=extension)
        try:
            if document.needs_pass:
                raise UnreadableDocumentError(
                    "failed",
                    "PASSWORD_PROTECTED",
                    "The PDF is password-protected. Upload a copy without a password.",
                )
            if document.page_count > MAX_PAGES:
                raise _too_long()
            for index in range(document.page_count):
                # Released between pages, so an upload does not wait for a whole scan.
                with PYMUPDF_LOCK:
                    page = _read_page(document[index], tessdata_dir)
                if page is None:
                    unread.append(index + 1)
                elif page.text.strip():
                    pages.append(page)
        finally:
            with PYMUPDF_LOCK:
                document.close()
    # PyMuPDF raises its own library errors as well as these two.
    except (RuntimeError, ValueError, pymupdf.mupdf.FzErrorBase):
        raise UnreadableDocumentError(
            "failed",
            "DOCUMENT_UNREADABLE",
            "The file is damaged and could not be read. Upload it again.",
        ) from None

    if not pages:
        raise _no_text(ocr_missing=bool(unread) and not ocr_adapter.is_available(tessdata_dir))
    if sum(len(page.text) for page in pages) > MAX_CHARACTERS:
        raise _too_long()
    return pages, unread


def _read_page(page: pymupdf.Page, tessdata_dir: Path | None) -> PageText | None:
    """Return None for a scanned page whose text could not be recognised."""
    number = page.number + 1
    # Sorted by position, so that a table row stays on one line.
    text = page.get_text(sort=True)
    is_scan = len(text.strip()) < MIN_CHARACTERS and (page.get_image_info() or page.get_drawings())
    if not is_scan:
        return PageText(number, text, "pdf_text", page.get_text())
    if not ocr_adapter.is_available(tessdata_dir):
        return None
    text = ocr_adapter.read_text(page, tessdata_dir)
    return PageText(number, text, "ocr") if text.strip() else None


def _too_long() -> UnreadableDocumentError:
    return UnreadableDocumentError(
        "failed",
        "DOCUMENT_TOO_LONG",
        f"The document is too long to extract. The limit is {MAX_PAGES} pages.",
    )


def _no_text(ocr_missing: bool) -> UnreadableDocumentError:
    if ocr_missing:
        message = "This is a scan or photo, and reading scans is not set up on the server yet."
    else:
        message = "No text could be read from the file. Upload a clearer copy."
    return UnreadableDocumentError("ocr_failed", "OCR_FAILED", message)
