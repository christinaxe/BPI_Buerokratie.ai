# Decision-logic design — US rule set + official-PDF extraction

Status: **proposal for review.** Nothing implemented yet. This document turns
the group's US decision logic (health insurance + proof of funds) and the two
planned product touchpoints into a concrete design that fits the existing
deterministic engine. It is grounded in the actual structure of the official
German forms (see "Findings", below), not assumptions.

---

## 1. Scope

Two things drive this:

1. Implement the **US decision logic** (the attached doc: health-insurance
   branch on age + insurance history; the six-level proof-of-funds cascade).
2. Make extraction **actually work on official application PDFs**, which behave
   differently from the synthetic AcroForm fixtures used in the PoC.

The current engine (`deterministic.py` + `rules/*.yaml`) only models *flat*
requirements: a list of required documents, `one_of` groups, and per-field
regex hints. It cannot yet say "this document is required **only if** the
applicant is under 30". That is the core gap.

---

## 2. Findings from the official forms (grounded)

| Form | Source | What it is | Extraction reality |
|---|---|---|---|
| National visa application ("Antrag auf Erteilung eines nationalen Visums") | Auswärtiges Amt | Bilingual DE/EN, fillable | Captures **date of birth, country of birth, nationality, passport number**, purpose of stay (Studium), and a "Do you have health insurance? yes/no" box (field 13). Likely an AcroForm but with **German field names**, not our rule IDs. |
| VIDEX output | videx.diplo.de | Online form → printed PDF **+ 2D barcode** | The PDF is a **flat rendered page**, not an editable AcroForm. Real data lives in the barcode and in rendered text. Extraction = barcode decode or text/OCR, **not** `get_form_text_fields`. |
| Declaration §54/§53 AufenthG | bundled with visa form | Signature page | No structured fields to extract. Presence check only. |
| Passport bio page | applicant | Scan / photo | Almost never a digital PDF. Nationality + DOB live in the **MRZ**; reading them = OCR + MRZ parse, not AcroForm. |
| Sperrkonto confirmation | Fintiba / Expatrio / Coracle | Provider-specific PDF | Layout differs per provider; some flat text, some AcroForm. Amount + IBAN + holder name are the values that matter. |
| Insurance confirmation | TK / AOK / Mawista | Provider-specific PDF | Provider-specific; presence + name match is the realistic check. |

**Two implications that change the plan:**

- **The PoC extractor (AcroForm field name == rule ID) will return almost
  nothing on real forms.** Official AcroForms use German/internal names
  (`Familienname`, and often opaque names like `Textfeld_3`); VIDEX and
  passports aren't AcroForms at all. Extraction needs a mapping layer plus
  flat-text and OCR paths — confirming the original fear.
- **The "passport gives us age + country" idea is right, but the passport is
  the wrong source.** The passport is a scan (OCR/MRZ, less reliable). The
  **national visa application form** states DOB, country of birth and
  nationality explicitly and is machine-readable. Prefer it (or the VIDEX
  barcode) as the attribute source, with the passport MRZ as a cross-check.

> Tooling note: this environment can read official PDF **text** via fetch but
> cannot download the **binary** files (sandbox proxy blocks direct download).
> To probe real AcroForm field names and to test extraction, the actual PDFs
> must be placed in the repo by hand — see §8.

---

## 3. Core concept: the applicant profile

Every branch in the US logic is a function of a small set of **attributes**.
Split them by where the value can come from:

**Extractable** (read from a document, deterministically):
- `age_at_enrollment` — from DOB on the visa form / passport MRZ
- `nationality` / `country_of_origin` — same

**Declarable only** (no uploaded document reveals these up front):
- `prior_eu_statutory_insurance` (bool) — needed for the 30+ insurance branch
- `funding_source` (enum: full_scholarship | partial_scholarship | savings |
  parental | german_sponsor | education_loan | none) — drives the entire
  funding cascade

This split is the key insight: **the funding cascade and the 30+ insurance
branch depend on facts that no document exposes.** So Mode 2 (and possibly
Mode 1) needs a tiny intake — a handful of questions — no matter how good the
extraction is. Extraction shrinks the intake; it doesn't remove it.

---

## 4. The two touchpoints

**Mode 1 — Compliance check (the PoC).** Applicant already has documents.
Engine verifies presence + required fields + format. Deterministic core stays
exactly as is; we add conditional requirements (§5). The only open question is
how Mode 1 learns the declarable attributes — infer the path from which
documents are present, or ask a few questions (§9).

**Mode 2 — Guidance / first contact.** Applicant has nothing yet; we tell them
what they'll need. The team's instinct to fear hallucination here is correct.
Design rule: **the "what documents do I need" answer is produced by the same
deterministic decision engine, not the LLM.** Given `nationality`, `age`, and
a 3–5 question intake, the engine returns the exact required-document set with
certainty. RAG is reserved for open-ended *explanatory* questions ("what is a
Sperrkonto, how do I open one?") and is kept strictly out of the
requirements-determination path. Determinism for "what/whether"; retrieval
only for "how/why".

Both modes share one engine and one rule file. They differ only in input
(uploaded docs vs. answered questions) and output (gap report vs. checklist).

---

## 5. Schema extension: conditional requirements

Add two things to the rule YAML, both data-only so the rules colleague keeps
editing YAML, not Python:

1. A `profile_schema` block declaring the attributes and whether each is
   `extracted` or `declared`.
2. An optional `applies_when` expression on any document or `one_of` group,
   evaluated against the profile. A document with an unmet `applies_when` is
   simply not required.

```yaml
country: US
profile_schema:
  - id: age_at_enrollment
    type: int
    source: extracted          # from visa-form DOB
  - id: prior_eu_statutory_insurance
    type: bool
    source: declared
  - id: funding_source
    type: enum
    values: [full_scholarship, partial_scholarship, savings,
             parental, german_sponsor, education_loan, none]
    source: declared

documents:
  # ---- Health insurance ----
  - id: health_insurance_under30
    label: "Health insurance (under 30)"
    required: true
    applies_when: "age_at_enrollment < 30"
    one_of: [gkv_confirmation, pkv_with_exemption]

  - id: health_insurance_30plus
    label: "Health insurance (30 or older)"
    required: true
    applies_when: "age_at_enrollment >= 30"
    one_of: [voluntary_gkv, pkv_substitutive]
    # voluntary_gkv itself applies_when prior_eu_statutory_insurance == true

  # ---- Funding cascade (exactly one path) ----
  - id: scholarship_letter
    label: "Scholarship award letter"
    applies_when: "funding_source in [full_scholarship, partial_scholarship]"
    required: true
  - id: blocked_account
    label: "Blocked-account (Sperrkonto) confirmation"
    applies_when: "funding_source in [savings, partial_scholarship]"
    required: true
  - id: parental_support
    applies_when: "funding_source == parental"
    required: true
  - id: verpflichtungserklaerung
    applies_when: "funding_source == german_sponsor"
    required: true
  - id: education_loan_letter
    applies_when: "funding_source == education_loan"
    required: true
```

`applies_when` needs a **tiny, safe expression evaluator** (comparisons,
`and`/`or`, `in`) — not Python `eval`. ~30 lines, fully unit-testable. This
keeps the whole decision deterministic and auditable: every "required / not
required" is traceable to one profile attribute and one rule line.

The two decision trees map cleanly onto this: the insurance tree is two
`one_of` groups gated by age; the funding cascade is six documents each gated
by one `funding_source` value (note the partial-scholarship case requires
*both* the letter *and* a Sperrkonto for the remainder).

---

## 6. Determinism / LLM / RAG boundaries

- **Deterministic engine** — which documents are required (via `applies_when`),
  whether each is present, whether required fields are filled, and format/regex
  checks (e.g. Sperrkonto amount ≥ the current minimum). The source of truth
  for compliance.
- **LLM (current role, narrow)** — plausibility classification of extracted
  values: does this look like a real institution, is this date coherent, does
  the amount plausibly meet the threshold. It never decides what is *required*.
  For the real application we tighten its rubric.
- **RAG (Mode 2 only)** — explanatory Q&A, citing source pages. Never on the
  requirements path.

---

## 7. Mapping the attached pseudocode

`determineHealthInsuranceOptions` → the two age-gated `one_of` groups in §5,
with `voluntary_gkv` further gated on `prior_eu_statutory_insurance`.
`determineFundingOptions` → the six gated funding documents in §5, evaluated in
the same priority order the pseudocode uses. The engine output for Mode 2 is
literally the list these functions return; for Mode 1 it's the diff between
that list and what was uploaded.

---

## 8. Extraction redesign (to make official PDFs work)

Layered, each a separate strategy behind the existing `extract(doc_id,
source_type, path)` dispatch:

1. **AcroForm + alias map.** Keep `get_form_text_fields`, but add a
   `field_aliases` map in the rule YAML so a rule field ID can match one of
   several real PDF field names (`surname: [Familienname, Name, Textfeld_3]`).
   Cheapest win for the official AcroForm visa form.
2. **Flat-text extraction (`pdf_text.py`, currently stubbed).** pdfplumber +
   label-anchored regex to recover "Label: value" from non-AcroForm PDFs.
3. **OCR (`ocr.py`, deferred in PoC).** Tesseract `eng+deu` for scans; plus a
   **passport MRZ parser** for nationality + DOB.
4. **VIDEX barcode decode (optional, later).** The 2D barcode is the cleanest
   data source if we choose to support VIDEX output directly.

`source_type` per document already selects the path; we extend it with
`scanned_pdf`/`image` (OCR) and add the alias map for AcroForms. New
`source_type: barcode_pdf` if/when we do VIDEX.

**Blocker:** probing real field names and testing any of this needs the binary
PDFs in the repo (the sandbox can't download them). Drop them in
`tests/fixtures/official/` and the alias map + tests can be built against real
files.

---

## 9. Open decision for sign-off

**In Mode 1, how do we obtain the declarable attributes (funding_source,
prior_eu_statutory_insurance, insurance choice)?**

- **A. Infer from uploaded documents.** If a Sperrkonto PDF is present, assume
  `funding_source = savings`, etc. Zero questions, but ambiguous (a scholarship
  letter + Sperrkonto could be "partial" or "full+extra") and can mis-fire.
- **B. Short intake, then check.** Ask 3–5 questions, then verify documents
  against the resulting requirement set. Unambiguous; one extra screen.
- **C. Hybrid (recommended).** Infer when the document set is unambiguous; ask
  only the questions needed to resolve ambiguity. Best UX, slightly more logic.

This is the one fork that changes the engine's input contract, so it's worth
settling before building.

---

## 10. Proposed build sequence

1. Add `profile_schema` + `applies_when` to the rule schema and the safe
   expression evaluator (pure logic, unit tests, no PDFs needed).
2. Rewrite `rules/us.yaml` from the attached decision trees using the above.
3. Decide §9; wire the profile input for each mode.
4. Extraction: AcroForm alias map → flat-text → OCR/MRZ, tested against the
   official PDFs placed in `tests/fixtures/official/`.
5. Tighten the LLM plausibility rubric for the real application.

Steps 1–2 are pure logic and can start immediately. Step 4 is blocked on the
binary PDFs (§8). Step 3 is blocked on the §9 decision.
