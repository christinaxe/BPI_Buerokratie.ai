"""LLM client tests using an injected fake completion function.

No network. A live LM Studio test lives in test_llm_real.py and is opt-in
via the RUN_LM_STUDIO_TESTS env var.
"""
from __future__ import annotations

import json
from typing import Sequence

import pytest

from buerokratie.deterministic import FieldForLLM
from buerokratie.llm.client import LLMClient, LLMFinding


def _field(doc_id: str, field_id: str, value: str = "Smith") -> FieldForLLM:
    return FieldForLLM(
        doc_id=doc_id, doc_label=doc_id.title(),
        field_id=field_id, field_label=field_id.replace("_", " ").title(),
        value=value, expected_pattern=None, notes=None,
    )


def _fake(return_value):
    """Returns a completion_fn that yields `return_value` (str or callable)."""
    def fn(system: str, user: str) -> str:
        return return_value(user) if callable(return_value) else return_value
    return fn


def test_happy_path_parses_results():
    fields = [_field("passport", "surname"), _field("passport", "given_names")]
    payload = json.dumps({
        "results": [
            {"field_id": "surname", "verdict": "ok",
             "explanation": "Standard name.", "suggestion": ""},
            {"field_id": "given_names", "verdict": "ok",
             "explanation": "Looks fine.", "suggestion": ""},
        ]
    })
    client = LLMClient(completion_fn=_fake(payload))
    findings = client.evaluate(fields)
    assert {f.field_id for f in findings} == {"surname", "given_names"}
    assert all(f.verdict == "ok" for f in findings)


def test_repairs_json_wrapped_in_prose():
    fields = [_field("passport", "surname")]
    wrapped = (
        "Here is the JSON you asked for:\n"
        '{"results": [{"field_id": "surname", "verdict": "suspicious",'
        ' "explanation": "Single-letter surname is unusual.", "suggestion": "Confirm."}]}\n'
        "Hope this helps!"
    )
    client = LLMClient(completion_fn=_fake(wrapped))
    findings = client.evaluate(fields)
    assert findings[0].verdict == "suspicious"


def test_unparseable_marks_batch_as_parse_error():
    fields = [_field("passport", "surname"), _field("passport", "given_names")]
    client = LLMClient(completion_fn=_fake("totally not json"))
    findings = client.evaluate(fields)
    assert all(f.verdict == "llm_parse_error" for f in findings)
    assert {f.field_id for f in findings} == {"surname", "given_names"}


def test_missing_field_in_response_gets_parse_error_record():
    fields = [_field("passport", "surname"), _field("passport", "given_names")]
    partial = json.dumps({
        "results": [
            {"field_id": "surname", "verdict": "ok",
             "explanation": "ok", "suggestion": ""}
        ]
    })
    client = LLMClient(completion_fn=_fake(partial))
    findings = client.evaluate(fields)
    by_id = {f.field_id: f for f in findings}
    assert by_id["surname"].verdict == "ok"
    assert by_id["given_names"].verdict == "llm_parse_error"


def test_completion_exception_marks_batch_as_parse_error():
    fields = [_field("passport", "surname")]

    def boom(system: str, user: str) -> str:
        raise RuntimeError("network down")

    client = LLMClient(completion_fn=boom)
    findings = client.evaluate(fields)
    assert findings[0].verdict == "llm_parse_error"
    assert "network down" in findings[0].explanation


def test_empty_input_returns_empty():
    client = LLMClient(completion_fn=_fake("won't be called"))
    assert client.evaluate([]) == []


def test_batching_splits_across_multiple_completion_calls(monkeypatch):
    fields = [_field("passport", f"f{i}") for i in range(12)]
    calls = []

    def collecting_fn(system: str, user: str) -> str:
        calls.append(user)
        # answer "ok" for every field whose id appears in the prompt
        payload = json.loads(user[user.index("{"):])
        results = [
            {"field_id": f["field_id"], "verdict": "ok",
             "explanation": "", "suggestion": ""}
            for f in payload["fields"]
        ]
        return json.dumps({"results": results})

    client = LLMClient(completion_fn=collecting_fn)
    findings = client.evaluate(fields)
    assert len(findings) == 12
    # 12 fields / batch size 5 = 3 batches
    assert len(calls) == 3
