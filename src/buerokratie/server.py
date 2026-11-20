"""Local Flask API for web/index.html: python -m buerokratie.server"""
import json
import tempfile
from dataclasses import asdict
from pathlib import Path

from flask import Flask, jsonify, request

from .llm.client import LMStudioConfigError
from .manifest import ManifestError
from .pipeline import run_check, run_guidance

app = Flask(__name__)

# ValueError also covers RuleSchemaError and malformed profile JSON
_INPUT_ERRORS = (ManifestError, ValueError, FileNotFoundError, KeyError)


@app.after_request
def cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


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


if __name__ == "__main__":
    app.run(port=5001, debug=True)
