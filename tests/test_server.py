"""Flask API wrapper (python -m buerokratie.server)."""
import json
from pathlib import Path

import pytest

pytest.importorskip("flask")

from buerokratie import server  # noqa: E402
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


def test_unknown_country_is_400(client):
    resp = client.post("/guidance", json={"country": "XX"})
    assert resp.status_code == 400
    assert "error" in resp.get_json()
    resp = client.post("/check", data={"country": "XX"})
    assert resp.status_code == 400
