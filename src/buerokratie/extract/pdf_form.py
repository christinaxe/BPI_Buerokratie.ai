"""AcroForm field extraction for digital PDFs.

Two layers:

* :func:`extract_form_fields` returns the raw ``{pdf_field_name: value}`` map
  exactly as pypdf reports it. Useful for *discovering* what a real form
  contains (official forms use long bilingual field names like
  ``"Geburtsdatum TagMonatJahr Date of birth daymonthyear"``).
* :func:`extract_with_aliases` maps those real field names onto the *rule*
  field IDs via an alias table, so the deterministic engine can keep using
  clean IDs (``date_of_birth``) regardless of how the PDF names its fields.

The PoC synthetic fixtures name fields exactly like the rule IDs, so an empty
alias table degrades to the original behaviour.
"""
from __future__ import annotations

from pathlib import Path
from typing import Mapping, Optional, Sequence

from pypdf import PdfReader


def _read_text_fields(path: Path) -> dict[str, Optional[str]]:
    if not Path(path).exists():
        raise FileNotFoundError(f"PDF not found: {path}")
    reader = PdfReader(str(path))
    fields = reader.get_form_text_fields() or {}
    return {name: (value if value is None else str(value)) for name, value in fields.items()}


def extract_form_fields(path: Path) -> dict[str, Optional[str]]:
    """Raw AcroForm text fields, keyed by the PDF's own field names."""
    return _read_text_fields(path)


def extract_with_aliases(
    path: Path,
    aliases: Mapping[str, Sequence[str]],
) -> dict[str, Optional[str]]:
    """Return ``{rule_field_id: value}`` using an alias table.

    ``aliases`` maps each rule field ID to an ordered list of candidate PDF
    field names; the first candidate present (and non-empty) wins. A rule field
    with no matching candidate is returned as ``None`` so the engine can flag
    it as an empty required field rather than silently dropping it.

    If the PDF already names a field exactly like the rule ID, that is used too
    (the rule ID is treated as an implicit final candidate), preserving the
    behaviour the synthetic fixtures rely on.
    """
    raw = _read_text_fields(path)
    out: dict[str, Optional[str]] = {}
    for rule_id, candidates in aliases.items():
        value: Optional[str] = None
        for name in (*candidates, rule_id):
            v = raw.get(name)
            if v is not None and str(v).strip() != "":
                value = str(v)
                break
        out[rule_id] = value
    return out
