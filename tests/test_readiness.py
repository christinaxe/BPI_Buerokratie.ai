"""Tests for the readiness score, which lives in web/index.html.

``computeReadiness`` is cut out of the page and run in a JavaScript shell:
Node where available (as in CI), else the one built into macOS.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from buerokratie.config import PROJECT_ROOT

_MACOS_JSC = Path(
    "/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc"
)
JS = shutil.which("node") or (str(_MACOS_JSC) if _MACOS_JSC.exists() else None)

pytestmark = pytest.mark.skipif(JS is None, reason="no JavaScript runtime")


def score(check, uploaded=8, total=8):
    page = (PROJECT_ROOT / "web" / "index.html").read_text(encoding="utf-8")
    source = re.search(r"^function computeReadiness\(.*?^}", page, re.S | re.M).group(0)
    call = f"computeReadiness({json.dumps(check)}, {uploaded}, {total})"
    script = f"{source}\n(typeof print === 'function' ? print : console.log)(JSON.stringify({call}));"
    out = subprocess.run([JS, "-e", script], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_clean_application_is_ready():
    r = score({})
    assert (r["final"], r["verdict"]) == (100, "Ready to apply")


@pytest.mark.parametrize("check", [
    {"inconsistencies": [{}]},
    {"missing_documents": ["passport"]},
    {"empty_fields": [{}]},
    {"extraction_errors": [{}]},
    {"llm_findings": [{"verdict": "invalid"}]},
], ids=["conflict", "missing", "empty", "unreadable", "invalid"])
def test_one_hard_problem_blocks_ready(check):
    r = score(check)
    assert r["final"] == 79
    assert r["verdict"] == "Almost ready"


def test_advisory_findings_do_not_block():
    r = score({
        "llm_findings": [{"verdict": "suspicious"}],
        "name_matches": [{"verdict": "mismatch"}],
    })
    assert r["verdict"] == "Ready to apply"


def test_cap_does_not_raise_a_low_score():
    r = score({"inconsistencies": [{}] * 5}, uploaded=2)
    assert r["final"] == 25
    assert r["verdict"] == "Needs attention"
