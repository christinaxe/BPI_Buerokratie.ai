"""Per-document extraction.

The engine calls ``extract(rule, path)`` and gets back ``{field_id: raw_value
| None}``. The dispatch picks a strategy from the rule's ``source_type`` and
applies the rule's ``field_aliases`` so callers never care whether the value
came from an AcroForm, OCR, or a German-named official field.

* ``digital_pdf`` -> AcroForm via pypdf; with ``field_aliases`` the long real
  field names are mapped back onto clean rule field ids.
* ``scanned_pdf`` / ``image`` -> OCR. Today this is the passport MRZ path.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from ..rules import DocumentRule
from . import ocr, pdf_form


def extract(rule: DocumentRule, path: Path) -> dict[str, Optional[str]]:
    if rule.source_type == "digital_pdf":
        if rule.field_aliases:
            return pdf_form.extract_with_aliases(path, rule.field_aliases)
        return pdf_form.extract_form_fields(path)
    if rule.source_type in ("scanned_pdf", "image"):
        return ocr.extract(path)
    raise ValueError(f"unknown source_type {rule.source_type!r} for doc {rule.id!r}")
