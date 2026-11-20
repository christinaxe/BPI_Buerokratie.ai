# buerokratie.ai — Project Overview

A complete, from-the-ground-up map of this codebase: what it does, how its
pieces fit together, and where the rough edges are. Written from a full read
of the source as of 2026-11-20, updated after the cleanup pass. This file is a snapshot,
not a replacement for [`README.md`](../README.md) (the canonical entry point)
or [`design-decisions.md`](design-decisions.md) (the ADR-style "why").

---

## 1. What this project is

buerokratie.ai is a **local-first proof of concept** that helps a prospective
international student navigate the German student-visa process. It has two
jobs:

1. **Guidance** — "I haven't applied yet, what do I need?" Given a country and
   a few profile answers, produce a checklist of required documents, how to
   obtain each, and a personalized timeline.
2. **Check** — "I have some documents, are they in order?" Given uploaded
   PDFs (and the same profile), verify presence, flag empty required fields,
   run an LLM plausibility pass on filled values, and cross-check documents
   against each other for conflicting facts (e.g. a date of birth that
   disagrees between the passport and the visa form).

Two rules keep the system trustworthy rather than "an LLM that sounds
confident":

- **Deterministic first, LLM second.** A rule engine (plain Python over
  YAML-declared rules) decides *what is required* and *whether it's present
  and filled*. The LLM is only ever asked to judge the *plausibility* of a
  value that has already been deterministically extracted — it never decides
  requirements, and a parse failure degrades to an honest `llm_parse_error`
  rather than silently dropping the field.
- **Rules are data, not code.** Each country is one YAML file under
  `rules/`. Changing what's required for e.g. Indian applicants means editing
  `rules/in.yaml`, not Python.

The project currently covers four countries end-to-end: **US, India, Turkey,
France** — each a distinct visa "category" (see §6).

---

## 2. Repository layout

```
buerokratie.ai/
├── README.md                 # canonical entry point: quickstart, API, config
├── LICENSE                   # internal-use only
├── pyproject.toml            # package metadata, deps, pytest config
├── web/index.html            # single-file prototype frontend (chat → report → upload)
├── demo/generate_demo.py     # demo PDF generator
├── scripts/smoke_lm_studio.py  # one-shot LLM-backend sanity check
│
├── rules/                    # per-country rule sets — DATA, not code
│   ├── us.yaml                 # Category 2: no visa, residence permit after arrival
│   ├── in.yaml                 # Category 4: student visa + APS + residence permit
│   ├── tr.yaml                 # Category 3: national visa + residence permit (two stages)
│   └── fr.yaml                 # Category 1: EU freedom of movement, no visa checklist
│
├── src/buerokratie/
│   ├── __init__.py             # public API: run, run_check, run_guidance, run_manifest
│   ├── __main__.py              # CLI: python -m buerokratie <dir> [--country --profile --skip-llm]
│   ├── server.py                # Flask API for web/: python -m buerokratie.server
│   ├── config.py                # tunables + BK_LLM_* env overrides
│   ├── pipeline.py              # orchestration: run / run_check / run_guidance / run_manifest
│   ├── rules.py                 # YAML rule-set loader + schema validator
│   ├── manifest.py              # builds a Manifest (folder / explicit inputs / manifest.json)
│   ├── applies_when.py          # safe AST boolean evaluator over the profile
│   ├── deterministic.py         # core engine: required? present? filled? → for-LLM
│   ├── guidance.py               # guidance mode: requirements + timeline from a profile alone
│   ├── consistency.py            # cross-document conflict checks (wired into run_manifest)
│   ├── names.py                  # ICAO transliteration + Jaro-Winkler fuzzy name match
│   ├── report.py                 # assembles FullReport / GuidanceReport, JSON serialization
│   ├── extract/
│   │   ├── __init__.py            # dispatch by DocumentRule.source_type
│   │   ├── pdf_form.py             # AcroForm fields via pypdf (+ field_aliases)
│   │   ├── pdf_text.py             # flat-text via pdfplumber (helper; NOT wired into dispatch)
│   │   ├── ocr.py                  # Tesseract + pdf2image orchestration, MRZ band sweep
│   │   └── mrz.py                  # TD3 passport MRZ parser + ICAO check digits
│   └── llm/
│       ├── client.py               # OpenAI-compatible client, LM Studio context-length guard
│       ├── batcher.py               # packs fields into token-budgeted batches
│       └── prompts.py               # system prompt + per-batch JSON payload
│
├── tests/                     # 16 test files, synthetic fixtures generated at session start
└── docs/
    ├── design-decisions.md      # ADR-style "why" (18 entries)
    ├── PROJECT_OVERVIEW.md       # this file
    └── archive/                  # superseded design notes
```

The README covers how to run things; this file is the deeper architecture map.

---

## 3. The data flow, end to end

### 3.1 Guidance mode (no documents yet)

```
country + profile answers (partial or empty)
        │
        ▼
 [ rules.py ]        load_country_rules(country) → validated CountryRules
        │
        ▼
 [ guidance.py ]     build_guidance(rules, profile):
                       - which required docs' applies_when is satisfied by the profile
                       - group by requirement_id (so "pick one of GKV/PKV" renders as one item)
                       - split into "upload-now" vs. "post_arrival_only" (can't be obtained
                         before landing in Germany, e.g. Anmeldebescheinigung)
                       - collect unanswered_questions: declared attributes still needed
        │
        ▼
 GuidanceReport  (requirements, process_steps, unanswered_questions) → JSON
```

A caller (the chat UI) re-POSTs with the profile extended by one more answer
each round, driven entirely by `unanswered_questions`, until that list is
empty.

### 3.2 Check mode (documents uploaded)

```
applicant documents (folder of PDFs, or uploads + chosen doc types)
        │
        ▼
 [ manifest.py ]     build a Manifest: files → document IDs (+ country, profile)
                     three ways in: folder convention, explicit (path, doc_id) pairs
                     from a frontend, or a hand-written manifest.json
        │
        ▼
 [ rules.py ]        load + validate the country's YAML rule set
        │
        ▼
 [ deterministic.py ]
    1. missing required docs — only those whose applies_when is satisfied,
       and skipping post_arrival_only docs (those are never "missing" at
       check time, just not yet obtainable)
    2. for every present, concrete document: dispatch extraction, check each
       declared field for "filled" (rules.is_filled, source-aware), collect
       empty required fields and non-empty fields "for LLM"
    3. unanswered_questions — same bookkeeping as guidance mode
        │
        ▼
 [ llm/ ]            (skippable) batch non-empty fields, call an OpenAI-
                     compatible endpoint, parse strict-JSON verdicts
        │
        ▼
 [ consistency.py ]  pairwise-compare every two successfully extracted
                     documents' field dicts: nationality/DOB (high-confidence,
                     normalized then compared) and surname/given_names
                     (advisory, fuzzy via names.py)
        │
        ▼
 [ report.py ]       assemble FullReport → JSON
```

`run_manifest()` in `pipeline.py` is the single core function behind every
entry point (`run` for a folder, `run_check` for in-memory frontend inputs).

---

## 4. Public API surface

Exported from `src/buerokratie/__init__.py`:

| Function | Mode | Signature | Use |
|---|---|---|---|
| `run_guidance(country, profile)` | Guidance | → `GuidanceReport` | No files; "what do I need?" |
| `run_check(country, profile, files)` | Check | `files: list[(path, doc_id)]` → `FullReport` | In-memory, no `manifest.json` needed — the frontend seam |
| `run(applicant_dir, country=, profile=, skip_llm=)` | Check | folder path → `FullReport` | CLI / folder-based |
| `run_manifest(manifest, skip_llm=)` | Check | pre-built `Manifest` → `FullReport` | The shared core all of the above funnel into |

CLI: `python -m buerokratie <applicant_dir> [--country US] [--profile key=value ...] [--skip-llm]`.
If the folder has a `manifest.json`, it's used as-is; otherwise the folder is
scanned under the convention `filename stem == doc_id` (e.g. `passport.pdf` →
`passport`), which needs an explicit `--country`.

### FullReport shape (check mode)

```json
{
  "applicant_country": "US",
  "missing_documents": ["passport"],
  "empty_fields": [{"doc_id": "...", "field_id": "...", "label": "..."}],
  "extraction_errors": [{"doc_id": "...", "error": "..."}],
  "llm_findings": [{"doc_id": "...", "field_id": "...", "verdict": "ok|suspicious|invalid|llm_parse_error", "explanation": "...", "suggestion": "..."}],
  "unanswered_questions": ["age_at_enrollment", "funding_source"],
  "inconsistencies": [{"field": "date_of_birth", "doc_a": "...", "doc_b": "...", "value_a": "...", "value_b": "...", "verdict": "mismatch", "confidence": "high"}],
  "name_matches": [{"field": "surname", "doc_a": "...", "doc_b": "...", "value_a": "...", "value_b": "...", "verdict": "probable", "confidence": "advisory"}],
  "document_labels": {"passport": "Passport (bio page)", "...": "..."}
}
```

### GuidanceReport shape (guidance mode)

```json
{
  "applicant_country": "US",
  "category": 2,
  "category_label": "No visa required, residence permit required",
  "applicable_requirements": {"student_visa": false, "residence_permit": true, "...": "..."},
  "requirements": [{"requirement_id": "health_insurance", "label": "...", "fulfill_with": [{"doc_id": "public_gkv", "label": "...", "source": "...", "how_to_obtain": "...", "timeline": {...}, "is_conditional": true}], "post_arrival_only": false}],
  "process_steps": [{"id": "...", "sequence": 1, "label": "...", "phase": "pre_departure|post_arrival", "when": "...", "official_wait": "...", "official_source": "...", "real_world_notes": "...", "community_source": "..."}],
  "unanswered_questions": ["funding_source"]
}
```

---

## 5. Core engine internals

### 5.1 Rule schema (`rules.py`)

A `CountryRules` object (parsed from `rules/<code>.yaml`, validated —
duplicate IDs, dangling `one_of` references, unparseable `applies_when`, bad
regexes, etc. all raise `RuleSchemaError` at load time) holds:

- `documents: tuple[DocumentRule]` — each with `id`, `label`, `source_type`
  (`digital_pdf` | `scanned_pdf` | `image`), `required`, `fields`, optional
  `one_of` (a virtual "any one of these IDs satisfies me" group — shows up
  with `source_type: "virtual"` and no extraction), optional `applies_when`,
  `field_aliases`, and guidance-only metadata (`requirement_id`, `source`,
  `how_to_obtain`, `timeline`).
- `profile_schema: tuple[ProfileAttr]` — declared applicant attributes the
  rules branch on, each typed (`int`/`bool`/`string`/`enum`) and sourced
  (`extracted` from a document, or `declared` — must be asked).
- Top-level `category`, `category_label`, `applicable_requirements` (a flat
  yes/no table used mostly for documentation/UI), `process_steps` (timeline
  entries that aren't documents, e.g. "book Ausländerbehörde appointment").

`CountryRules.is_post_arrival_only(doc)` — true only if *every* way to
satisfy a requirement needs the applicant to have already landed in Germany
(checked via `doc.timeline.phase == "post_arrival"`). This drives the
guidance/check split between "upload now" and "you'll get this after
arriving" (see `web/index.html`'s `post-arrival-section`).

`is_filled(raw_value, source_type)` is the **single source of truth** for
"does this field count as filled" — plain non-empty string for digital PDFs,
but requires ≥2 chars with at least one alphanumeric for OCR'd sources (so
OCR noise like a lone `.` doesn't register as content).

### 5.2 `applies_when` — the conditional-requirement language (`applies_when.py`)

A deliberately tiny, **non-`eval`** boolean expression language parsed with
`ast` and walked against a strict node whitelist (comparisons, `and`/`or`,
`not`, `in`/`not in`, list literals — nothing else; calls/attribute
access/comprehensions all raise `ConditionError`). Examples from `us.yaml`:

```
age_at_enrollment < 30
funding_source in [savings, partial_scholarship]
```

Bare identifiers are resolved as: a declared `profile_schema` attribute → its
profile value (or **missing**, which makes any comparison `False` — an
unanswered question means "not yet triggered", never an error); `true`/
`false`/`none`/`null` → literals; anything else → an enum string token.
`referenced_attributes()` walks an expression to find which attributes it
reads, used to compute `unanswered_questions`.

### 5.3 Deterministic engine (`deterministic.py`)

Given `CountryRules` + `Manifest` + an `Extractor` callable, produces a
`DeterministicReport`:
1. Missing documents — only required docs whose `applies_when` is satisfied
   by the effective profile, excluding post-arrival-only ones.
2. Per present, concrete (non-`one_of`) document: extract fields, classify
   each declared field as empty-and-required (flag) or non-empty (hand to the
   LLM layer), catching extractor exceptions into `extraction_errors` rather
   than raising.
3. `unanswered_questions` — declared attributes referenced by any
   `applies_when` but absent from the profile.

`extracted_fields` (raw per-document dicts) is carried through *unvalidated
as a dataclass-compared field* (`compare=False, hash=False`) specifically so
`run_manifest` can hand it to the consistency layer afterward.

### 5.4 Extraction (`extract/`)

Dispatch by `rule.source_type`:
- **`digital_pdf`** → `pdf_form.py`, AcroForm text fields via `pypdf`. If the
  rule declares `field_aliases` (a map from clean rule field IDs to the
  long/bilingual real PDF field names on official German forms, e.g.
  `"Geburtsdatum TagMonatJahr Date of birth daymonthyear"` → `date_of_birth`),
  the first matching candidate wins, with the rule ID itself as an implicit
  final candidate (so synthetic fixtures that name fields exactly like the
  rule IDs still work with zero aliases declared).
- **`scanned_pdf` / `image`** → `ocr.py`, which today only implements the
  **passport MRZ path**: rasterize via `pdf2image`/poppler, sweep five
  candidate vertical bands (MRZ isn't always flush to the bottom of a scan),
  run Tesseract constrained to the MRZ alphabet, hand text to `mrz.py`, and
  keep the first read whose ICAO check digits all validate — falling back to
  the first plausible-looking read if none validate.
- **Every document in the four shipped `rules/*.yaml` files is
  `digital_pdf`** — so the OCR/MRZ path is implemented and unit-tested but
  not exercised by the current demo fixtures (no `scanned_pdf`/`image` rule
  ships yet). `pdf_text.py` (flat-text via `pdfplumber`) exists as a helper
  but isn't wired into the `extract/__init__.py` dispatch.

`mrz.py` is pure stdlib (no PDF/OCR deps) and independently unit-testable: it
implements the ICAO Doc 9303 TD3 format (two 44-char lines, weighted
7/3/1 check digits over a fixed character-value table), computing
`nationality`/`date_of_birth`/`document_number` plus per-field
`checks: dict[str, bool]` and an `all_checks_pass` convenience property.

### 5.5 LLM plausibility layer (`llm/`)

- `config.py` — all settings environment-overridable (`BK_LLM_BASE_URL`,
  `BK_LLM_MODEL`, `BK_LLM_API_KEY`, `BK_LLM_CONTEXT_WINDOW`,
  `BK_LLM_VERIFY_CONTEXT`, `BK_LLM_BATCH_SIZE`, `BK_LLM_MAX_RESPONSE_TOKENS`,
  `BK_LLM_TEMPERATURE`). Defaults target a local **LM Studio** server at
  `localhost:1234` serving `google/gemma-4-e4b` — "simply what the original
  author had loaded locally" (README), not a recommendation.
- `client.py` — `LLMClient.evaluate(fields)`: on first real call (unless
  disabled or a fake `completion_fn` is injected), hits LM Studio's
  `/api/v0/models` to confirm the model is loaded at ≥ the configured context
  length, raising `LMStudioConfigError` loudly rather than silently
  truncating prompts. Batches fields, calls the chat-completions endpoint,
  parses a strict-JSON response (with one tolerant regex-extraction repair
  pass), and for any field the model silently drops, emits an honest
  `llm_parse_error` finding rather than hiding the gap.
- `batcher.py` — splits fields into `LLM_BATCH_SIZE`-sized batches (default
  5) and defensively rejects (loudly) any batch whose rendered prompt would
  exceed the context window, using a cheap chars/4 token estimate.
- `prompts.py` — a compact system prompt demanding strict JSON
  (`{"results": [{"field_id", "verdict": "ok"|"suspicious"|"invalid", "explanation", "suggestion"}]}`)
  and a per-batch JSON user payload including each field's value, expected
  regex pattern, and any rule notes.

`server.py`'s `/check` route calls `run_check(..., skip_llm=False)` and falls
back to `skip_llm=True` on `LMStudioConfigError`, so the demo degrades
gracefully when no local LLM is running rather than failing the whole
request.

### 5.6 Consistency & name matching (`consistency.py`, `names.py`)

Runs as part of `run_manifest` (pairwise over every two extracted documents'
field dicts via `itertools.combinations`):

- **High-confidence identity fields** (`nationality`, `date_of_birth`):
  normalized (alpha-2 → alpha-3 country codes via a small hardcoded table;
  dates to ISO) then compared for exact equality. A mismatch here becomes an
  `inconsistencies` entry — these are check-digit-protected MRZ data, so a
  real mismatch is meaningful.
- **Advisory name fields** (`surname`, `given_names`): compared via
  `names.compare_names`, which ICAO-transliterates both sides (`Müller` →
  `MUELLER`, accents stripped) and scores similarity with a hand-rolled
  Jaro-Winkler implementation (max of whole-string and token-sorted
  comparisons, so word order / extra middle names don't penalize a good
  match). Verdict thresholds: ≥0.92 `match`, ≥0.80 `probable`, else
  `mismatch` — but these **never block**, only surface as `name_matches`,
  because MRZ name lines have no check digits and OCR garbles them
  (design-decisions.md #9).

---

## 6. The four country rule files

| File | Country | Category | Visa before travel? | Residence permit? | Notable modeling |
|---|---|---|---|---|---|
| `us.yaml` | US | 2 | No | Yes, after arrival | Health insurance and proof-of-funds both branch (age, funding source) via `applies_when`; richest `process_steps` timeline (16 steps) |
| `in.yaml` | India | 4 | Yes (Visum D) | Yes, within 90 days | Largest file (1193 lines); APS certificate exemption branch; two-stage health insurance (visa stage + residence stage); language-proof branching; full six-branch funding cascade |
| `tr.yaml` | Turkey | 3 | Yes (Visum D) | Yes, after arrival | Explicitly two *separate* `requirement_id`s for health insurance (`health_insurance_visa` vs. `health_insurance_residence`) because they're genuinely different stage-gated requirements — a shared ID would wrongly collapse them into one "pick one" group in guidance output |
| `fr.yaml` | France | 1 | No (EU freedom of movement) | No | **Every document is `required: false`** — there is no visa/residence-permit checklist for an EU citizen. All the useful output is `process_steps` (settling-in: housing, Anmeldung, health insurance, enrollment). The frontend explicitly special-cases an empty `requirements` list to show "no documents required" rather than a blank panel (`web/index.html`, `renderUploadSection`) |

All four files cross-reference "primary sources" (curated timeline
spreadsheets, a cross-country requirements table, and community reports like
r/germany) in header comments — this is a research-backed rule set, not
placeholder data, though several comments flag specific items as "first
pass, sanity-check with P8" or note simplifications (e.g. India's "Mixed"
language track covers the English component only, since the `one_of` engine
can't simultaneously enforce two branches).

Each `DocumentRule.timeline` dict carries `sequence`, `phase`
(`pre_departure`/`post_arrival`), `est_weeks`, `start_by`, `official_wait` +
`official_source`, and `real_world_notes` + `community_source` — the
dual-sourcing (government official guidance *and* community-reported reality)
that `web/index.html` renders as separate "G" (government) / "T"
(third-party) / "AI" colored blocks, per the source-legend UI.

---

## 7. The Flask server (`src/buerokratie/server.py`)

A thin HTTP wrapper around the engine,
intended for the local-only frontend:

- `POST /guidance` — JSON body `{country, profile}` → `GuidanceReport` as
  JSON (`asdict`).
- `POST /check` — multipart form: `country`, JSON-encoded `profile`, and one
  file per form field (field name = doc_id). Saves uploads, named by doc_id,
  to a temporary directory that is deleted after the request,
  calls `run_check(..., skip_llm=False)`, and **falls back to
  `skip_llm=True`** if LM Studio isn't reachable, so the demo still works
  without a local LLM running.
- Bad input (unknown country, malformed profile JSON, missing fields) returns
  `400 {"error": ...}`, mirroring the CLI's error handling.
- Wide-open CORS (`Access-Control-Allow-Origin: *`) — fine for a localhost
  demo, not something to carry into any real deployment.
- Runs on **port 5001** (moved off 5000 per commit `51a1406`, presumably to
  avoid a conflict — e.g. macOS AirPlay Receiver commonly squats on 5000).
- `flask` is an **optional** dependency (`pip install -e ".[web]"`), declared
  in `pyproject.toml` but not in base `dependencies`.

Run it with `python -m buerokratie.server` (requires `pip install -e ".[web]"` first);
`web/index.html` hardcodes `API_BASE = 'http://localhost:5001'`.

## 8. The frontend prototype (`web/index.html`)

A single self-contained HTML/CSS/JS file (no build step, no framework) — a
three-tab guided flow:

1. **"Tell us about you"** — a scripted chat UI (not an LLM chat; a fixed
   question bank + chip-based quick-replies) that asks for country, target
   move date, then repeatedly calls `POST /guidance` and asks whatever is
   first in `unanswered_questions` until that list is empty. A hardcoded
   `QUESTION_BANK` maps each possible profile attribute ID to a human
   question, input type (`number`/`choice`/`bool`/text), and short label for
   the live-updating profile sidebar.
2. **"Your personal report"** — renders the `GuidanceReport`: critical
   alerts (the two highest-`est_weeks` requirements, surfaced as warnings),
   practical next steps (`process_steps`, always shown — this is the *only*
   meaningful output for France), a document checklist grouped by
   `requirement_id`, and a horizontally-scrollable visual timeline
   (pre-departure vs. post-arrival rail, with per-item detail popovers).
   Every piece of advice is visually tagged by source — government (G),
   third-party/community (T), or AI-generated (AI) — per the legend at the
   top.
3. **"Check my documents"** — per-document upload rows (file input +
   "Uploaded" state), explicitly split into documents the applicant can
   plausibly upload now vs. a read-only "after you register in Germany"
   reminder list (anything `post_arrival_only`). "Review my documents"
   multipart-POSTs everything to `/check` and renders:
   - a **readiness score** (0–100): `40% × upload-coverage + 60% × quality`,
     where quality deducts points for missing docs (−10 each), empty fields
     (−8 each), inconsistencies (−15 each), and LLM findings with verdict
     `suspicious`/`invalid` (−5 each) — `ok` findings are correctly excluded
     from the penalty (per commit `26b08d1`, "Fix readiness score penalizing
     benign LLM findings");
   - grouped mismatch cards: `groupMismatches()` collapses pairwise
     `inconsistencies`/`name_matches` entries into per-field cards and
     attempts a majority-vote "guilty document" call when 3+ documents are
     compared for the same field;
   - a browser console warning (not user-facing) listing any uploaded
     document that was never compared against another (no shared field IDs
     with any other doc) — a debugging aid for whoever's extending the
     consistency rules.

Styling is a self-contained design system (CSS custom properties for a navy
"brand" palette, Syne/DM Mono via Google Fonts, Tabler icons via CDN) — no
external JS framework, vanilla DOM manipulation throughout.

---

## 9. Testing

```
pytest                        # full suite, fully offline, ~120 tests
RUN_LM_STUDIO_TESTS=1 pytest  # also exercises the live LM Studio integration test
```

- `tests/conftest.py` generates synthetic, watermarked PDFs at session start
  (via `tests/fixtures/generate_fixtures.py`, using `reportlab`) — **no
  binaries are committed**; this is also runnable standalone as
  `python -m tests.fixtures.generate_fixtures`.
- Each fixture applicant folder under `tests/fixtures/applications/` is
  **self-describing**: `manifest.json` (files → doc IDs + declared profile)
  paired with `expected.json` (the report the engine should produce, in a
  compact assertion format — *not* the same schema as the real
  `FullReport`/`GuidanceReport` JSON). Three fixture cases ship:
  `us_complete`, `us_missing_passport`, `in_empty_fields`.
- `tests/fixtures/official/` holds **real sample forms** — git-ignored,
  potentially PII-bearing, with only its own `README.md` tracked. Tests
  depending on it (`test_official_extraction.py`) skip when it's absent.
- One test file per module boundary: `applies_when`, `cli`, `consistency`,
  `deterministic`, `extract_pdf_form`, `llm_batcher`, `llm_client_fake`
  (injects a fake `completion_fn`), `manifest`, `mrz`, `names`,
  `official_extraction`, `pipeline`, `rules`, `us_logic` (US-specific
  decision-logic integration test).
- `pyproject.toml` pins `testpaths = ["tests"]`, `pythonpath = ["src"]` — so
  `pytest` works straight from a fresh checkout with no `PYTHONPATH` fuss.

---

## 10. Configuration reference

All in `src/buerokratie/config.py`, every value `os.getenv`-overridable:

| Env var | Default | Purpose |
|---|---|---|
| `BK_LLM_BASE_URL` | `http://localhost:1234/v1` | OpenAI-compatible chat endpoint |
| `BK_LLM_MODELS_URL` | `http://localhost:1234/api/v0/models` | LM Studio-specific models-list endpoint (context-length check only) |
| `BK_LLM_MODEL` | `google/gemma-4-e4b` | Model name sent in the chat-completion request |
| `BK_LLM_API_KEY` | `lm-studio` | Dummy — LM Studio ignores it |
| `BK_LLM_CONTEXT_WINDOW` | `8192` | Minimum context length the loaded model must have |
| `BK_LLM_VERIFY_CONTEXT` | `1` (on) | Set to `0`/`false` to skip the LM-Studio-specific context check (needed for non-LM-Studio backends) |
| `BK_LLM_BATCH_SIZE` | `5` | Fields per single LLM call |
| `BK_LLM_MAX_RESPONSE_TOKENS` | `1024` | Response token cap per batch |
| `BK_LLM_TEMPERATURE` | `0.0` | Deterministic sampling |

`scripts/smoke_lm_studio.py` is a one-shot CLI to sanity-check an LM Studio
setup before running the full pipeline against it.

---

## 11. Known gaps and rough edges (as of this snapshot)

- **`pdf_text.py`** is a deliberate `NotImplementedError` placeholder for
  flat-text extraction, not wired into `extract/__init__`'s dispatch — only `digital_pdf` (AcroForm) and `scanned_pdf`/`image` (OCR/MRZ)
  are live paths.
- **OCR/MRZ path is untested by the shipped demo data** — every document in
  all four `rules/*.yaml` files is `digital_pdf`; the scanned/MRZ path only
  gets exercised by its own unit tests (`test_mrz.py`,
  `test_official_extraction.py` when real sample forms are present).
- **`consistency.py` country-code table** (`_A2_A3`) is a small hand-maintained
  alpha-2→alpha-3 map covering the countries this PoC currently sees; a
  broader deployment would want `pycountry` or similar.
- **CORS is wide open** (`*`) on the Flask server — acceptable for a
  localhost demo, not for anything beyond it.
- **No database, no auth, no persistence** anywhere — by design, for a local
  PoC handling sensitive documents (see README §7 on data handling).
