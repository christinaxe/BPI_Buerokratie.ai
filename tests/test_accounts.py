"""Flask API wrapper — accounts (signup/login/logout/me/profile save+clear)."""
import pytest

pytest.importorskip("flask")

from buerokratie import accounts, server  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Each test gets its own throwaway SQLite file so tests never share
    # state or touch the real buerokratie.db.
    monkeypatch.setattr(accounts, "DB_PATH", str(tmp_path / "test.db"))
    accounts.init_db()
    return server.app.test_client()


def _signup(client, email="alice@example.com", password="correct horse"):
    return client.post("/api/signup", json={"email": email, "password": password})


def test_signup_sets_session_and_returns_email(client):
    resp = _signup(client)
    assert resp.status_code == 201
    assert resp.get_json() == {"email": "alice@example.com"}
    assert client.get("/api/me").get_json()["email"] == "alice@example.com"


def test_signup_duplicate_email_is_400(client):
    _signup(client)
    resp = _signup(client)
    assert resp.status_code == 400
    assert "error" in resp.get_json()


def test_signup_email_is_case_insensitive(client):
    _signup(client, email="Alice@Example.com")
    resp = _signup(client, email="alice@example.com")
    assert resp.status_code == 400


def test_login_success(client):
    _signup(client)
    client.post("/api/logout")
    resp = client.post("/api/login", json={"email": "alice@example.com", "password": "correct horse"})
    assert resp.status_code == 200
    assert resp.get_json()["email"] == "alice@example.com"


def test_login_wrong_password_is_401(client):
    _signup(client)
    resp = client.post("/api/login", json={"email": "alice@example.com", "password": "wrong"})
    assert resp.status_code == 401
    assert "error" in resp.get_json()


def test_login_unknown_email_is_401(client):
    resp = client.post("/api/login", json={"email": "nobody@example.com", "password": "x"})
    assert resp.status_code == 401


def test_me_when_logged_out(client):
    resp = client.get("/api/me")
    assert resp.status_code == 200
    assert resp.get_json() == {"user": None}


def test_logout_clears_session(client):
    _signup(client)
    client.post("/api/logout")
    assert client.get("/api/me").get_json() == {"user": None}
    resp = client.post("/api/profile/save", json={"country": "US"})
    assert resp.status_code == 401


def test_profile_save_requires_login(client):
    resp = client.post("/api/profile/save", json={"country": "US"})
    assert resp.status_code == 401
    assert "error" in resp.get_json()


def test_profile_save_and_resume_round_trip(client):
    _signup(client)
    guidance = {"requirements": [], "process_steps": [], "unanswered_questions": []}
    resp = client.post("/api/profile/save", json={
        "country": "US",
        "target_date": "March 2026",
        "profile": {"age_at_enrollment": 24},
        "latest_guidance": guidance,
    })
    assert resp.status_code == 200

    me = client.get("/api/me").get_json()
    assert me["country"] == "US"
    assert me["target_date"] == "March 2026"
    assert me["profile"] == {"age_at_enrollment": 24}
    assert me["latest_guidance"] == guidance
    assert me["provided_doc_ids"] == []


def test_profile_save_is_a_partial_update(client):
    _signup(client)
    client.post("/api/profile/save", json={"country": "US"})
    client.post("/api/profile/save", json={"target_date": "June 2026"})
    me = client.get("/api/me").get_json()
    assert me["country"] == "US"
    assert me["target_date"] == "June 2026"


def test_profile_clear_resets_saved_state(client):
    _signup(client)
    client.post("/api/profile/save", json={"country": "US", "profile": {"a": 1}})
    resp = client.post("/api/profile/clear")
    assert resp.status_code == 200
    me = client.get("/api/me").get_json()
    assert me["country"] is None
    assert me["profile"] == {}


def test_profile_clear_requires_login(client):
    resp = client.post("/api/profile/clear")
    assert resp.status_code == 401


def test_profile_save_rejects_stale_session_after_user_deleted(client):
    # Simulates what happens on a host with no persistent disk (e.g. a
    # free-tier Render deploy): the SQLite file resets on redeploy/spin-down,
    # but a browser can still be holding an old, now-dangling session cookie.
    _signup(client)
    with accounts._connect() as conn:
        conn.execute("DELETE FROM users")
    resp = client.post("/api/profile/save", json={"country": "US"})
    assert resp.status_code == 401
    assert "error" in resp.get_json()


def test_me_clears_stale_session(client):
    _signup(client)
    with accounts._connect() as conn:
        conn.execute("DELETE FROM users")
    assert client.get("/api/me").get_json() == {"user": None}
