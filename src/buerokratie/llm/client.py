"""LLM client wrapping the OpenAI SDK pointed at LM Studio.

A `completion_fn` can be injected so tests don't need a live server. The
default checks LM Studio's loaded context length on first real call and
refuses to proceed if it's smaller than `LLM_CONTEXT_WINDOW`.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

import urllib.error
import urllib.request

from .. import config
from ..deterministic import FieldForLLM
from . import batcher, prompts


@dataclass(frozen=True)
class LLMFinding:
    doc_id: str
    field_id: str
    verdict: str           # "ok" | "suspicious" | "invalid" | "llm_parse_error"
    explanation: str
    suggestion: str


CompletionFn = Callable[[str, str], str]
# (system_prompt, user_prompt) -> raw assistant text


class LMStudioConfigError(RuntimeError):
    """Raised when LM Studio is not configured the way we expect."""


def verify_loaded_context_length(min_length: int = config.LLM_CONTEXT_WINDOW) -> int:
    """Hit LM Studio's `/api/v0/models`, return the loaded context length
    for the configured model. Raises if the server is unreachable, the model
    isn't loaded, or the loaded length is too small.
    """
    try:
        with urllib.request.urlopen(config.LLM_MODELS_URL, timeout=5) as r:
            data = json.loads(r.read())
    except (urllib.error.URLError, TimeoutError) as e:
        raise LMStudioConfigError(
            f"can't reach LM Studio at {config.LLM_MODELS_URL}. "
            "Is it running with the local server enabled? See docs/TECHNICAL.md, "
            "'Configuration' section."
        ) from e

    for m in data.get("data", []):
        if m.get("id") == config.LLM_MODEL:
            if m.get("state") != "loaded":
                raise LMStudioConfigError(
                    f"model {config.LLM_MODEL!r} is listed but not loaded "
                    f"(state={m.get('state')!r}). Load it in LM Studio."
                )
            loaded = int(m.get("loaded_context_length") or 0)
            if loaded < min_length:
                raise LMStudioConfigError(
                    f"model {config.LLM_MODEL!r} is loaded at context length "
                    f"{loaded} but the pipeline needs >= {min_length}. "
                    "Reload the model in LM Studio with a larger context "
                    "length (see docs/TECHNICAL.md, 'Configuration')."
                )
            return loaded
    raise LMStudioConfigError(
        f"model {config.LLM_MODEL!r} not in LM Studio's loaded models list."
    )


def _real_openai_completion(system_prompt: str, user_prompt: str) -> str:
    """Default completion path — talks to LM Studio via the openai SDK."""
    from openai import OpenAI  # local import keeps tests fake-only by default
    client = OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY)
    resp = client.chat.completions.create(
        model=config.LLM_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        max_tokens=config.LLM_MAX_RESPONSE_TOKENS,
        temperature=config.LLM_TEMPERATURE,
    )
    return resp.choices[0].message.content or ""


_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


def _parse_response(raw: str) -> Optional[list[dict]]:
    """Strict JSON first, then one tolerant repair pass. Returns None if both fail."""
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        m = _JSON_OBJECT_RE.search(raw)
        if not m:
            return None
        try:
            parsed = json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
    if not isinstance(parsed, dict):
        return None
    results = parsed.get("results")
    if not isinstance(results, list):
        return None
    return results


class LLMClient:
    """Evaluates non-empty fields via the LM Studio chat completion API.

    Inject `completion_fn` to swap in a fake for tests. The default checks
    LM Studio's context length on first real call so accidental misconfig
    fails loudly instead of silently truncating prompts.
    """

    def __init__(
        self,
        completion_fn: Optional[CompletionFn] = None,
        verify_context: Optional[bool] = None,
    ) -> None:
        # default to the config flag; only LM Studio supports the check, so it
        # can be disabled (BK_LLM_VERIFY_CONTEXT=0) for external backends.
        if verify_context is None:
            verify_context = config.LLM_VERIFY_CONTEXT
        self._completion = completion_fn or _real_openai_completion
        self._verify_context = verify_context and completion_fn is None
        self._verified = False

    def evaluate(self, fields: Sequence[FieldForLLM]) -> list[LLMFinding]:
        if not fields:
            return []
        if self._verify_context and not self._verified:
            verify_loaded_context_length()
            self._verified = True

        findings: list[LLMFinding] = []
        # map field_id -> doc_id so we can stitch results back per batch.
        # field_id alone is not globally unique (e.g. surname can appear in
        # multiple docs), so we key (doc_id, field_id) inside each batch.
        for batch in batcher.batch_fields(fields):
            if not batcher.is_within_budget(batch):
                # this shouldn't happen at batch_size=5, but be loud if it does
                findings.extend(
                    _parse_error_findings(batch, "batch exceeds token budget")
                )
                continue
            findings.extend(self._evaluate_batch(batch))
        return findings

    def _evaluate_batch(self, batch: list[FieldForLLM]) -> list[LLMFinding]:
        user = prompts.render_user_prompt(batch)
        try:
            raw = self._completion(prompts.SYSTEM_PROMPT, user)
        except Exception as e:
            return _parse_error_findings(batch, f"completion failed: {e}")

        results = _parse_response(raw)
        if results is None:
            return _parse_error_findings(batch, "could not parse JSON response")

        # build a lookup by field_id within this batch
        batch_by_fid: dict[str, FieldForLLM] = {f.field_id: f for f in batch}
        findings: list[LLMFinding] = []
        seen: set[str] = set()
        for r in results:
            if not isinstance(r, dict):
                continue
            fid = r.get("field_id")
            if not isinstance(fid, str) or fid not in batch_by_fid:
                continue
            seen.add(fid)
            source = batch_by_fid[fid]
            findings.append(
                LLMFinding(
                    doc_id=source.doc_id,
                    field_id=fid,
                    verdict=str(r.get("verdict") or "ok"),
                    explanation=str(r.get("explanation") or ""),
                    suggestion=str(r.get("suggestion") or ""),
                )
            )

        # anything the model dropped → mark as parse error so the report is honest
        for f in batch:
            if f.field_id not in seen:
                findings.append(
                    LLMFinding(
                        doc_id=f.doc_id, field_id=f.field_id,
                        verdict="llm_parse_error",
                        explanation="model did not return a result for this field",
                        suggestion="",
                    )
                )
        return findings


def _parse_error_findings(batch: Sequence[FieldForLLM], message: str) -> list[LLMFinding]:
    return [
        LLMFinding(
            doc_id=f.doc_id, field_id=f.field_id,
            verdict="llm_parse_error",
            explanation=message,
            suggestion="",
        )
        for f in batch
    ]
