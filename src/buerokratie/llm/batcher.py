"""Split fields into prompt-sized batches.

Reads LLM_BATCH_SIZE / LLM_CONTEXT_WINDOW from config so bumping the
window to 16384 stays a config-file edit.
"""
from __future__ import annotations

from typing import Iterator, Sequence

from .. import config
from ..deterministic import FieldForLLM
from . import prompts


def batch_fields(
    fields: Sequence[FieldForLLM],
    batch_size: int | None = None,
) -> Iterator[list[FieldForLLM]]:
    n = batch_size or config.LLM_BATCH_SIZE
    if n <= 0:
        raise ValueError("batch size must be positive")
    for i in range(0, len(fields), n):
        yield list(fields[i : i + n])


def is_within_budget(batch: Sequence[FieldForLLM]) -> bool:
    """Defensive check: reject a batch whose rendered prompt would risk
    leaving no room for the response inside the configured window."""
    user_tokens = prompts.estimate_tokens(prompts.render_user_prompt(batch))
    system_tokens = prompts.estimate_tokens(prompts.SYSTEM_PROMPT)
    # leave LLM_MAX_RESPONSE_TOKENS plus a safety margin for the response
    margin = 200
    needed = user_tokens + system_tokens + config.LLM_MAX_RESPONSE_TOKENS + margin
    return needed <= config.LLM_CONTEXT_WINDOW
