"""Deterministic, offline classification for bulk document upload.

Given a dropped file of unknown type, guess which still-open requirement it
fulfills — no LLM involved, so this works even when the optional local LM
Studio server isn't running (unlike the plausibility-check path in
``llm/client.py``). Two signals, both already used elsewhere in the pipeline:

* digital PDFs: AcroForm field *names* (``extract/pdf_form.py``) are compared
  against each open requirement's candidate documents. A candidate only
  counts as a match if *all* of its own declared fields (its minimum
  signature, including ``field_aliases``) are present in the upload — a
  partial, generic overlap (e.g. both a blocked-account statement and a
  scholarship letter declare an "amount_eur" field) is not enough to call it
  a match. Among candidates that do fully match, the one needing the *most*
  fields wins (it's the more specific, more confident signature) — e.g. a
  passport's 5-field signature beats a visa form's 3-field signature even
  though the visa form's fields are a subset of the passport's.
* scans/images: the existing passport MRZ reader (``extract/ocr.py``) is a
  near-certain signal when it parses — it already self-validates via ICAO
  check digits.

A document with no distinguishing fields at all (e.g. biometric photos,
which declare no ``fields``) will reliably come back unmatched. That's
expected, not a bug — the caller falls back to asking the user.
"""
from __future__ import annotations

from pathlib import Path
from typing import NamedTuple, Optional

from .extract import ocr, pdf_form
from .rules import DocumentRule

_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}


def _field_present(doc: DocumentRule, field_id: str, field_names: set[str]) -> bool:
    """True if *field_id* shows up in the upload under its own name or one of
    its known alias names (either counts as the same logical field — they are
    alternative spellings, not separate requirements)."""
    candidates = {field_id, *doc.field_aliases.get(field_id, ())}
    return bool(candidates & field_names)


def _fully_matches(doc: DocumentRule, field_names: set[str]) -> bool:
    """True if every one of *doc*'s declared fields is present in the upload.
    A doc with no declared fields (e.g. biometric photos) never matches —
    there would be nothing to actually distinguish it from any other file."""
    return bool(doc.fields) and all(
        _field_present(doc, f.id, field_names) for f in doc.fields
    )


class Match(NamedTuple):
    requirement_id: str
    # the documents in that requirement the file could be, best guess first;
    # more than one when their field signatures are identical
    doc_ids: tuple[str, ...]


def _score_pdf_fields(groups: dict[str, list[DocumentRule]], path: Path) -> Optional[Match]:
    try:
        field_names = set(pdf_form.extract_form_fields(path).keys())
    except Exception:
        return None
    if not field_names:
        return None

    # (number of fields required, requirement_id, doc_id) for every candidate
    # whose full field signature is present in the upload.
    eligible = [
        (len(doc.fields), req_id, doc.id)
        for req_id, docs in groups.items()
        for doc in docs
        if _fully_matches(doc, field_names)
    ]

    if not eligible:
        return None
    top_count = max(count for count, _, _ in eligible)
    top = [(req_id, doc_id) for count, req_id, doc_id in eligible if count == top_count]
    if len({req_id for req_id, _ in top}) != 1:
        return None  # equally-specific matches in different requirements — ambiguous
    return Match(top[0][0], tuple(doc_id for _, doc_id in top))


def _score_passport_scan(groups: dict[str, list[DocumentRule]], path: Path) -> Optional[Match]:
    passport_req = next(
        (req_id for req_id, docs in groups.items() if any(d.id == "passport" for d in docs)),
        None,
    )
    if passport_req is None:
        return None
    try:
        result = ocr.read_passport_mrz(path)
    except Exception:
        return None
    return Match(passport_req, ("passport",)) if result is not None else None


def match_file(groups: dict[str, list[DocumentRule]], path: Path) -> Optional[Match]:
    """Guess which requirement in *groups*, and which document within it, an
    uploaded file is. ``None`` if no requirement can be confidently identified.

    ``groups`` is ``requirement_id -> concrete DocumentRule alternatives``,
    as returned by ``guidance.requirement_doc_groups`` — pass only the
    requirements still open so an already-filled slot is never re-matched.
    """
    path = Path(path)
    if path.suffix.lower() in _IMAGE_SUFFIXES:
        return _score_passport_scan(groups, path)

    # digital_pdf form fields first; a scanned passport saved as .pdf (no
    # AcroForm fields) falls through to the MRZ path, mirroring extract/__init__.py's
    # own source_type dispatch.
    return _score_pdf_fields(groups, path) or _score_passport_scan(groups, path)


def classify_file(groups: dict[str, list[DocumentRule]], path: Path) -> Optional[str]:
    """Just the requirement_id from :func:`match_file`."""
    match = match_file(groups, path)
    return match.requirement_id if match else None
