"""Integration test for the AcroForm extractor against generated PDFs."""
from pathlib import Path

import pytest

from buerokratie.extract import extract as dispatch_extract
from buerokratie.extract.pdf_form import extract_form_fields
from buerokratie.extract.ocr import extract as ocr_extract
from buerokratie.rules import DocumentRule

FIXTURES = Path(__file__).parent / "fixtures" / "applications"


def _doc(doc_id: str, source_type: str) -> DocumentRule:
    return DocumentRule(id=doc_id, label=doc_id, source_type=source_type, required=True)


def test_extracts_passport_fields_roundtrip():
    pdf = FIXTURES / "us_complete" / "passport.pdf"
    fields = extract_form_fields(pdf)
    assert fields["surname"] == "Doe"
    assert fields["given_names"] == "Jane Q"
    assert fields["date_of_birth"] == "1999-04-12"
    assert fields["passport_number"] == "A12345678"


def test_empty_field_returns_empty_string_or_none():
    pdf = FIXTURES / "in_empty_fields" / "passport.pdf"
    fields = extract_form_fields(pdf)
    # exact representation may be "" or None depending on pypdf version;
    # both must be treated as "not filled" by the deterministic layer.
    assert fields.get("date_of_birth") in ("", None)
    assert fields["surname"] == "Patel"


def test_dispatch_routes_digital_pdf_to_form_extractor():
    pdf = FIXTURES / "us_complete" / "admission_letter.pdf"
    fields = dispatch_extract(_doc("admission_letter", "digital_pdf"), pdf)
    assert fields["university_name"] == "Technische Universitaet Berlin"


def test_dispatch_rejects_unknown_source_type(tmp_path: Path):
    with pytest.raises(ValueError, match="unknown source_type"):
        dispatch_extract(_doc("foo", "stone_tablet"), tmp_path / "x")


def test_ocr_raises_on_missing_file(tmp_path: Path):
    # OCR is now implemented (passport MRZ); a missing file is a clear error.
    pytest.importorskip("pdf2image")  # OCR is an optional extra
    with pytest.raises(FileNotFoundError):
        ocr_extract(tmp_path / "scan.pdf")
