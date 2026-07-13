"""Schema validation + loader smoke tests for the YAML rule files."""
from pathlib import Path

import pytest
import yaml

from buerokratie.rules import (
    CountryRules,
    RuleSchemaError,
    is_filled,
    load_country_rules,
    _parse_country,
)


def test_us_rules_load_cleanly():
    rules = load_country_rules("us")
    assert isinstance(rules, CountryRules)
    assert rules.country == "US"
    assert rules.document("passport") is not None
    assert rules.document("nope") is None


def test_in_rules_load_cleanly():
    rules = load_country_rules("in")
    assert rules.country == "IN"
    assert rules.document("aps_certificate") is not None


def test_tr_rules_load_cleanly():
    rules = load_country_rules("tr")
    assert rules.country == "TR"
    assert rules.document("blocked_account") is not None


def test_one_of_resolves_to_existing_docs():
    rules = load_country_rules("us")
    group = rules.document("health_insurance_under30")
    assert group is not None and group.one_of
    for alt in group.one_of:
        assert rules.document(alt) is not None, f"one_of references unknown doc: {alt}"


def test_us_profile_schema_and_applies_when_parse():
    rules = load_country_rules("us")
    assert rules.attribute_ids() == {
        "age_at_enrollment", "prior_eu_statutory_insurance", "funding_source",
    }
    assert rules.document("blocked_account").applies_when is not None
    assert rules.document("national_visa_form").field_aliases  # alias table present


def test_missing_country_file_raises(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        load_country_rules("zz", rules_dir=tmp_path)


def _parse_yaml(text: str):
    return _parse_country(yaml.safe_load(text), source="<test>")


def test_rejects_bad_source_type():
    with pytest.raises(RuleSchemaError, match="source_type"):
        _parse_yaml(
            """
country: XX
documents:
  - id: foo
    label: Foo
    source_type: wishful_thinking
    required: true
"""
        )


def test_rejects_duplicate_doc_ids():
    with pytest.raises(RuleSchemaError, match="duplicate document id"):
        _parse_yaml(
            """
country: XX
documents:
  - {id: a, label: A, source_type: digital_pdf}
  - {id: a, label: B, source_type: digital_pdf}
"""
        )


def test_rejects_unknown_one_of_reference():
    with pytest.raises(RuleSchemaError, match="references unknown doc"):
        _parse_yaml(
            """
country: XX
documents:
  - {id: a, label: A, one_of: [does_not_exist]}
"""
        )


def test_rejects_invalid_regex():
    with pytest.raises(RuleSchemaError, match="invalid 'expected_pattern'"):
        _parse_yaml(
            """
country: XX
documents:
  - id: a
    label: A
    source_type: digital_pdf
    fields:
      - {id: x, label: X, expected_pattern: "[unclosed"}
"""
        )


def test_rejects_applies_when_without_profile_schema():
    with pytest.raises(RuleSchemaError, match="profile_schema"):
        _parse_yaml(
            """
country: XX
documents:
  - {id: a, label: A, source_type: digital_pdf, applies_when: "age < 30"}
"""
        )


def test_rejects_bad_profile_source():
    with pytest.raises(RuleSchemaError, match="source"):
        _parse_yaml(
            """
country: XX
profile_schema:
  - {id: age, type: int, source: telepathy}
documents:
  - {id: a, label: A, source_type: digital_pdf}
"""
        )


# ---- is_filled -----------------------------------------------------------


@pytest.mark.parametrize(
    "value, source, expected",
    [
        (None, "digital_pdf", False),
        ("", "digital_pdf", False),
        ("   ", "digital_pdf", False),
        ("x", "digital_pdf", True),         # 1 char fine for digital
        ("Smith", "digital_pdf", True),
        (".", "scanned_pdf", False),        # ocr noise
        ("--", "scanned_pdf", False),       # ocr noise
        ("a1", "scanned_pdf", True),
        ("Smith", "image", True),
    ],
)
def test_is_filled(value, source, expected):
    assert is_filled(value, source) is expected
