"""pdfplumber-based flat-text extraction.

Reserved for the next pass — flat PDFs without AcroForm fields need a way
to recover "Label: value" pairs from raw text. The v1 pipeline only sees
AcroForm fixtures so this is intentionally a placeholder rather than a
half-finished implementation.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional


def extract_text_pairs(path: Path) -> dict[str, Optional[str]]:
    raise NotImplementedError(
        "pdf_text extraction is deferred to the next pass — declare "
        "source_type: digital_pdf for fixtures with AcroForm fields instead."
    )
