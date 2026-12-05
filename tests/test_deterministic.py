"""Deterministic engine tests, driven by fixture folders.

Each fixture folder has a manifest.json plus an expected.json describing
what the deterministic layer should produce. A stub extractor injects
predetermined field values per doc_id so we test the logic without any
PDF parsing.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import pytest

from buerokratie.deterministic import run_deterministic
from buerokratie.manifest import load_manifest
from buerokratie.pipeline import run_check
from buerokratie.rules import load_country_rules

FIXTURES = Path(__file__).parent / "fixtures" / "applications"


_US_PASSPORT = {
    "surname": "Doe", "given_names": "Jane Q", "date_of_birth": "1999-04-12",
    "passport_number": "A12345678", "nationality": "USA",
}
_US_VISA = {"surname": "Doe", "given_names": "Jane Q", "nationality": "USA"}
_US_ADMISSION = {
    "university_name": "Technische Universitaet Berlin",
    "program_name": "M.Sc. Data Engineering", "semester_start": "2025-10-01",
}
_US_GKV = {"insurer_name": "Techniker Krankenkasse"}
_US_BLOCKED = {"bank_name": "Example Bank GmbH", "amount_eur": "11904.00"}

# stubbed extraction results keyed by (case_name, doc_id)
# unspecified fields default to None (empty)
STUBS: dict[tuple[str, str], dict[str, Optional[str]]] = {
    # under-30 + savings applicant, everything present and valid
    ("us_complete", "passport"): _US_PASSPORT,
    ("us_complete", "national_visa_form"): _US_VISA,
    ("us_complete", "biometric_photos"): {},
    ("us_complete", "admission_letter"): _US_ADMISSION,
    ("us_complete", "public_gkv"): _US_GKV,
    ("us_complete", "blocked_account"): _US_BLOCKED,
    # passport missing → no extractor call for it; others filled
    ("us_missing_passport", "national_visa_form"): _US_VISA,
    ("us_missing_passport", "biometric_photos"): {},
    ("us_missing_passport", "admission_letter"): _US_ADMISSION,
    ("us_missing_passport", "public_gkv"): _US_GKV,
    ("us_missing_passport", "blocked_account"): _US_BLOCKED,
    # india case: some fields empty so deterministic flags them
    ("in_empty_fields", "passport"): {
        "surname": "Patel",
        "given_names": "Arjun",
        "date_of_birth": "   ",      # empty after strip
        "passport_number": "A1234567",
    },
    ("in_empty_fields", "academic_transcript"): {
        "institution": "Example Indian University",
        "gpa": None,                  # empty
        "graduation_date": "2021-06-30",
    },
    ("in_empty_fields", "aps_certificate"): {
        "aps_number": "",             # empty
        "issued_date": "2024-02-14",
    },
}


def _make_stub_extractor(case: str):
    def extract(rule, path):
        return STUBS.get((case, rule.id), {})
    return extract


@pytest.mark.parametrize(
    "case_name",
    ["us_complete", "us_missing_passport", "in_empty_fields"],
)
def test_fixture_matches_expected(case_name: str):
    case_dir = FIXTURES / case_name
    expected = json.loads((case_dir / "expected.json").read_text())

    manifest = load_manifest(case_dir)
    rules = load_country_rules(manifest.applicant_country)
    report = run_deterministic(rules, manifest, _make_stub_extractor(case_name))

    assert list(report.missing_documents) == expected["missing_documents"]

    actual_empty = sorted(f"{e.doc_id}.{e.field_id}" for e in report.empty_fields)
    assert actual_empty == sorted(expected["empty_field_ids"])

    actual_llm = sorted(f"{f.doc_id}.{f.field_id}" for f in report.fields_for_llm)
    assert actual_llm == sorted(expected["llm_field_ids"])

    assert report.extraction_errors == ()


def test_extractor_failure_is_captured_not_raised():
    case_dir = FIXTURES / "us_complete"
    manifest = load_manifest(case_dir)
    rules = load_country_rules("US")

    def bad_extract(rule, path):
        if rule.id == "passport":
            raise RuntimeError("boom")
        return STUBS[("us_complete", rule.id)]

    report = run_deterministic(rules, manifest, bad_extract)
    assert any(d == "passport" for d, _ in report.extraction_errors)
    # other docs still processed
    assert any(f.doc_id == "admission_letter" for f in report.fields_for_llm)


@pytest.mark.parametrize("doc_id, reported", [("biometric_photos", False), ("passport", True)])
def test_unreadable_file_is_only_reported_if_there_is_something_to_check(tmp_path, doc_id, reported):
    photo = tmp_path / "upload.jpg"
    photo.write_bytes(b"not a pdf")
    report = run_check("TR", {}, [(photo, doc_id)], skip_llm=True)
    assert bool(report.extraction_errors) is reported
