"""Integration tests against REAL official PDFs.

These run only when the (git-ignored) sample files are present in
tests/fixtures/official/. They assert that extraction *works mechanically*
on real forms — not specific personal values — so they keep passing if the
sample passport/form is swapped for another specimen.
"""
import re
from pathlib import Path

import pytest

from buerokratie.extract import ocr, pdf_form
from buerokratie.rules import load_country_rules

_US_ALIASES = load_country_rules("us").document("national_visa_form").field_aliases

OFFICIAL = Path(__file__).parent / "fixtures" / "official"
PASSPORT = OFFICIAL / "passport.pdf"
VISA_FORM = OFFICIAL / "national_visa.pdf"

ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@pytest.mark.skipif(not PASSPORT.exists(), reason="no passport sample present")
def test_passport_mrz_extraction_validates():
    fields = ocr.extract_passport(PASSPORT)
    # MRZ check digits must pass -> we trust nationality + DOB
    assert fields["mrz_checks_ok"] == "true"
    assert fields["nationality"] and re.match(r"^[A-Z]{3}$", fields["nationality"])
    assert fields["date_of_birth"] and ISO_DATE.match(fields["date_of_birth"])
    assert fields["passport_number"]


@pytest.mark.skipif(not VISA_FORM.exists(), reason="no visa-form sample present")
def test_visa_form_alias_extraction_recovers_fields():
    fields = pdf_form.extract_with_aliases(VISA_FORM, _US_ALIASES)
    # the alias table must recover the core identity fields as non-empty
    for key in ("surname", "given_names", "date_of_birth", "nationality"):
        assert fields.get(key), f"alias extraction failed to recover {key!r}"
    # raw extraction (no aliases) would key by the long German names instead
    raw = pdf_form.extract_form_fields(VISA_FORM)
    assert "surname" not in raw  # proves the alias layer is doing real work


@pytest.mark.skipif(
    not (PASSPORT.exists() and VISA_FORM.exists()),
    reason="need both samples for the consistency demo",
)
def test_passport_and_form_consistency_is_checkable():
    """Demonstrates the cross-check the engine will run (normalizing US<->USA).

    This does NOT assert they match — the samples may intentionally differ —
    only that both sources yield a comparable nationality value.
    """
    pp = ocr.extract_passport(PASSPORT)["nationality"]          # e.g. USA
    form = pdf_form.extract_with_aliases(VISA_FORM, _US_ALIASES)["nationality"]  # e.g. US
    assert pp and form  # both present and comparable after code normalization
