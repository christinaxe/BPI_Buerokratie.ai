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
