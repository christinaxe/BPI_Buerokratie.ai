"""Local Flask API for web/index.html: python -m buerokratie.server"""
import json
import tempfile
from dataclasses import asdict
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory, session

from . import accounts
from .accounts import AccountError
from .classify import match_file
from .config import DEMO_DIR, MAX_UPLOAD_MB, PROJECT_ROOT, SECRET_KEY, SECURE_COOKIES
from .guidance import requirement_doc_groups
from .llm.client import LMStudioConfigError
from .manifest import ManifestError
from .pipeline import run_check, run_guidance
from .rules import load_country_rules

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config["SESSION_COOKIE_SECURE"] = SECURE_COOKIES
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
accounts.init_db()

# ValueError also covers RuleSchemaError and malformed profile JSON
_INPUT_ERRORS = (ManifestError, ValueError, FileNotFoundError, KeyError)

WEB_DIR = PROJECT_ROOT / "web"

_PROFILE_FIELDS = {"country", "target_date", "profile", "latest_guidance", "last_check", "provided_doc_ids"}


def _require_login(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user_id = session.get("user_id")
        if user_id and accounts.get_user_email(user_id):
            return fn(*args, **kwargs)
        # Either never logged in, or a stale cookie pointing at a user_id
        # that no longer exists (e.g. the DB was reset — SQLite on a
        # free-tier host with no persistent disk resets on every
        # redeploy/spin-down). Purge it so the client doesn't keep retrying
        # with a cookie that can never work.
        session.pop("user_id", None)
        return jsonify({"error": "Not logged in"}), 401
    return wrapper


@app.after_request
def cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


@app.errorhandler(413)
def too_large(_error):
    return jsonify({"error": f"Upload too large: the limit is {MAX_UPLOAD_MB} MB per request."}), 413


@app.route("/")
def index():
    # Serves the single-file frontend prototype so a deployed instance is
    # one service, not two coordinated ones; API_BASE in index.html is a
    # relative path for exactly this reason.
    return send_from_directory(WEB_DIR, "index.html")


_DEMO_SETS = {"clean", "broken"}


@app.route("/demo/<set_name>/<path:filename>")
def demo_file(set_name, filename):
    # send_from_directory only guards the filename segment against path
    # traversal; set_name picks the directory itself, so it needs its own
    # explicit allowlist.
    if set_name not in _DEMO_SETS:
        return jsonify({"error": "unknown demo set"}), 404
    return send_from_directory(DEMO_DIR / set_name, filename)


@app.route("/guidance", methods=["POST"])
def guidance():
    try:
        data = request.get_json()
        report = run_guidance(data["country"], data.get("profile", {}))
    except _INPUT_ERRORS as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(asdict(report))


@app.route("/check", methods=["POST"])
def check():
    try:
        country = request.form["country"]
        profile = json.loads(request.form.get("profile", "{}"))
        with tempfile.TemporaryDirectory() as tmpdir:
            files = []
            for doc_id in request.files:
                f = request.files[doc_id]
                # name by doc_id, never the client-supplied filename (path traversal)
                path = Path(tmpdir) / f"{Path(doc_id).name}{Path(f.filename or '').suffix}"
                f.save(path)
                files.append((path, doc_id))
            # run the plausibility LLM when LM Studio is reachable; fall back to
            # deterministic-only (no llm_findings) if it isn't, so the demo still works.
            try:
                report = run_check(country, profile, files, skip_llm=False)
            except LMStudioConfigError:
                report = run_check(country, profile, files, skip_llm=True)
    except _INPUT_ERRORS as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(asdict(report))


@app.route("/classify", methods=["POST"])
def classify():
    try:
        country = request.form["country"]
        profile = json.loads(request.form.get("profile", "{}"))
        requirement_ids = set(json.loads(request.form.get("requirement_ids", "[]")))
        rules = load_country_rules(country)
        groups = {
            req_id: docs
            for req_id, docs in requirement_doc_groups(rules, profile).items()
            if req_id in requirement_ids
        }
        matches = {}
        with tempfile.TemporaryDirectory() as tmpdir:
            for key in request.files:
                f = request.files[key]
                # name by key, never the client-supplied filename (path traversal)
                path = Path(tmpdir) / f"{Path(key).name}{Path(f.filename or '').suffix}"
                f.save(path)
                match = match_file(groups, path)
                matches[key] = {
                    "filename": f.filename,
                    "requirement_id": match.requirement_id if match else None,
                    "doc_id": match.doc_ids[0] if match else None,
                }
                if match:
                    # False when several document types look identical, so
                    # the user should confirm which one this is
                    matches[key]["type_certain"] = len(match.doc_ids) == 1
    except _INPUT_ERRORS as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"matches": matches})


@app.route("/api/signup", methods=["POST"])
def signup():
    data = request.get_json(force=True, silent=True) or {}
    try:
        user_id = accounts.create_user(data.get("email", ""), data.get("password", ""))
    except AccountError as e:
        return jsonify({"error": str(e)}), 400
    session["user_id"] = user_id
    return jsonify({"email": accounts.get_user_email(user_id)}), 201


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(force=True, silent=True) or {}
    try:
        user_id = accounts.authenticate(data.get("email", ""), data.get("password", ""))
    except AccountError as e:
        return jsonify({"error": str(e)}), 401
    session["user_id"] = user_id
    return jsonify({"email": accounts.get_user_email(user_id), **(accounts.get_profile(user_id) or {})})


@app.route("/api/logout", methods=["POST"])
def logout():
    session.pop("user_id", None)
    return jsonify({})


@app.route("/api/me")
def me():
    user_id = session.get("user_id")
    if user_id:
        email = accounts.get_user_email(user_id)
        if email:
            return jsonify({"email": email, **(accounts.get_profile(user_id) or {})})
        session.pop("user_id", None)  # stale cookie — user no longer exists
    return jsonify({"user": None})


@app.route("/api/profile/save", methods=["POST"])
@_require_login
def save_profile():
    data = request.get_json(force=True, silent=True) or {}
    fields = {k: v for k, v in data.items() if k in _PROFILE_FIELDS}
    accounts.save_profile(session["user_id"], **fields)
    return jsonify({})


@app.route("/api/profile/clear", methods=["POST"])
@_require_login
def clear_profile():
    accounts.clear_profile(session["user_id"])
    return jsonify({})


if __name__ == "__main__":
    app.run(port=5001, debug=True)
