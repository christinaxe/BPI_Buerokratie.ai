"""End-to-end pipeline test with the real PDF extractor and a fake LLM."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from buerokratie import run_check
from buerokratie.llm.client import LLMClient
from buerokratie.manifest import ManifestError
from buerokratie.pipeline import run

FIXTURES = Path(__file__).parent / "fixtures" / "applications"


def _fake_llm() -> LLMClient:
    def fn(system: str, user: str) -> str:
        payload = json.loads(user[user.index("{"):])
        return json.dumps({
            "results": [
                {"field_id": f["field_id"], "verdict": "ok",
                 "explanation": "Looks fine.", "suggestion": ""}
                for f in payload["fields"]
            ]
        })
    return LLMClient(completion_fn=fn)


def test_us_missing_passport_pipeline():
    report = run(FIXTURES / "us_missing_passport", llm_client=_fake_llm())
    assert report.applicant_country == "US"
    assert "passport" in report.missing_documents
    # admission letter + blocked_account fields should have been evaluated
    field_ids = {(f["doc_id"], f["field_id"]) for f in report.llm_findings}
    assert ("admission_letter", "university_name") in field_ids
    assert ("blocked_account", "bank_name") in field_ids
    # nothing from passport (it's missing)
    assert not any(d == "passport" for d, _ in field_ids)


def test_us_complete_pipeline():
    report = run(FIXTURES / "us_complete", llm_client=_fake_llm())
    assert report.missing_documents == []
    assert report.empty_fields == []
    assert len(report.llm_findings) >= 9   # see expected.json for us_complete
    assert all(f["verdict"] == "ok" for f in report.llm_findings)


def test_skip_llm_flag_does_not_call_client():
    sentinel = LLMClient(completion_fn=lambda s, u: (_ for _ in ()).throw(
        AssertionError("LLM should not be called when skip_llm=True")
    ))
    report = run(FIXTURES / "us_complete", llm_client=sentinel, skip_llm=True)
    assert report.llm_findings == []
    assert report.missing_documents == []


# --- run_check: the in-memory frontend seam ---

def _us_complete_files() -> list[tuple[Path, str]]:
    """The same files as the us_complete manifest, as explicit (path, doc_id)
    pairs a frontend would pass after its upload dropdowns."""
    d = FIXTURES / "us_complete"
    manifest = json.loads((d / "manifest.json").read_text())
    return [(d / f["path"], f["doc_id"]) for f in manifest["files"]]


def test_run_check_matches_manifest_path():
    files = _us_complete_files()
    via_api = run_check(
        "US", {"age_at_enrollment": 24, "funding_source": "savings"}, files,
        llm_client=_fake_llm(),
    )
    via_manifest = run(FIXTURES / "us_complete", llm_client=_fake_llm())
    assert via_api.missing_documents == via_manifest.missing_documents == []
    assert via_api.empty_fields == []
    assert {(f["doc_id"], f["field_id"]) for f in via_api.llm_findings} == \
        {(f["doc_id"], f["field_id"]) for f in via_manifest.llm_findings}


def test_run_check_skip_llm():
    report = run_check(
        "US", {"age_at_enrollment": 24, "funding_source": "savings"},
        _us_complete_files(), skip_llm=True,
    )
    assert report.llm_findings == []
    assert report.missing_documents == []


# --- run() folder fallback: filename-convention CLI seam ---

def test_run_folder_fallback_uses_filename_convention(tmp_path: Path):
    # build a folder named by the doc_id convention, no manifest.json
    src = FIXTURES / "us_complete"
    manifest = json.loads((src / "manifest.json").read_text())
    for f in manifest["files"]:
        shutil.copy(src / f["path"], tmp_path / f"{f['doc_id']}.pdf")
    report = run(
        tmp_path, country="US",
        profile={"age_at_enrollment": 24, "funding_source": "savings"},
        skip_llm=True,
    )
    assert report.applicant_country == "US"
    assert report.missing_documents == []


def test_run_folder_without_country_errors(tmp_path: Path):
    (tmp_path / "passport.pdf").write_bytes(b"%PDF-")
    with pytest.raises(ManifestError):
        run(tmp_path, skip_llm=True)


def test_report_surfaces_unanswered_questions():
    # empty profile -> the engine can't resolve the conditional docs and reports
    # which declared attributes it still needs.
    d = FIXTURES / "us_complete"
    report = run_check("US", {}, [(d / "passport.pdf", "passport")], skip_llm=True)
    assert set(report.unanswered_questions) == {"age_at_enrollment", "funding_source"}


def test_report_no_unanswered_questions_when_profile_complete():
    report = run_check(
        "US", {"age_at_enrollment": 24, "funding_source": "savings"},
        _us_complete_files(), skip_llm=True,
    )
    assert report.unanswered_questions == []


def test_consistency_fields_present_and_populated():
    # passport and national_visa_form both carry surname, given_names, and
    # nationality. The us_complete fixture has matching data across both, so
    # name_matches should have entries for those name fields and
    # inconsistencies should be empty.
    report = run_check(
        "US", {"age_at_enrollment": 24, "funding_source": "savings"},
        _us_complete_files(), skip_llm=True,
    )
    assert isinstance(report.inconsistencies, list)
    assert isinstance(report.name_matches, list)
    nm_fields = {e["field"] for e in report.name_matches}
    assert "surname" in nm_fields
    assert "given_names" in nm_fields
    assert report.inconsistencies == []
