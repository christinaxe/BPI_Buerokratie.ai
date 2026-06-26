# Sample outputs — Path 2 contract

| file | how to read it |
| --- | --- |
| `path2_review.broken.json` | deterministic (`--skip-llm`); every problem list populated |
| `path2_review.clean.json`  | deterministic; the all-pass shape |
| `path2_review.clean.llm.json` | LLM on; shows a real `llm_findings`. Non-reproducible (model output varies), needs LM Studio. |



## Field notes

Fields whose shape isn't obvious from the sample JSON:

- `extraction_errors` — empty in all samples (nothing failed to parse). Shape: `{ "doc_id": "passport", "error": "..." }`
- `unanswered_questions` — empty here; a list of plain strings, e.g. `"funding_source"`.
- `inconsistencies` / `name_matches` — same shape, differ only by `confidence`: `inconsistencies` are `high` (blocking), `name_matches` are `advisory` (informational; `match` or `mismatch`).