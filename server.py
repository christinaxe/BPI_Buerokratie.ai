from flask import Flask, request, jsonify
from buerokratie.pipeline import run_guidance, run_check
from buerokratie.llm.client import LMStudioConfigError
from dataclasses import asdict
import tempfile, os, json

app = Flask(__name__)

@app.after_request
def cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp

@app.route("/guidance", methods=["POST"])
def guidance():
    data = request.get_json()
    report = run_guidance(data["country"], data.get("profile", {}))
    return jsonify(asdict(report))

@app.route("/check", methods=["POST"])
def check():
    country = request.form["country"]
    profile = json.loads(request.form.get("profile", "{}"))
    tmpdir = tempfile.mkdtemp()
    files = []
    for key in request.files:
        f = request.files[key]
        path = os.path.join(tmpdir, f.filename)
        f.save(path)
        files.append((path, key))
    # run the plausibility LLM when LM Studio is reachable; fall back to
    # deterministic-only (no llm_findings) if it isn't, so the demo still works.
    try:
        report = run_check(country, profile, files, skip_llm=False)
    except LMStudioConfigError:
        report = run_check(country, profile, files, skip_llm=True)
    return jsonify(asdict(report))

if __name__ == "__main__":
    app.run(port=5001, debug=True)