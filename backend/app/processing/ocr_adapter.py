"""Text recognition for scans, with the Tesseract engine built into PyMuPDF.

Only the language file (eng.traineddata) is needed. Tesseract itself is not installed.
"""

from pathlib import Path

import pymupdf

LANGUAGE = "eng"
DPI = 300


def is_available(tessdata_dir: Path | None) -> bool:
    return tessdata_dir is not None and (tessdata_dir / f"{LANGUAGE}.traineddata").is_file()


def read_text(page: pymupdf.Page, tessdata_dir: Path) -> str:
    recognised = page.get_textpage_ocr(
        language=LANGUAGE, dpi=DPI, full=True, tessdata=str(tessdata_dir)
    )
    return page.get_text(textpage=recognised, sort=True)
