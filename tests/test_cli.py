"""CLI entry point: flag parsing and the folder-convention path."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from buerokratie.__main__ import _parse_profile, main

FIXTURES = Path(__file__).parent / "fixtures" / "applications"


def test_parse_profile_coerces_types():
    p = _parse_profile([
        "age_at_enrollment=24",
        "funding_source=savings",
        "prior_eu_statutory_insurance=true",
    ])
    assert p == {
        "age_at_enrollment": 24,            # int
        "funding_source": "savings",        # string
        "prior_eu_statutory_insurance": True,  # bool
    }


def test_parse_profile_rejects_missing_equals():
    with pytest.raises(ValueError):
        _parse_profile(["age_at_enrollment"])


def test_main_folder_convention(tmp_path: Path, capsys):
    src = FIXTURES / "us_complete"
    manifest = json.loads((src / "manifest.json").read_text())
    for f in manifest["files"]:
        shutil.copy(src / f["path"], tmp_path / f"{f['doc_id']}.pdf")

    rc = main([
        str(tmp_path), "--country", "US",
        "--profile", "age_at_enrollment=24",
        "--profile", "funding_source=savings",
        "--skip-llm",
    ])
    assert rc == 0
    report = json.loads(capsys.readouterr().out)
    assert report["applicant_country"] == "US"
    assert report["missing_documents"] == []


def test_main_folder_without_country_errors(tmp_path: Path, capsys):
    (tmp_path / "passport.pdf").write_bytes(b"%PDF-")
    rc = main([str(tmp_path), "--skip-llm"])
    assert rc == 1
    assert "applicant_country" in capsys.readouterr().err
