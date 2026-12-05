"""India's branching: either/or options, the two insurance stages, and which
questions the intake asks."""
from pathlib import Path

import pytest

from buerokratie import run_check, run_guidance

DEMO = Path(__file__).resolve().parents[1] / "demo" / "clean"
BASE = {"age_at_enrollment": 24, "funding_source": "savings"}


def _options(profile):
    report = run_guidance("IN", profile)
    return {r["requirement_id"]: [o["doc_id"] for o in r["fulfill_with"]]
            for r in report.requirements}


@pytest.mark.parametrize("exempt, expected", [
    (False, ["aps_certificate"]),
    (True, ["aps_exempt_declaration"]),
])
def test_aps_exemption_decides_which_document_counts(exempt, expected):
    assert _options({**BASE, "aps_exempt": exempt})["aps_certificate"] == expected


@pytest.mark.parametrize("exempt, still_missing", [(False, True), (True, False)])
def test_exemption_declaration_only_satisfies_exempt_applicants(exempt, still_missing):
    report = run_check("IN", {**BASE, "aps_exempt": exempt},
                       [(DEMO / "passport.pdf", "aps_exempt_declaration")], skip_llm=True)
    assert ("aps_requirement" in report.missing_documents) is still_missing


@pytest.mark.parametrize("language", ["english", "mixed"])
@pytest.mark.parametrize("prior, accepted, moi", [
    (True, True, True), (True, False, False), (False, True, False),
])
def test_moi_letter_needs_english_degree_and_university_acceptance(language, prior, accepted, moi):
    profile = {**BASE, "program_language": language,
               "prior_degree_in_english": prior, "university_accepts_moi": accepted}
    expected = ["moi_letter", "english_language_test"] if moi else ["english_language_test"]
    assert _options(profile)["language_proof"] == expected


@pytest.mark.parametrize("credential, dsd, expected", [
    (True, False, ["german_academic_credential", "german_language_cert"]),
    (False, True, ["dsd_ii_certificate", "german_language_cert"]),
    (False, False, ["german_language_cert"]),
])
def test_german_programme_options(credential, dsd, expected):
    profile = {**BASE, "program_language": "german",
               "has_german_academic_credential": credential, "has_dsd_ii": dsd}
    assert _options(profile)["language_proof"] == expected


@pytest.mark.parametrize("age, visa, residence", [
    (24, ["travel_insurance_visa", "prearranged_gkv_confirmation"],
     ["public_gkv", "private_pkv_under30"]),
    (35, ["travel_insurance_visa"], ["private_pkv"]),
])
def test_visa_and_residence_insurance_are_separate_requirements(age, visa, residence):
    options = _options({**BASE, "age_at_enrollment": age})
    assert options["health_insurance_visa"] == visa
    assert options["health_insurance_residence"] == residence


def test_intake_asks_for_aps_and_language_details():
    asked = run_guidance("IN", {**BASE, "program_language": "english"}).unanswered_questions
    assert asked == ["prior_degree_in_english", "university_accepts_moi", "aps_exempt"]


@pytest.mark.parametrize("answers, expected", [
    ({"program_language": "german"},
     ["has_german_academic_credential", "has_dsd_ii", "aps_exempt"]),
    # without an English-taught degree, MOI acceptance no longer matters
    ({"program_language": "english", "prior_degree_in_english": False}, ["aps_exempt"]),
])
def test_intake_skips_questions_that_cannot_matter(answers, expected):
    assert run_guidance("IN", {**BASE, **answers}).unanswered_questions == expected
