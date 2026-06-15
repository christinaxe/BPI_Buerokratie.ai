# PLAN — buerokratie.ai PoC

## Context

A local-only PoC that takes a student's German visa application (a folder of
PDFs/scans) and produces a report of what is missing or wrong. Two layers:

1. A **deterministic** layer (no LLM) — checks required-doc presence per
   country and whether each expected field is filled or empty.
2. An **LLM** layer (Gemma 4 e4b via LM Studio) — runs **only on non-empty
   fields** to judge plausibility and produce a short explanation + suggestion.

Goal of this first session: a runnable skeleton that exercises end-to-end (a)
the deterministic decision logic and (b) a real call to Gemma through LM
Studio. Completeness (full OCR, more countries) is explicitly deferred.

## Environment findings (relevant constraints)

- Working directory `/Users/robertgreene/uni_dev/BIPM_SS26/buerokratie.ai` is
  empty. Greenfield.
- Only system Python 3.9.6 (Apple) and Homebrew Python 3.10 are installed.
  Python 3.9 is too old for modern type-hint ergonomics and several
  PDF/OCR libs prefer 3.10+. Recommend `brew install python@3.11` and a
  project venv pinned to 3.11.
- Tesseract is **not installed**. Homebrew is. One-line install when we get
  to the OCR step: `brew install tesseract poppler` (poppler is required by
  `pdf2image` for PDF→image rasterisation).
- LM Studio on `http://localhost:1234` is **up and reachable**.
  `google/gemma-4-e4b` is loaded (Q4_K_M, gemma4 arch) and a 2-token chat
  completion round-trips successfully (~25 prompt tokens in, "Ready" back).
- **`loaded_context_length` is currently 4096**, not the 8192 the brief
  calls for. This is set when the model is loaded in the LM Studio UI and
  cannot be changed from the Python client. We need to reload the model
  at 8192 before running the LLM layer. See the setup section below.

## Project layout

```
buerokratie.ai/
├── PLAN.md                       # this file, copied into the repo
├── README.md                     # quickstart + demo-day setup
├── pyproject.toml                # deps, ruff/pytest config
├── .gitignore                    # MUST include CLAUDE.md, .claude/, .venv/, *.pdf in fixtures? no — fixtures committed
├── config.py                     # LLM endpoint, model, window, batch size
├── rules/
│   ├── us.yaml                   # US-citizen rule set (data, not code)
│   └── in.yaml                   # India-citizen rule set
├── src/buerokratie/
│   ├── __init__.py
│   ├── pipeline.py               # orchestrates determ → LLM → report
│   ├── rules.py                  # load + validate YAML rule files
│   ├── manifest.py               # load applicant's manifest.json
│   ├── deterministic.py          # missing-doc + empty-field checks
│   ├── report.py                 # final dataclass + JSON serializer
│   ├── extract/
│   │   ├── __init__.py           # dispatch by declared source_type
│   │   ├── pdf_form.py           # AcroForm via pypdf
│   │   ├── pdf_text.py           # pdfplumber for flat-text PDFs
│   │   └── ocr.py                # pytesseract + pdf2image (added later)
│   └── llm/
│       ├── __init__.py
│       ├── client.py             # OpenAI-compatible client → LM Studio
│       ├── prompts.py            # rule snippets + JSON-output instructions
│       └── batcher.py            # field → batch packing under token budget
├── tests/
│   ├── fixtures/
│   │   ├── applications/
│   │   │   ├── us_complete/
│   │   │   ├── us_missing_passport/
│   │   │   └── in_empty_fields/
│   │   └── generate_fixtures.py  # builds synthetic PDFs via reportlab
│   ├── test_rules.py
│   ├── test_deterministic.py
│   ├── test_extract_pdf_form.py
│   ├── test_llm_batcher.py
│   └── test_llm_client_fake.py   # uses a fake client; real call is opt-in
└── scripts/
    └── smoke_lm_studio.py        # tiny test completion against real LM Studio
```

Each module has one job. The `pipeline.py` glue is the only place that knows
about all the others, which keeps everything else independently testable.

## Resolved open decisions (recommendation + one-line rationale)

### 1. Country-requirements schema — **YAML, one file per country in `rules/`**
Human-editable so the rules colleague can maintain without touching Python.
Schema (validated on load):

```yaml
country: US
documents:
  - id: passport
    label: "Passport (bio page)"
    source_type: digital_pdf | scanned_pdf | image
    required: true
    fields:
      - id: surname
        label: "Surname"
        required: true
        expected_pattern: "^[A-Z][A-Za-z\\-' ]+$"   # optional regex hint
      - id: date_of_birth
        label: "Date of birth"
        required: true
        expected_pattern: "^\\d{4}-\\d{2}-\\d{2}$"
    notes: "free text shown to user if missing"

  - id: financial_proof
    label: "Proof of financial means"
    required: true
    one_of:                                          # alternates accepted
      - blocked_account_confirmation
      - sponsor_letter_plus_bank_statement
```

`one_of` lets the colleague encode "any of these documents satisfies the
requirement" without re-writing the engine. We validate schemas with a
hand-written checker (no jsonschema dep needed) — 40 lines, clearer for a PoC.

### 2. File → document mapping — **user-declared `manifest.json`**
Simplest defensible choice. Each applicant folder contains:

```json
{
  "applicant_country": "US",
  "files": [
    {"path": "passport.pdf", "doc_id": "passport"},
    {"path": "transcript.pdf", "doc_id": "academic_transcript"}
  ]
}
```

Filename conventions are brittle; ML-based classification is overkill for a
PoC. A two-line manifest is unambiguous and lets the eval fixtures be
fully self-describing. (Alternatives: filename prefix rules — rejected as
fragile; LLM classifier — rejected as wasteful for the deterministic path.)

### 3. PDF field extraction — **declared source_type, fall through digital→OCR**
Each document's `source_type` in the rule file tells the extractor which
strategy to try first:

- `digital_pdf` → try AcroForm via **pypdf** (`get_form_text_fields`). If no
  form fields present, fall back to **pdfplumber** to read text from the
  field's named region.
- `scanned_pdf` → straight to OCR (added in step 6 of the build sequence).
- `image` → straight to OCR.

Each per-doc extraction returns a `dict[field_id, raw_value | None]` so
downstream code never cares which path produced it. Declaring `source_type`
in the rule schema avoids guessing and avoids burning cycles probing every
PDF for AcroForm fields it doesn't have.

### 4. OCR — **Tesseract via `pytesseract` + `pdf2image`**, English + German
Local, free, no model download, well-supported on macOS. EasyOCR pulls in
PyTorch (~1 GB) — too heavy. PaddleOCR is heavier still and finicky on Apple
Silicon. Apple Vision via `pyobjc` would be macOS-only and not portable for a
colleague on Windows/Linux. Default langs `eng+deu`. Install: `brew install
tesseract poppler` plus the German language pack (`brew install
tesseract-lang`).

### 5. "Non-empty field" definition

| Source                | Rule                                            |
| --------------------- | ----------------------------------------------- |
| AcroForm field        | value is not `None` and `value.strip() != ""`   |
| pdfplumber text region| extracted text has `strip()` length ≥ 1         |
| OCR'd region          | extracted text has `strip()` length ≥ 2 AND contains at least one alphanumeric char (filters tesseract noise like `.` or `--`) |

A single function `is_filled(raw_value, source_type) -> bool` centralises this
so it can be tuned without touching the rest of the code.

### 6. LLM output format — **strict JSON, with one tolerant repair pass**
Prompt asks for exactly:

```json
{"results": [
  {"field_id": "surname", "verdict": "ok|suspicious|invalid",
   "explanation": "...", "suggestion": "..."}
]}
```

Parsing strategy:
1. `json.loads(response_text)` — happy path.
2. If that fails, regex-extract the first `{...}` block and retry.
3. If still failing, emit a `verdict: "llm_parse_error"` result for every
   field in the batch and continue. **No automatic retries** — the PoC values
   determinism over best-effort quality.

### 7. Context-budget strategy — **8192 window, batch size = 5 (config constants)**

Token budget reasoning (rough estimates, with margin):

| Component                          | Tokens (est.) |
| ---------------------------------- | ------------- |
| System prompt + JSON-format spec   | ~400          |
| Per-field rule snippet + value     | ~150–250 × N  |
| Response (JSON for N fields)       | ~150 × N + 50 |
| Safety margin                      | ~500          |

With N=5 fields/batch: ~400 + 5×250 + 5×150 + 500 ≈ 2650 tokens — well under
8192, leaves headroom for verbose values. Even tripled it fits.

Implementation:
- `config.py` holds `LLM_CONTEXT_WINDOW = 8192` and `LLM_BATCH_SIZE = 5`.
- `batcher.py` reads both. **No hard-coded window** — bumping to 16384 in
  LM Studio is one config edit.
- Rule text in the prompt is the one-line `notes` from the rule file plus
  `expected_pattern` if present. We do **not** inject the full rule file.
- A cheap token estimator (chars/4) is used to refuse over-budget batches
  defensively; no tiktoken dependency (Gemma tokenizer differs anyway, and a
  4×-char heuristic is good enough for a PoC sanity check).

### 8. Eval approach — **fixture folders + pytest parametrize**

Each `tests/fixtures/applications/<case>/` directory contains:
- The doc files (or stubs — see below)
- `manifest.json`
- `expected.json` — the expected verdict, e.g.:
  ```json
  {
    "missing_documents": ["financial_proof"],
    "empty_fields": [{"doc": "passport", "field": "date_of_birth"}],
    "fields_for_llm": [{"doc": "passport", "field": "surname",
                        "value": "Smith"}]
  }
  ```

Two test layers:
- **Deterministic-layer tests** use a **stub extractor** that returns a
  predetermined `{field_id: value}` dict per doc. This lets us test the
  decision logic without depending on PDF parsing — fast and self-contained.
- **Extractor integration tests** run the real `pypdf`/`pdfplumber` against
  the few synthetic PDFs we generate.
- **LLM tests** use a fake client (returns canned JSON) by default. One
  optional integration test is gated by env var `RUN_LM_STUDIO_TESTS=1` so
  CI / quick `pytest` runs never depend on Gemma being up.

Initial fixtures (enough to exercise both branches):
- `us_complete` — every required doc present, every field filled → no
  missing/empty, LLM evaluates a handful of fields.
- `us_missing_passport` — required doc absent → deterministic catches it,
  LLM is not called for that doc.
- `in_empty_fields` — docs present but several fields empty → mix of
  deterministic complaints and LLM-evaluated fields.

### 9. Sample data / fake-document generation — **reportlab, watermarked**
`tests/fixtures/generate_fixtures.py` writes synthetic PDFs with `reportlab`
(pure Python, no system deps). Rules:
- Every page carries a diagonal watermark "SYNTHETIC — TEST DATA — NOT REAL".
- Names/addresses are obviously placeholder ("Test Applicant",
  "1 Example Street, Berlin").
- No real document numbers, passports, or stamps. No images of real IDs.

For v1 we generate **digital** PDFs only; scanned-style fixtures arrive with
the OCR step. The deterministic tests don't need real PDFs at all because
they use the stub extractor.

## Build sequence (ordered, small steps)

0. **Bootstrap**: `brew install python@3.11`, `python3.11 -m venv .venv`,
   `pip install -U pip`, write `pyproject.toml` with deps below. Write
   `.gitignore` including `CLAUDE.md`, `.claude/`, `.venv/`, `__pycache__/`,
   `*.egg-info/`. Copy this PLAN.md to repo root.
2. **Config + rule loader**: `config.py`, `rules.py`, schema validator,
   skeleton `rules/us.yaml` and `rules/in.yaml` (placeholder content; the
   colleague's real rules drop in later). Tests.
3. **Manifest loader**: `manifest.py`, schema check. Tests.
4. **Deterministic engine**: `deterministic.py` — given a rule set, a
   manifest, and a function `extract(doc) -> dict[field, value | None]`,
   return missing-docs + empty-fields + fields-to-llm. Tests using stub
   extractor against the three fixture cases.
5. **Synthetic PDF generator + real extractor**: `tests/fixtures/generate_fixtures.py`
   writes a couple of AcroForm PDFs; implement `extract/pdf_form.py` and
   `extract/pdf_text.py`; tests.
6. **LLM client + batcher + prompts**: `llm/client.py` (OpenAI SDK pointed
   at `http://localhost:1234/v1`, dummy api_key, model `google/gemma-4-e4b`),
   `llm/batcher.py` reading constants from `config.py`, `llm/prompts.py`
   with the strict-JSON system prompt and one-line rule snippets. Tests
   with a fake client.
7. **LM Studio setup + smoke script + pipeline wiring**:
   - Manual: reload `google/gemma-4-e4b` in LM Studio at context length
     8192 (one-time, ~30 s; see "Setting up the LM Studio connection").
   - `scripts/smoke_lm_studio.py` queries `/api/v0/models`, asserts
     `loaded_context_length >= LLM_CONTEXT_WINDOW`, then issues a tiny
     chat completion via the OpenAI SDK and prints the answer.
   - The same context-length check runs once on the first real LLM call
     from `llm/client.py` so the pipeline fails loudly if LM Studio is
     misconfigured.
   - `pipeline.py` orchestrates: load rules → load manifest → extract →
     deterministic → batch non-empty → LLM → merge → report. CLI entry:
     `python -m buerokratie <applicant_folder>`.
8. **OCR (deferred to second pass)**: `extract/ocr.py` using `pytesseract` +
   `pdf2image`. Wire `source_type: scanned_pdf` and `image` through it. Add a
   scanned-style fixture.

Step 7 is the demo-able milestone for this session: end-to-end determ + LLM
on a digital-PDF fixture. OCR (step 8) is explicitly out of scope for v1
because the brief prioritises "exercising those two paths" over completeness.

## Setting up the LM Studio connection

This is an explicit build step, not a pre-existing prerequisite. After it
runs, every later step that needs the LLM works without further fiddling.

### State as of now (verified during planning)

- LM Studio HTTP server is reachable at `http://localhost:1234` (HTTP 200
  on `/v1/models`).
- `google/gemma-4-e4b` is in the loaded models list and a tiny chat
  completion round-trips successfully.
- `loaded_context_length` reported by `/api/v0/models` is **4096**. The brief
  calls for **8192**. The Python/HTTP client cannot raise this — it must be
  set in the LM Studio UI when the model is loaded.

### What I can do automatically

- Write a Python smoke script (`scripts/smoke_lm_studio.py`) that:
  1. GETs `/api/v0/models`, finds `google/gemma-4-e4b`, prints `state` and
     `loaded_context_length`.
  2. **Refuses to run** (with a clear error message) if
     `loaded_context_length < 8192`, since batching assumptions break.
  3. Otherwise sends a tiny chat completion and prints the response.
- Wire `config.py` with `LLM_BASE_URL = "http://localhost:1234/v1"`,
  `LLM_MODEL = "google/gemma-4-e4b"`, `LLM_CONTEXT_WINDOW = 8192`,
  `LLM_BATCH_SIZE = 5`, `LLM_API_KEY = "lm-studio"` (dummy — required by the
  OpenAI SDK).
- Build a thin `llm/client.py` wrapper around the `openai` SDK pointed at
  that base URL.
- On first call, hit `/api/v0/models` and refuse to continue if the loaded
  context length doesn't match `LLM_CONTEXT_WINDOW`. This means an
  accidentally-misconfigured LM Studio fails loudly instead of silently
  truncating prompts.

### What you need to do manually (one-time, ~30 seconds)

LM Studio is already running and serving the model — only the context-length
setting needs adjusting:

1. In LM Studio, open the loaded `google/gemma-4-e4b` model's settings
   (the chat side panel → "Load / Configuration").
2. Change **Context Length** from 4096 to **8192**. Click "Reload Model".
3. Confirm by re-running `curl http://localhost:1234/api/v0/models` — the
   `loaded_context_length` field should now read `8192`.

After that, `python scripts/smoke_lm_studio.py` is the only command needed
to (re-)verify the connection at any later point. If you ever bump to
16384, do the same in the UI and change one constant in `config.py`.

### If something is wrong

- Connection refused → LM Studio's local server isn't running. In LM
  Studio's "Developer" tab, toggle "Start Server" (port 1234).
- Model not in `/v1/models` → load it from the LM Studio model browser
  (it's already downloaded since it answers now).
- `loaded_context_length` still 4096 after the reload → make sure the
  context length field was actually changed before clicking "Reload"; some
  LM Studio versions reset it on model switch.

## Dependencies (pinned later, listed here)

Runtime: `pypdf`, `pdfplumber`, `pyyaml`, `openai` (used only for the
HTTP/OpenAI-compatible shape), `pytesseract`, `pdf2image`, `reportlab` (in
the test extra only).
Dev: `pytest`, `ruff`.
System (Homebrew, manual): `python@3.11`, `tesseract`, `tesseract-lang`,
`poppler`.

## Verification — how we'll know it works

- `pytest -q` passes with all fixture-driven deterministic tests and fake-LLM
  tests. No network calls.
- `RUN_LM_STUDIO_TESTS=1 pytest -q tests/test_llm_client_fake.py::test_real_call`
  passes against a running LM Studio.
- `python -m buerokratie tests/fixtures/applications/us_missing_passport`
  prints a JSON report whose `missing_documents` list contains `passport`
  and whose `llm_findings` is empty (because the deterministic layer
  short-circuits for the missing doc).
- `python -m buerokratie tests/fixtures/applications/us_complete` prints a
  report with no missing docs and at least one LLM finding per non-empty
  field, each carrying a `verdict` and `explanation`.

## Things explicitly NOT in this PoC

- No real OCR until step 8 (the OCR module is scaffolded but unused in v1).
- No country beyond US and India. Adding more is editing a YAML file, not
  code.
- No retry/backoff logic on the LLM call. One try, parse, fall back to
  `llm_parse_error`.
- No fine-tuning. No embeddings. No caching layer.
- No web UI. CLI only.
