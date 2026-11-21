"""Guidance mode: requirements + timeline from a profile alone, no documents."""
from buerokratie import run_guidance


def _by_id(report):
    return {r["requirement_id"]: r for r in report.requirements}


def test_us_under30_savings_requirements():
    reqs = _by_id(run_guidance("US", {"age_at_enrollment": 24, "funding_source": "savings"}))
    # one_of group is expanded into its alternatives under one requirement
    options = {o["doc_id"] for o in reqs["health_insurance"]["fulfill_with"]}
    assert options == {"public_gkv", "private_pkv_exempt"}
    assert [o["doc_id"] for o in reqs["proof_of_funds"]["fulfill_with"]] == ["blocked_account"]


def test_post_arrival_only_flag():
    reqs = _by_id(run_guidance("US", {"age_at_enrollment": 24, "funding_source": "savings"}))
    assert reqs["proof_of_german_residence"]["post_arrival_only"] is True
    assert reqs["valid_passport"]["post_arrival_only"] is False
    # one pre-departure alternative (PKV) keeps the requirement actionable now
    assert reqs["health_insurance"]["post_arrival_only"] is False


def test_empty_profile_reports_unanswered_questions():
    report = run_guidance("US", {})
    assert set(report.unanswered_questions) == {"age_at_enrollment", "funding_source"}
    assert "proof_of_funds" not in _by_id(report)


def test_france_has_no_checklist_but_has_process_steps():
    report = run_guidance("FR", {})
    assert report.requirements == []
    assert report.process_steps


def test_health_insurance_conditions_for_under30():
    # health_insurance_under30 is a one_of umbrella: the condition lives on
    # the umbrella and disappears after expand_alternatives(), so this
    # confirms `conditions` is computed pre-expansion, not from fulfill_with.
    reqs = _by_id(run_guidance("US", {"age_at_enrollment": 24, "funding_source": "savings"}))
    conditions = reqs["health_insurance"]["conditions"]
    assert len(conditions) == 1
    assert conditions[0]["rule"] == "age_at_enrollment < 30"
    assert "24" in conditions[0]["explanation"]
    assert "under 30" in conditions[0]["explanation"]


def test_unconditional_requirement_has_no_conditions():
    reqs = _by_id(run_guidance("US", {"age_at_enrollment": 24, "funding_source": "savings"}))
    assert reqs["valid_passport"]["conditions"] == []


def test_proof_of_funds_partial_scholarship_has_two_overlapping_conditions():
    # partial_scholarship satisfies two differently-conditioned docs
    # (scholarship_letter and blocked_account) at once — conditions must
    # list both, not just the first alternative.
    reqs = _by_id(run_guidance(
        "US", {"age_at_enrollment": 24, "funding_source": "partial_scholarship"}
    ))
    conditions = reqs["proof_of_funds"]["conditions"]
    rules_seen = {c["rule"] for c in conditions}
    assert len(conditions) == 2
    assert rules_seen == {
        "funding_source in [full_scholarship, partial_scholarship]",
        "funding_source in [savings, partial_scholarship]",
    }
