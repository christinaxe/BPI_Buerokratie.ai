"""OCR for scanned documents — Tesseract (via pytesseract) + poppler.

Tesseract is the OCR engine; this module is the orchestration around it:

1. rasterize the PDF page to an image (poppler / pdf2image),
2. for a passport, *locate* the Machine-Readable Zone (MRZ) — it is not always
   at the bottom of the page (scans often leave whitespace), so we sweep a few
   horizontal bands plus the whole page,
3. run Tesseract on each candidate with MRZ-appropriate settings,
4. hand the text to :mod:`buerokratie.extract.mrz`, and keep the first read
   whose ICAO check digits validate (so a noisy band is rejected, not trusted).

Generic scanned text (non-passport) is handled by :func:`ocr_text`.

Requires the ``tesseract`` binary and ``poppler`` (``pdftoppm``) on PATH plus
the ``pytesseract``/``pdf2image``/``Pillow`` Python packages.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from .mrz import MRZResult, find_td3_lines, parse_td3

# MRZ uses the OCR-B font over a fixed alphabet; constrain Tesseract to it.
_MRZ_CONFIG = (
    "--psm 6 -c tessedit_char_whitelist="
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789<"
)
_RASTER_DPI = 300

# candidate vertical bands (top_frac, bottom_frac) to search for the MRZ,
# ordered roughly by likelihood. (0.0, 1.0) is the whole page.
_MRZ_BANDS = [
    (0.78, 1.00),   # MRZ at the very bottom (typical clean scan)
    (0.50, 0.70),   # mid-page (scan with whitespace below, as seen in testing)
    (0.45, 0.65),
    (0.60, 0.80),
    (0.00, 1.00),   # whole page, last resort
]


def _lazy_imports():
    from pdf2image import convert_from_path  # noqa: WPS433
    import pytesseract  # noqa: WPS433
    return convert_from_path, pytesseract


def rasterize(path: Path, dpi: int = _RASTER_DPI):
    """PDF (or image) path -> list of PIL grayscale page images."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"file not found: {path}")
    if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}:
        from PIL import Image  # noqa: WPS433
        return [Image.open(path).convert("L")]
    convert_from_path, _ = _lazy_imports()
    return [img.convert("L") for img in convert_from_path(str(path), dpi=dpi)]


def ocr_text(path: Path, *, lang: str = "eng", config: str = "--psm 4") -> str:
    """Full-page OCR of a scanned document to raw text."""
    _, pytesseract = _lazy_imports()
    pages = rasterize(path)
    return "\n".join(pytesseract.image_to_string(p, lang=lang, config=config) for p in pages)


def read_passport_mrz(path: Path, *, lang: str = "eng") -> Optional[MRZResult]:
    """Find and parse the passport MRZ. Returns the best read, or None.

    Prefers a read whose check digits all pass; falls back to the most
    MRZ-looking read if none validate, so callers can still surface a
    low-confidence result (flagged via ``MRZResult.all_checks_pass``).
    """
    _, pytesseract = _lazy_imports()
    fallback: Optional[MRZResult] = None
    for img in rasterize(path):
        w, h = img.size
        for top, bot in _MRZ_BANDS:
            crop = img.crop((0, int(h * top), w, int(h * bot)))
            crop = crop.resize((crop.width * 2, crop.height * 2))
            bw = crop.point(lambda px: 0 if px < 128 else 255)
            text = pytesseract.image_to_string(bw, lang=lang, config=_MRZ_CONFIG)
            lines = find_td3_lines(text)
            if lines is None:
                continue
            result = parse_td3(*lines)
            if result.all_checks_pass:
                return result            # confident read — stop here
            if fallback is None:
                fallback = result        # remember first plausible read
    return fallback


def extract_passport(path: Path) -> dict[str, Optional[str]]:
    """Passport -> field dict keyed by the rule field IDs used for passports.

    Keys mirror the passport document's fields in the country rule file so the
    deterministic engine can consume them directly. ``mrz_checks_ok`` lets the
    LLM/plausibility layer down-weight a low-confidence read.
    """
    r = read_passport_mrz(path)
    if r is None:
        return {
            "surname": None, "given_names": None, "date_of_birth": None,
            "passport_number": None, "nationality": None, "mrz_checks_ok": None,
        }
    return {
        "surname": r.surname or None,
        "given_names": r.given_names or None,
        "date_of_birth": r.date_of_birth,
        "passport_number": r.document_number or None,
        "nationality": r.nationality or None,
        "mrz_checks_ok": "true" if r.all_checks_pass else "false",
    }


def extract(path: Path) -> dict[str, Optional[str]]:
    """Back-compat dispatch entry point for generic ``image``/``scanned_pdf``.

    Defaults to passport MRZ extraction (the only scanned doc wired today).
    Generic scanned documents should call :func:`ocr_text` and parse with a
    document-specific routine.
    """
    return extract_passport(path)
