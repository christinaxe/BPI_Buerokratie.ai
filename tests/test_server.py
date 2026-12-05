"""Flask API wrapper (python -m buerokratie.server)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("flask")

from buerokratie import server  # noqa: E402
from buerokratie.config import PROJECT_ROOT  # noqa: E402
from buerokratie.llm.client import LMStudioConfigError  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "applications"
PROFILE = {"age_at_enrollment": 24, "funding_source": "savings"}


@pytest.fixture
def client():
    return server.app.test_client()


def _us_complete_form():
    d = FIXTURES / "us_complete"
    manifest = json.loads((d / "manifest.json").read_text())
    form = {"country": "US", "profile": json.dumps(PROFILE)}
    for f in manifest["files"]:
        form[f["doc_id"]] = ((d / f["path"]).open("rb"), f["path"])
    return form


def test_guidance_ok(client):
    resp = client.post("/guidance", json={"country": "US", "profile": PROFILE})
    assert resp.status_code == 200
    assert resp.get_json()["requirements"]


def test_check_falls_back_to_deterministic_without_llm(client, monkeypatch):
    calls = []
    real = server.run_check

    def fake(country, profile, files, *, skip_llm):
        calls.append(skip_llm)
        if not skip_llm:
            raise LMStudioConfigError("not running")
        return real(country, profile, files, skip_llm=True)

    monkeypatch.setattr(server, "run_check", fake)
    resp = client.post("/check", data=_us_complete_form())
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["missing_documents"] == []
    assert body["document_labels"]["passport"] == "Passport (bio page)"
    assert calls == [False, True]


def test_classify_matches_open_requirements(client):
    d = FIXTURES / "us_complete"
    requirement_ids = [
        "admission_letter", "biometric_photos", "health_insurance",
        "proof_of_funds", "proof_of_german_residence",
        "residence_permit_fee", "valid_passport", "visa_application_form",
    ]
    form = {
        "country": "US",
        "profile": json.dumps(PROFILE),
        "requirement_ids": json.dumps(requirement_ids),
        "f0": ((d / "admission_letter.pdf").open("rb"), "admission_letter.pdf"),
        "f1": ((d / "passport.pdf").open("rb"), "passport.pdf"),
        "f2": ((d / "biometric_photos.pdf").open("rb"), "biometric_photos.pdf"),
    }
    resp = client.post("/classify", data=form)
    assert resp.status_code == 200
    matches = resp.get_json()["matches"]
    assert matches["f0"] == {
        "filename": "admission_letter.pdf",
        "requirement_id": "admission_letter",
        "doc_id": "admission_letter",
        "type_certain": True,
    }
    assert matches["f1"] == {
        "filename": "passport.pdf",
        "requirement_id": "valid_passport",
        "doc_id": "passport",
        "type_certain": True,
    }
    assert matches["f2"] == {
        "filename": "biometric_photos.pdf",
        "requirement_id": None,
        "doc_id": None,
    }


def test_classify_ignores_requirements_not_passed_as_open(client):
    # a file that would match admission_letter is ignored when that
    # requirement isn't in requirement_ids (e.g. already uploaded)
    d = FIXTURES / "us_complete"
    form = {
        "country": "US",
        "profile": json.dumps(PROFILE),
        "requirement_ids": json.dumps(["valid_passport"]),
        "f0": ((d / "admission_letter.pdf").open("rb"), "admission_letter.pdf"),
    }
    resp = client.post("/classify", data=form)
    assert resp.status_code == 200
    assert resp.get_json()["matches"]["f0"] == {
        "filename": "admission_letter.pdf",
        "requirement_id": None,
        "doc_id": None,
    }


def test_demo_file_serves_known_set(client):
    resp = client.get("/demo/clean/manifest.json")
    assert resp.status_code == 200
    manifest = resp.get_json()
    assert manifest["applicant_country"] == "TR"
    assert manifest["files"]

    resp = client.get(f"/demo/clean/{manifest['files'][0]['path']}")
    assert resp.status_code == 200
    assert resp.data[:4] == b"%PDF"


def test_demo_file_rejects_unknown_set(client):
    resp = client.get("/demo/bogus/manifest.json")
    assert resp.status_code == 404


def test_demo_file_rejects_path_traversal(client):
    resp = client.get("/demo/clean/../../../pyproject.toml")
    assert resp.status_code == 404


def test_unknown_country_is_400(client):
    resp = client.post("/guidance", json={"country": "XX"})
    assert resp.status_code == 400
    assert "error" in resp.get_json()
    resp = client.post("/check", data={"country": "XX"})
    assert resp.status_code == 400
    resp = client.post("/classify", data={"country": "XX"})
    assert resp.status_code == 400


def test_oversized_upload_is_rejected_with_a_readable_message(client, monkeypatch):
    monkeypatch.setitem(server.app.config, "MAX_CONTENT_LENGTH", 100)
    resp = client.post("/check", data=_us_complete_form())
    assert resp.status_code == 413
    assert "too large" in resp.get_json()["error"]


@pytest.mark.parametrize("value", ["", None], ids=["empty", "unset"])
def test_secret_key_is_never_empty_or_a_published_default(value):
    env = {k: v for k, v in os.environ.items() if k != "BK_SECRET_KEY"}
    env["PYTHONPATH"] = str(PROJECT_ROOT / "src")
    if value is not None:
        env["BK_SECRET_KEY"] = value
    code = "from buerokratie.config import SECRET_KEY; print(SECRET_KEY)"
    first, second = (
        subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                       text=True, check=True).stdout.strip()
        for _ in range(2)
    )
    assert len(first) >= 32 and first != second
