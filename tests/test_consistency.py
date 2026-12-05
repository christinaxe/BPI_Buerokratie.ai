"""Tests for cross-source consistency checks."""
import pytest

from buerokratie.config import RULES_DIR
from buerokratie.consistency import (
    check_consistency,
    conflicts,
    normalize_country,
    normalize_date,
)


def test_normalize_country_alpha2_to_alpha3():
    assert normalize_country("US") == "USA"
    assert normalize_country("usa") == "USA"
    assert normalize_country("DE") == "DEU"
    assert normalize_country("ZZ") == "ZZ"   # unknown passes through
    assert normalize_country(None) is None


def test_normalize_date_formats():
    assert normalize_date("1999-08-07") == "1999-08-07"
    assert normalize_date("23.02.2002") == "2002-02-23"
    assert normalize_date("07/08/1999") == "1999-08-07"
    assert normalize_date(None) is None


def test_nationality_match_after_normalization():
    f = check_consistency({"nationality": "USA"}, {"nationality": "US"})
    assert len(f) == 1
    assert f[0].verdict == "match" and f[0].confidence == "high"


def test_dob_mismatch_is_high_confidence_conflict():
    findings = check_consistency(
        {"date_of_birth": "1964-01-17"}, {"date_of_birth": "07.08.1999"}
    )
    dob = [x for x in findings if x.field == "date_of_birth"][0]
    assert dob.verdict == "mismatch"
    assert conflicts(findings) == [dob]


def test_name_mismatch_is_advisory_not_conflict():
    findings = check_consistency(
        {"surname": "APAZ"}, {"surname": "De La Paz"}
    )
    sur = [x for x in findings if x.field == "surname"][0]
    assert sur.verdict == "mismatch"
    assert sur.confidence == "advisory"
    assert conflicts(findings) == []   # advisory never blocks


def test_transliterated_name_matches():
    findings = check_consistency({"surname": "MUELLER"}, {"surname": "Müller"})
    assert findings[0].verdict == "match"


def test_absent_fields_are_skipped():
    findings = check_consistency({"nationality": "USA"}, {"date_of_birth": "1999-01-01"})
    assert findings == []  # no field present in both


def test_turkish_nationality_matches_across_code_formats():
    findings = check_consistency({"nationality": "TR"}, {"nationality": "TUR"})
    assert findings[0].verdict == "match"
    assert conflicts(findings) == []


@pytest.mark.parametrize("path", sorted(RULES_DIR.glob("*.yaml")), ids=lambda p: p.stem)
def test_every_supported_country_has_an_alpha3_mapping(path):
    assert len(normalize_country(path.stem)) == 3
