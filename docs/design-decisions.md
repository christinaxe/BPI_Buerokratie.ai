# Design decisions

The *why* behind buerokratie.ai's architecture. Each entry is a short ADR
(context → decision → why → trade-offs). For *what the system is* and *how to
run it*, see the top-level [`README.md`](../README.md).

Status legend: **Implemented** · **Decided (not yet built)** · **Open**.

---

## 1. Per-country requirements live in YAML, not Python

**Status:** Implemented

**Context:** Visa requirements differ per country and change over time; the
person who knows them best is not a developer.

**Decision:** Each country is one declarative YAML file in `rules/` (documents,
fields, `one_of` groups, `profile_schema`, `applies_when`, `field_aliases`),
validated on load. Adding a country = adding a file.

**Why:** Non-developers can edit requirements without touching code; rules stay
auditable and diff-friendly.

**Trade-offs:** Needs a schema validator and limits expressiveness to what the
schema supports — accepted, because rules should not be arbitrary code.

## 2. Conditional requirements via `profile_schema` + `applies_when`

**Status:** Implemented

**Context:** Real logic branches — e.g. health-insurance rules differ under vs.
over 30; the proof-of-funds path depends on funding source. A flat checklist
cannot express "required only if…".

**Decision:** Declare attributes in `profile_schema`; gate any document,
`one_of` group or option within a group with an `applies_when` expression
evaluated against the applicant profile. An option is hidden only once its
condition is settled and false.

**Why:** Every "required / not required" traces 1:1 to one profile attribute and
one rule line, so the decision stays deterministic and explainable.

**Trade-offs:** Introduces a small expression language (see #12) and requires a
profile as input.

## 3. Profile attributes split into *extracted* vs *declared*

**Status:** Implemented

**Context:** Some attributes can be read from documents; others cannot.

**Decision:** Mark each `profile_schema` attribute `source: extracted` (e.g.
age, nationality — from the visa form / passport MRZ) or `source: declared`
(e.g. funding source or programme language, which no uploaded document reveals).

**Why:** Makes explicit that a minimal intake (a few questions) is unavoidable
no matter how good extraction gets — extraction shrinks the intake, never
removes it.

**Trade-offs:** Check mode must still collect declared attributes somehow (see #4).

## 4. Check mode obtains declared attributes by a hybrid infer-or-ask

**Status:** Decided (not yet built)

**Context:** In the check flow, the engine needs declared attributes it cannot
read from documents.

**Decision:** Infer the path when the uploaded document set is unambiguous;
otherwise ask the few questions needed to resolve ambiguity. The engine computes
an `unanswered_questions` list, now surfaced in the final report (see #18) so the
caller knows exactly what to ask.

**Why:** Best UX — zero questions when possible, minimal when not — while keeping
the requirement computation deterministic.

**Trade-offs:** Slightly more logic than "always ask" or "always infer"; the
intake UI itself is part of the planned front-end.

## 5. Responsibility boundary: deterministic owns requirements; the LLM is plausibility-only

**Status:** Implemented (check path) · Open (guidance path)

**Context:** Visa advice is high-stakes; a hallucinated "you don't need X" is
harmful.

**Decision:** The deterministic engine alone decides *what is required* and
*whether it is present/filled*. The LLM only classifies the *plausibility* of
already-extracted values. Any future explanatory or guidance answers must stay
**off** the requirements-determination path; the retrieval/knowledge-base
approach for that is **not yet chosen**.

**Why:** Confines the LLM to a low-stakes role and keeps the compliance verdict
reproducible and auditable.

**Trade-offs:** Less "magic"; richer guidance features need deliberate, separate
design rather than handing everything to the model.

## 6. Read the passport via its MRZ, not visual OCR of printed labels

**Status:** Implemented

**Context:** Passports are scans/photos, not digital forms; printed labels OCR
noisily.

**Decision:** Parse the Machine-Readable Zone (TD3) and validate its check
digits for nationality and date of birth.

**Why:** The MRZ is check-digit-protected, so those fields are trustworthy even
from an imperfect scan.

**Trade-offs:** MRZ name lines have no check digits and remain unreliable (see
#9).

## 7. Prefer the national visa form over the passport scan as the attribute source

**Status:** Implemented

**Context:** Both the visa form and the passport carry DOB/nationality.

**Decision:** Use the national visa application form (a digital AcroForm with
explicit fields) as the primary attribute source where available; use the
passport MRZ as a cross-check.

**Why:** Machine-readable form fields beat OCR of a scan for reliability.

**Trade-offs:** Depends on the form being present and a digital AcroForm.

## 8. `field_aliases` map rule field IDs to official PDF field names

**Status:** Implemented

**Context:** Official AcroForms use long bilingual names (e.g.
`Geburtsdatum … Date of birth …`) and sometimes opaque ones (`Textfeld_3`), not
our rule IDs.

**Decision:** Let the rule YAML declare a `field_aliases` map; extraction falls
back to the rule ID (which the synthetic fixtures use).

**Why:** Keeps real-form quirks in data, out of code.

**Trade-offs:** Aliases must be discovered per form and maintained as forms
change.

## 9. Name matching is advisory, never blocking

**Status:** Implemented

**Context:** MRZ name lines have no check digits and OCR garbles them
(`De La Paz` → `APAZ`).

**Decision:** Use fuzzy matching + ICAO transliteration to recover the easy
cases; flag low confidence but never hard-fail on names. Hard decisions ride on
check-protected fields only.

**Why:** Avoids false rejections from an inherently noisy signal.

**Trade-offs:** Some genuine name mismatches will be surfaced as advisory rather
than blocking.

## 10. Consistency: normalize before comparing; weight conflicts by confidence

**Status:** Implemented (wired into `run_manifest`)

**Context:** The same fact appears in different formats across documents (`USA`
vs `US`; `23.02.2002` vs ISO).

**Decision:** Normalize country codes and dates before comparing. Treat
high-confidence conflicts (DOB, nationality) as flags (`inconsistencies`); treat
name differences as advisory (`name_matches`).

**Why:** Prevents false conflicts from pure formatting differences.

**Trade-offs:** Normalization rules are another thing to maintain.

## 11. The extractor receives the whole `DocumentRule`, not just `source_type`

**Status:** Implemented

**Context:** Extraction needs more than the strategy name — it needs per-document
aliases too.

**Decision:** Pass the `DocumentRule` to the extractor so it can both pick the
strategy and apply that document's `field_aliases`.

**Why:** Keeps per-document extraction self-contained and data-driven.

**Trade-offs:** Slightly wider interface than passing a bare enum.

## 12. A safe AST expression evaluator, not Python `eval`

**Status:** Implemented

**Context:** `applies_when` expressions come from rule files, which are
data-like and not fully trusted.

**Decision:** Evaluate expressions with a small AST whitelist (comparisons,
`and`/`or`, `in`) — never `eval`.

**Why:** Blocks code execution from a rule file while keeping conditions
expressive enough.

**Trade-offs:** The expression language is intentionally limited; complex logic
must be expressed within that subset.

## 13. File → document mapping via a user-declared `manifest.json`

**Status:** Implemented · **partially superseded by #16** (manifest.json is now
optional, not the only mechanism)

**Context:** The engine must know which uploaded file is which document.
Filename conventions are brittle; an ML classifier is overkill for a PoC.

**Decision:** Each applicant folder carries a `manifest.json` mapping file paths
to document IDs, plus an optional declared profile.

**Why:** Unambiguous, lets the test fixtures be fully self-describing, and keeps
the deterministic path free of guessing.

**Trade-offs:** Something must produce the manifest (the planned front-end would);
for now it is written by hand. → Resolved in #16: the `Manifest` is now built
in-memory, so a hand-written file is no longer required.

## 14. One `is_filled` definition for "non-empty field"

**Status:** Implemented

**Context:** "Is this field filled?" differs by source — an AcroForm blank, a
flat-text region, and OCR noise (lone punctuation) must be judged consistently.

**Decision:** Centralize the rule in a single `is_filled(raw_value, source_type)`
function (`rules.py`), tuned per source so OCR noise doesn't count as content.

**Why:** One tunable place; the rest of the engine never re-decides emptiness.

**Trade-offs:** The thresholds (e.g. minimum length for OCR) are heuristic and
may need tuning as real forms arrive.

## 15. LLM context budget & batch size as config constants

**Status:** Implemented

**Context:** Prompts must fit the model's context window with room for the
response, and the local model loads at a fixed context length.

**Decision:** `LLM_CONTEXT_WINDOW` and `LLM_BATCH_SIZE` live in `config.py`
(env-overridable); `batcher.py` packs fields into budgeted batches and a cheap
chars/4 estimate guards against over-budget batches. The default batch size of 5
fits comfortably inside an 8192 window.

**Why:** Raising the window or batch size is a one-line config change, not a code
edit.

**Trade-offs:** The chars/4 token estimate is approximate (the real tokenizer
differs) but adequate as a PoC guard.

## 16. The `Manifest` is built in-memory; `manifest.json` is optional

**Status:** Implemented · supersedes part of #13

**Context:** Requiring a hand-written `manifest.json` in every folder defeated the
PoC's "give it documents, get a report" promise and blocked wiring up the planned
front-end.

**Decision:** Keep the `Manifest` dataclass as the single seam every downstream
stage consumes, but provide three ways to *build* it: a folder under the
convention `filename stem == doc_id` (CLI/testing), explicit `(path, doc_id)`
pairs (the front-end seam, see #17), and a `manifest.json` honored as an override
when present. Classification comes from the *caller* (a front-end dropdown, or the
filename), **not** from inspecting document content.

**Why:** No architecture change — only the manifest's *source* changes. We
deliberately rejected content-/LLM-based classification: it adds significant test
surface and failure modes, and the upload dropdown already makes the chosen doc
type a reliable, controlled signal. Keeping `manifest.json` as an override keeps
every self-describing test fixture valid.

**Trade-offs:** A filename can carry the doc ID but not the country or the
`declared` profile attributes (per #3), so those must still be supplied by the
caller. The bare filename convention is brittle for arbitrary user-named files —
acceptable because it's a CLI/testing convenience, while the front-end controls
the names via the dropdown.

## 17. Front-end integration via an in-memory `run_check`, not an HTTP API

**Status:** Implemented

**Context:** A localhost front-end (stack TBD) needs to drive the engine. We
could expose an HTTP endpoint or a plain function.

**Decision:** Expose `run_check(country, profile, files)` — a framework-agnostic
function that builds the `Manifest` from explicit inputs and returns the report —
backed by a shared `run_manifest` core (also used by the folder/CLI path). The
package exports it. No web framework is introduced now.

**Why:** The front-end stack is not yet chosen; committing to FastAPI/Flask now
would pick a stack prematurely and add dependencies plus server-level test
surface. Any local UI (Flask/Streamlit/FastAPI) can wrap one function call.

**Trade-offs:** The front-end must call into the package in-process (or write its
own thin HTTP wrapper); there is no network API out of the box.

**Update:** the prototype UI now uses such a wrapper, `buerokratie.server`
(Flask, optional `[web]` extra). It only translates HTTP to `run_guidance` /
`run_check`; the engine stays framework-agnostic.

## 18. The report surfaces `unanswered_questions`

**Status:** Implemented

**Context:** The engine computes which profile attributes can still change the
result (#19); a partial profile is valid (a condition with a missing answer is
not met, never an error).

**Decision:** Include `unanswered_questions` in the final `FullReport` / JSON
output.

**Why:** It's the machine-readable list a front-end needs to realize the check-mode
"ask only what's needed" intake — ask exactly those, then re-run.

**Trade-offs:** None of note; it exposes information the engine already produced.

## 19. Ask only what can still change the result

**Status:** Implemented

**Context:** Listing every attribute any rule mentions made the chat ask
questions that could not matter, and skipped those used only inside either/or
groups.

**Decision:** Evaluate conditions with three outcomes (true, false, not yet
known). Questions come only from conditions that are not yet known, including
those on options of an applicable group, in `profile_schema` order.

**Why:** Shorter intake, and every condition in the rule files has an effect.

**Trade-offs:** Rule authors should order `profile_schema` from broad to specific.

## 20. One slot per thing the applicant must provide

**Status:** Implemented

**Context:** Merging all rules with the same `requirement_id` into one list made
documents that are *all* required look like alternatives, so only one could be
uploaded.

**Decision:** Only `one_of` means "any one of these". When several rules under one
`requirement_id` apply at once, each becomes its own slot.

**Why:** The page, the check and the diagrams now mean the same thing.

**Trade-offs:** A slot id depends on the profile.
