"""Tests for the safe applies_when condition evaluator."""
import pytest

from buerokratie.applies_when import (
    ConditionError,
    evaluate,
    explain,
    referenced_attributes,
    undetermined,
)

ATTRS = {
    "age_at_enrollment",
    "nationality",
    "prior_eu_statutory_insurance",
    "funding_source",
}


def ev(expr, profile):
    return evaluate(expr, profile, attributes=ATTRS)


# --- the real US conditions --------------------------------------------------

def test_age_under_30():
    assert ev("age_at_enrollment < 30", {"age_at_enrollment": 24}) is True
    assert ev("age_at_enrollment < 30", {"age_at_enrollment": 30}) is False


def test_age_30_plus():
    assert ev("age_at_enrollment >= 30", {"age_at_enrollment": 30}) is True
    assert ev("age_at_enrollment >= 30", {"age_at_enrollment": 29}) is False


def test_funding_in_list():
    assert ev("funding_source in [savings, partial_scholarship]",
              {"funding_source": "savings"}) is True
    assert ev("funding_source in [savings, partial_scholarship]",
              {"funding_source": "parental"}) is False


def test_funding_equals_enum():
    assert ev("funding_source == parental", {"funding_source": "parental"}) is True
    assert ev("funding_source == german_sponsor", {"funding_source": "parental"}) is False


def test_bool_attribute_against_keyword():
    assert ev("prior_eu_statutory_insurance == true",
              {"prior_eu_statutory_insurance": True}) is True
    assert ev("prior_eu_statutory_insurance == true",
              {"prior_eu_statutory_insurance": False}) is False


def test_combined_and():
    expr = "age_at_enrollment >= 30 and prior_eu_statutory_insurance == true"
    assert ev(expr, {"age_at_enrollment": 35, "prior_eu_statutory_insurance": True}) is True
    assert ev(expr, {"age_at_enrollment": 35, "prior_eu_statutory_insurance": False}) is False
    assert ev(expr, {"age_at_enrollment": 25, "prior_eu_statutory_insurance": True}) is False


def test_combined_or():
    expr = "funding_source == savings or funding_source == parental"
    assert ev(expr, {"funding_source": "savings"}) is True
    assert ev(expr, {"funding_source": "parental"}) is True
    assert ev(expr, {"funding_source": "german_sponsor"}) is False


def test_not_operator():
    assert ev("not age_at_enrollment < 30", {"age_at_enrollment": 40}) is True


# --- missing attributes ------------------------------------------------------

def test_missing_attribute_is_false_not_error():
    # unanswered question -> requirement not triggered, no crash
    assert ev("funding_source == savings", {}) is False
    assert ev("age_at_enrollment < 30", {}) is False


def test_missing_in_and_short_circuits_to_false():
    expr = "age_at_enrollment >= 30 and prior_eu_statutory_insurance == true"
    assert ev(expr, {"age_at_enrollment": 35}) is False  # insurance history unknown


# --- safety: only data, never code -------------------------------------------

@pytest.mark.parametrize("expr", [
    "__import__('os').system('echo hi')",
    "open('/etc/passwd').read()",
    "age_at_enrollment.__class__",
    "[x for x in range(3)]",
    "age_at_enrollment + 1 > 2",  # arithmetic not whitelisted
])
def test_unsafe_or_unsupported_expressions_raise(expr):
    with pytest.raises(ConditionError):
        ev(expr, {"age_at_enrollment": 25})


def test_empty_condition_raises():
    with pytest.raises(ConditionError):
        ev("", {})


def test_garbage_syntax_raises():
    with pytest.raises(ConditionError):
        ev("age <<<", {})


# --- referenced_attributes (drives the hybrid question logic) ----------------

def test_referenced_attributes_picks_attrs_not_enum_tokens():
    refs = referenced_attributes(
        "funding_source in [savings, parental] and age_at_enrollment < 30", ATTRS
    )
    assert refs == {"funding_source", "age_at_enrollment"}
    # savings / parental are enum tokens, not declared attributes
    assert "savings" not in refs


# --- explain() ----------------------------------------------------------------

def ex(expr, profile):
    return explain(expr, profile, attributes=ATTRS)


def test_explain_lt():
    assert ex("age_at_enrollment < 30", {"age_at_enrollment": 24}) == \
        "age at enrollment is 24 (under 30)"


def test_explain_in():
    assert ex(
        "funding_source in [savings, partial_scholarship]",
        {"funding_source": "partial_scholarship"},
    ) == "funding source is partial scholarship (must be one of: savings, partial scholarship)"


def test_explain_and():
    expr = "age_at_enrollment >= 30 and prior_eu_statutory_insurance == true"
    result = ex(expr, {"age_at_enrollment": 35, "prior_eu_statutory_insurance": True})
    assert "age at enrollment is 35 (at least 30)" in result
    assert " and " in result


def test_explain_missing_attribute_is_not_yet_answered():
    assert ex("age_at_enrollment < 30", {}) == \
        "age at enrollment is (not yet answered) (under 30)"


def test_explain_missing_in_and_combo_does_not_crash():
    expr = "age_at_enrollment >= 30 and prior_eu_statutory_insurance == true"
    result = ex(expr, {"age_at_enrollment": 35})
    assert "(not yet answered)" in result


@pytest.mark.parametrize("expr", [
    "__import__('os').system('echo hi')",
    "open('/etc/passwd').read()",
    "age_at_enrollment.__class__",
    "[x for x in range(3)]",
    "age_at_enrollment + 1 > 2",  # arithmetic not whitelisted
])
def test_explain_unsafe_or_unsupported_expressions_raise(expr):
    with pytest.raises(ConditionError):
        ex(expr, {"age_at_enrollment": 25})


def test_explain_empty_condition_raises():
    with pytest.raises(ConditionError):
        ex("", {})


def test_explain_garbage_syntax_raises():
    with pytest.raises(ConditionError):
        ex("age <<<", {})


@pytest.mark.parametrize("expr, profile, expected", [
    ("a == 1", {}, {"a"}),
    ("a == 1", {"a": 2}, set()),
    ("a == 1 and b", {"a": 2}, set()),            # already False
    ("a == 1 or b", {"a": 1}, set()),             # already True
    ("a == 1 and b", {"a": 1}, {"b"}),
    ("a == 1 and not b and not c", {"a": 1, "b": True}, set()),
    ("not (b and c)", {}, {"b", "c"}),
    ("not (b and c)", {"b": False}, set()),
])
def test_undetermined_lists_only_answers_that_can_still_matter(expr, profile, expected):
    assert undetermined(expr, profile, attributes={"a", "b", "c"}) == expected
