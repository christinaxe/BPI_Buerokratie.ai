"""Prompt construction for the LLM layer.

Kept compact on purpose — we have an 8192-token context window and the
per-field rule snippets need to leave room for the response. See
docs/design-decisions.md #15 ("LLM context budget & batch size").
"""
from __future__ import annotations

import json
from typing import Sequence

from ..deterministic import FieldForLLM

SYSTEM_PROMPT = (
    "You are a meticulous reviewer of German student-visa application documents. "
    "For each filled-in field you receive, judge whether the value looks "
    "plausible and well-formed. Reply with STRICT JSON only — no prose, no "
    "markdown fences, no preamble. Schema:\n"
    '{"results": [\n'
    '  {"field_id": "<id you were given>",\n'
    '   "verdict": "ok" | "suspicious" | "invalid",\n'
    '   "explanation": "<one short sentence>",\n'
    '   "suggestion": "<short actionable suggestion, or empty string>"}\n'
    ']}\n'
    "Use 'ok' if the value is clearly plausible, 'suspicious' if it is "
    "unusual but not clearly wrong, 'invalid' if it violates the stated "
    "rule. Keep explanations under 25 words."
)


def render_user_prompt(batch: Sequence[FieldForLLM]) -> str:
    """One JSON-ish payload per batch — easy for the model to follow."""
    payload = {
        "fields": [
            {
                "field_id": f.field_id,
                "document": f.doc_label,
                "field_label": f.field_label,
                "value": f.value,
                "expected_pattern": f.expected_pattern or "",
                "notes": f.notes or "",
            }
            for f in batch
        ]
    }
    return (
        "Review each field below. Return ONE JSON object matching the "
        "schema in the system message. Do not wrap it in markdown.\n\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )


def estimate_tokens(text: str) -> int:
    """Cheap chars/4 heuristic — accurate enough for a sanity-check budget.

    Gemma's tokenizer differs from tiktoken, and a real tokenizer is a heavy
    dep for a PoC. The 4× ratio is conservative for English text.
    """
    return max(1, len(text) // 4)
