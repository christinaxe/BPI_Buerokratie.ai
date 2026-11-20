"""Branch coverage for the US decision logic (applies_when), no PDFs needed.

Drives run_deterministic with an empty manifest and different profiles, so the
set of missing (== required) documents reflects exactly which branch fired.
"""
from pathlib import Path

import pytest

from buerokratie.deterministic import run_deterministic
from buerokratie.manifest import Manifest
from buerokratie.rules import load_country_rules

RULES = load_country_rules("us")
CORE = {"passport", "national_visa_form", "biometric_photos", "admission_letter"}


def required(profile):
    m = Manifest("US", Path("."), (), dict(profile))
    rep = run_deterministic(RULES, m, lambda rule, path: {})
    return set(rep.missing_documents), set(rep.unanswered_questions)


def test_under30_savings_branch():
    req, _ = required({"age_at_enrollment": 24, "funding_source": "savings"})
    assert req == CORE | {"health_insurance_under30", "blocked_account"}


def test_30plus_german_sponsor_branch():
    req, _ = required({"age_at_enrollment": 35, "funding_source": "german_sponsor"})
    assert req == CORE | {"health_insurance_30plus", "verpflichtungserklaerung"}
    assert "health_insurance_under30" not in req
    assert "blocked_account" not in req


def test_full_scholarship_branch():
    req, _ = required({"age_at_enrollment": 22, "funding_source": "full_scholarship"})
    assert "scholarship_letter" in req
    assert "blocked_account" not in req


def test_partial_scholarship_needs_letter_and_sperrkonto():
    req, _ = required({"age_at_enrollment": 22, "funding_source": "partial_scholarship"})
    assert {"scholarship_letter", "blocked_account"} <= req


def test_education_loan_branch():
    req, _ = required({"age_at_enrollment": 28, "funding_source": "education_loan"})
    assert "education_loan_letter" in req
    assert "scholarship_letter" not in req


def test_empty_profile_asks_only_what_is_needed():
    req, ask = required({})
    # only the always-required core docs are determinable up front
    assert req == CORE
    # hybrid: the engine reports which questions it still needs answered
    assert ask == {"age_at_enrollment", "funding_source"}
