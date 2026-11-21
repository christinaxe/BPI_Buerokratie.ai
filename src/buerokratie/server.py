"""Local Flask API for web/index.html: python -m buerokratie.server"""
import json
import tempfile
from dataclasses import asdict
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from .classify import classify_file
from .config import PROJECT_ROOT
from .guidance import requirement_doc_groups
from .llm.client import LMStudioConfigError
from .manifest import ManifestError
from .pipeline import run_check, run_guidance
from .rules import load_country_rules

app = Flask(__name__)

# ValueError also covers RuleSchemaError and malformed profile JSON
_INPUT_ERRORS = (ManifestError, ValueError, FileNotFoundError, KeyError)

WEB_DIR = PROJECT_ROOT / "web"


@app.after_request
def cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


@app.route("/")
def index():
    # Serves the single-file frontend prototype so a deployed instance is
    # one service, not two coordinated ones; API_BASE in index.html is a
    # relative path for exactly this reason.
    return send_from_directory(WEB_DIR, "index.html")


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
                req_id = classify_file(groups, path)
                doc_id = groups[req_id][0].id if req_id else None
                matches[key] = {
                    "filename": f.filename,
                    "requirement_id": req_id,
                    "doc_id": doc_id,
                }
    except _INPUT_ERRORS as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"matches": matches})


if __name__ == "__main__":
    app.run(port=5001, debug=True)
