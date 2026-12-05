"""Deterministic bulk-upload classification (src/buerokratie/classify.py)."""
from pathlib import Path

import pytest

from buerokratie.classify import classify_file, match_file
from buerokratie.extract import ocr, pdf_form
from buerokratie.extract.mrz import MRZResult
from buerokratie.guidance import requirement_doc_groups
from buerokratie.rules import load_country_rules

FIXTURES = Path(__file__).parent / "fixtures" / "applications" / "us_complete"
PROFILE = {"age_at_enrollment": 24, "funding_source": "savings"}


def _open_groups():
    rules = load_country_rules("US")
    return requirement_doc_groups(rules, PROFILE)


def test_clean_field_matches_resolve_to_the_right_requirement():
    groups = _open_groups()
    assert classify_file(groups, FIXTURES / "admission_letter.pdf") == "admission_letter"
    assert classify_file(groups, FIXTURES / "blocked_account.pdf") == "proof_of_funds"
    assert classify_file(groups, FIXTURES / "passport.pdf") == "valid_passport"


def test_most_specific_full_match_wins_over_a_subset_match():
    # national_visa_form's fields (surname, given_names, nationality) are a
    # strict subset of passport's fields, so a passport upload technically
    # also "fully matches" national_visa_form's smaller signature — but the
    # more specific (more-fields) match must win.
    groups = _open_groups()
    assert classify_file(groups, FIXTURES / "national_visa_form.pdf") == "visa_application_form"
    assert classify_file(groups, FIXTURES / "passport.pdf") == "valid_passport"


def test_insurance_alternatives_share_a_requirement_despite_identical_fields():
    # public_gkv, private_pkv_exempt, voluntary_gkv and private_pkv all declare
    # the same single "insurer_name" field, so the specific alternative can't
    # be told apart — but they all belong to "health_insurance", which is all
    # that matters since the frontend only shows one upload slot per requirement.
    groups = _open_groups()
    assert classify_file(groups, FIXTURES / "public_gkv.pdf") == "health_insurance"


def test_fields_with_no_distinguishing_content_are_unmatched():
    # biometric_photos declares no fields at all — there is nothing to match
    # on, so this must come back unmatched (and fall back to the manual
    # assign dropdown) rather than guessing.
    groups = _open_groups()
    assert classify_file(groups, FIXTURES / "biometric_photos.pdf") is None


def test_generic_shared_field_alone_is_not_enough_to_match():
    # blocked_account and scholarship_letter both declare "amount_eur", but
    # under a profile where only scholarship_letter is open, an uploaded
    # blocked-account statement (missing scholarship_letter's other required
    # field, "awarding_body") must NOT be guessed as a scholarship letter —
    # a partial, generic overlap is weaker evidence than no match at all.
    rules = load_country_rules("US")
    groups = requirement_doc_groups(
        rules, {"age_at_enrollment": 24, "funding_source": "full_scholarship"}
    )
    assert classify_file(groups, FIXTURES / "blocked_account.pdf") is None


def test_passport_scan_resolves_via_mrz_fallback(tmp_path, monkeypatch):
    # No scanned fixture exists, so fake the MRZ reader the same way a real
    # scanned/.jpg passport would resolve once no AcroForm fields are found.
    fake_result = MRZResult(
        document_type="P", issuing_country="USA", surname="DOE",
        given_names="JANE", document_number="X1234567", nationality="USA",
        date_of_birth="1998-01-01", sex="F", expiry_date="2030-01-01",
        checks={"document_number": True},
    )
    monkeypatch.setattr(ocr, "read_passport_mrz", lambda path: fake_result)

    groups = _open_groups()
    image_path = tmp_path / "passport_scan.jpg"
    image_path.write_bytes(b"not a real image, content is irrelevant for this test")

    assert classify_file(groups, image_path) == "valid_passport"


def test_no_match_when_passport_requirement_already_closed(monkeypatch):
    groups = _open_groups()
    del groups["valid_passport"]
    calls = []
    monkeypatch.setattr(ocr, "read_passport_mrz", lambda path: calls.append(path))

    # an image with the passport requirement already closed should short
    # circuit before ever calling the (expensive) MRZ reader
    assert classify_file(groups, Path("whatever.jpg")) is None
    assert calls == []


@pytest.mark.parametrize("expected", ["english_language_test", "moi_letter"])
def test_match_names_the_actual_document_within_an_either_or_slot(monkeypatch, expected):
    rules = load_country_rules("IN")
    groups = requirement_doc_groups(rules, {
        "program_language": "english", "prior_degree_in_english": True,
        "university_accepts_moi": True,
    })
    doc = rules.document(expected)
    monkeypatch.setattr(pdf_form, "extract_form_fields",
                        lambda path: {f.id: "x" for f in doc.fields})
    match = match_file(groups, Path("upload.pdf"))
    assert match == ("language_proof", (expected,))


def test_match_reports_indistinguishable_documents():
    match = match_file(_open_groups(), FIXTURES / "public_gkv.pdf")
    assert match.requirement_id == "health_insurance"
    assert match.doc_ids == ("public_gkv", "private_pkv_exempt")
