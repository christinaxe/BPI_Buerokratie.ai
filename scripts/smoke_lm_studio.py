"""One-shot LM Studio sanity check.

Exits non-zero if LM Studio isn't reachable, the model isn't loaded, or the
loaded context length is below what `config.py` requires. Otherwise issues
a tiny chat completion and prints the answer.

Usage:
    python scripts/smoke_lm_studio.py
"""
from __future__ import annotations

import sys

from buerokratie import config
from buerokratie.llm.client import LMStudioConfigError, verify_loaded_context_length


def main() -> int:
    try:
        loaded = verify_loaded_context_length()
    except LMStudioConfigError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 2
    print(f"OK   model {config.LLM_MODEL!r} loaded at context length {loaded}")

    from openai import OpenAI
    client = OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY)
    resp = client.chat.completions.create(
        model=config.LLM_MODEL,
        messages=[
            {"role": "system", "content": "Reply with exactly one word."},
            {"role": "user", "content": "Say: ready"},
        ],
        max_tokens=16,
        temperature=0.0,
    )
    answer = (resp.choices[0].message.content or "").strip()
    print(f"OK   chat completion returned: {answer!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
