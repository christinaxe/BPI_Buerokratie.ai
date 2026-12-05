# buerokratie.ai

### Visa-document pre-check for international students in Germany

**Know what you need. Fix what's missing. Show up ready.**

[![Tests](https://github.com/christinaxe/BPI_Buerokratie.ai/actions/workflows/tests.yml/badge.svg)](https://github.com/christinaxe/BPI_Buerokratie.ai/actions/workflows/tests.yml)
[![Docker Build](https://github.com/christinaxe/BPI_Buerokratie.ai/actions/workflows/docker-build.yml/badge.svg)](https://github.com/christinaxe/BPI_Buerokratie.ai/actions/workflows/docker-build.yml)
[![Live demo](https://img.shields.io/badge/live%20demo-bpi--buerokratie--ai.onrender.com-2ea44f)](https://bpi-buerokratie-ai.onrender.com/)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Coverage 89%](https://img.shields.io/badge/coverage-89%25-brightgreen)

A prototype that gives personalised German student-visa guidance to applicants from France, the USA,
Turkey and India: clear requirements, actionable steps and timelines, plus a check of their documents
before the appointment. A rule engine, not an AI model, decides what is required.

**[Try the live demo](https://bpi-buerokratie-ai.onrender.com/)** · no sign-up or real documents needed:
load the synthetic *Bad example* on tab 3. It runs on free hosting, so the first visit can take up to a minute.

https://github.com/user-attachments/assets/5afd4b2d-526d-484c-be1c-3525c5f3f482

<sub>Demo (55 s): intake → personalised report → timeline → document check. [Full 2-minute walkthrough](https://github.com/user-attachments/assets/21e0a647-7f6e-464b-9a43-24985741fe3b).</sub>

**Jump to:** [My role](#my-role) · [How it works](#how-it-works) · [Research](#from-research-to-product) · [Quality](#quality-and-security) · [Run it](#run-it-locally) · [Limitations](#limitations-and-next-steps)

---

## At a glance

| | |
|---|---|
| **Problem** | Visa requirements are scattered and depend on personal circumstances, and one missing document can cost weeks |
| **Context** | *Business Process Innovation Lab*, MSc Business Intelligence & Process Management, **HWR Berlin**. One of 3 winners among 12 teams |
| **My role** | Idea originator and **product owner** (team of 9), then continued the project **on my own** |
| **Timeline** | April–July 2026 (course) · from November 2026 (solo) |
| **Stack** | Python · Flask · YAML rule engine · pypdf · SQLite · optional local LLM · Docker · GitHub Actions · Render |
| **Data** | 69 documents across 4 countries, each with a source link · research from 553 Reddit posts in 73 subreddits |

## The problem

International students preparing a German visa application face a process that is:

- **Fragmented:** requirements depend on nationality, embassy, city and personal situation.
- **Hard to access:** official portals are often in German and written in administrative language.
- **Unforgiving:** one missing document at the appointment can mean waiting weeks for a new one.

Our interviews with affected students, and our own experience, confirmed it:

> One applicant was turned away at the appointment because of a timing rule that was never communicated upfront.
> Another found out only *after* submitting that a signature was required.
> A third summed it up: *"Nothing was personalized to my specific situation."*

## My role

| Phase | What I did |
|---|---|
| **Course** (team of 9) | Came up with the idea and pitched it. As product owner I defined scope, features and user flow, kept the technical and business sub-teams aligned and ran project management. I designed how requirements are categorised, sourced and prepared data, and wrote the **India rule set** |
| **Solo** (since November 2026) | Code cleanup, CI/CD, Docker and deployment; bulk upload, explainability, accounts, UX and demo data; corrections to the conditional logic and readiness score; generated decision diagrams. See the [merged pull requests](https://github.com/christinaxe/BPI_Buerokratie.ai/pulls?q=is%3Apr+is%3Amerged) |

**Built by teammates during the course:** the first versions of the rule engine, form and passport
extraction, cross-document consistency and name matching, the optional LLM layer, the France, USA and
Turkey rule sets, and the first web frontend. I have since extended several of these.

## How it works

The app works in two stages: **an applicant profile**, then **a document check**.

### 1. A short intake

A chat asks for the country and target date, then only questions whose answer can still change the
checklist. France needs none, the USA 2, India up to 6 and Turkey up to 8. If an Indian applicant's
programme is taught in German, the questions about English-language exemptions never appear.

### 2. A rule engine decides what is needed

Each country is one [YAML file](rules/). A requirement can always apply, depend on the profile, or
accept any one of several documents. For example, for a US applicant:

```mermaid
flowchart LR
    U([US applicant]) --> A[Health insurance]
    A -->|under 30| A1[Public insurance, or<br/>private with exemption]
    A -->|30 or older| A2[Voluntary public, or<br/>private insurance]
    U --> F[Proof of funds]
    F -->|savings| F1[Blocked account]
    F -->|full scholarship| F2[Award letter]
    F -->|partial scholarship| F3[Award letter<br/>and blocked account]
    F -->|parents| F4[Parental support]
    F -->|German sponsor| F5[Declaration<br/>of Commitment]
    F -->|education loan| F6[Loan approval letter]
```

**[Full decision logic for all four countries →](docs/decision-logic.md)** (generated from the rule files)

Conditions are readable expressions stored next to the document they control:

```yaml
# rules/in.yaml (excerpt)
- id: blocked_account
  label: "Blocked-account confirmation (Sperrkonto)"
  applies_when: "funding_source in [savings, partial_scholarship, education_loan]"
```

They are parsed with Python's `ast` module against a strict whitelist and never passed to `eval`.
The report shows the user **why** each requirement applies, including the rule behind it.

### 3. A personalised report and timeline

Guidance is labelled by origin: **G** official or provider source, **T** community experience,
**L** rule logic, **AI** the optional AI check. Official figures appear next to what applicants report,
because the two can differ widely:

| Indian student visa processing | |
|---|---|
| Official | 15–30 days (longer if more documents are requested) |
| Community reports, Mumbai | Second-interview requests have pushed it to **2–3+ months** |

![Report header and source legend](docs/assets/report-sources.png)

![Interactive timeline with detail panel](docs/assets/timeline.png)

### 4. Upload, sorted automatically

Fillable PDFs dropped in bulk are matched to requirements by their form fields, without an AI model.
A file matches only if all of a document's fields are present. If the match is unclear, the user is
asked instead of the app guessing.

### 5. The document check

- **Complete?** Missing documents, empty required fields and unreadable files.
- **Consistent?** Nationality and date of birth are compared across documents. Names are compared using
  passport transliteration (`Müller` = `MUELLER`) and fuzzy matching, and only flagged for a second look.
- **Ready?** A score from 0 to 100 (40% coverage, 60% quality). Any hard problem caps it at 79, so an
  application with a conflict or gap is never called "Ready to apply".

![Review results with score and conflicts](docs/assets/results.png)

<details>
<summary><b>More screenshots</b>: intake, critical alerts, explainability, bulk upload</summary>

| | |
|---|---|
| **Conversational intake** with the "Profile so far" sidebar | ![Intake chat with profile sidebar](docs/assets/intake.png) |
| **Critical alerts** with real-world processing times | ![Critical alerts for Indian applicants](docs/assets/critical-alerts-india.png) |
| **Explainability:** the rule behind a requirement | ![Rule explanation and source tooltip](docs/assets/explainability.png) |
| **Bulk upload:** unidentified files are flagged for the user | ![Bulk upload with an unmatched file](docs/assets/bulk-upload.png) |

</details>

### 6. An optional AI layer with a narrow job

An OpenAI-compatible model (local by default) can judge whether values that were *already extracted*
look plausible. It never decides requirements. It is switched off in the hosted demo.

## Architecture

```mermaid
flowchart LR
    A[Profile answers<br/>and uploaded PDFs] --> C[Extraction<br/>PDF form fields]
    R[(YAML rules<br/>per country)] --> D
    C --> D[Rule engine<br/>required? present? filled?]
    D --> F[Cross-document<br/>consistency]
    D --> E[Optional LLM<br/>plausibility only]
    F --> G[Report and<br/>readiness score]
    E --> G
```

One Python package ([`src/buerokratie/`](src/buerokratie/)) with a command-line tool, a Python API and a
small Flask server, which also serves the single-page [frontend](web/index.html). It ships as one Docker
image. See the [technical documentation](docs/TECHNICAL.md) and the
[design decisions](docs/design-decisions.md).

## From research to product

| When | Stage | Outcome |
|---|---|---|
| April–May 2026 | Idea, design thinking, mock-up, pitch (team of 2) | One of 3 winners among 12 teams |
| June–July 2026 | User interviews, backlog, prototype (team of 9) | Working prototype for 4 countries |
| From November 2026 | Solo continuation | Deployment, CI/CD, new features, corrections |

**Design thinking.** Two interview rounds with 6 students from the target countries led to two problem
statements: students need to confirm that their documents are complete and fit their situation *before*
submitting, and they only act on guidance they trust. These became a ranked backlog of 15 user stories.
An "approval confidence score" and an "expert verification badge" were deliberately not built: they need
data and partnerships a prototype cannot credibly provide.

**Scoping.** The first pitch covered all bureaucracy for internationals in Germany, with an LLM at the
centre. We narrowed it to one process, four countries and a rules-first design: depth and
trustworthiness over breadth.

**One country per visa category:**

| Category | Requirement | Representative |
|---|---|---|
| 1 | No visa, no residence permit (EU/EEA/Switzerland) | France: settling-in steps, no mandatory documents |
| 2 | No visa, residence permit after arrival | USA |
| 3 | National visa, then residence permit | Turkey |
| 4 | National visa and **APS certificate**, then residence permit | India |

**Data.** Official requirements from authorities, embassies, universities and providers, combined with
applicant experiences from Reddit that were condensed by hand into practical notes. The result is about
3,000 lines of structured rules.

## Quality and security

- **235 tests in 23 files, 89% line coverage.** 4 are skipped without real sample forms or the optional OCR
  package. One test walks every intake path for every country; another keeps the diagrams in step with
  the rules.
- **CI on every push to main and every pull request:** the [test suite](.github/workflows/tests.yml) and a
  [Docker build with a smoke test](.github/workflows/docker-build.yml).
- **Synthetic data only:** test and demo documents are generated, and demo documents are watermarked.
- **Privacy:** uploads live in a temporary directory for one request and are never stored. Server file
  names are built from document IDs, requests are limited to 32 MB, passwords are hashed, and typed chat
  text is never run as HTML.

## Run it locally

```bash
docker compose up --build          # then open http://localhost:5001/
```

or with Python 3.10+:

```bash
pip install -e ".[web,test]"
pytest                             # full test suite, offline
python -m buerokratie.server       # open http://localhost:5001/

# command line, on a synthetic application
python -m buerokratie demo/broken --skip-llm
```

## Limitations and next steps

**Limitations**

- **Not yet validated with real applicants' paperwork.** The app has been tested with synthetic documents.
- Only fillable PDFs are checked. Passport reading from scans is implemented but not active, and it is
  unproven that every real-world PDF format can be read. Only one official form's field names are mapped.
- Four countries. Rules and amounts are maintained by hand (the blocked-account figure is the 2025 one),
  with no automatic freshness check.
- For India's mixed-language programmes, only the English component is enforced.
- The server is Flask's built-in one with open CORS, CI has no linter or type checker, and most frontend
  behaviour has no automated tests.
- The hosted demo has no persistent storage, so accounts reset on restart. Please don't upload real
  documents to it.

**Next steps:** security testing, a trial with real applicants, support for scanned documents, a
production server setup and more countries.

## What I learned

1. **Narrowing the scope made the product better.** One process and four countries gave depth.
2. **Trust is a requirement.** It shaped both the source labels and the rules-first design.
3. **A rule that looks right in a file still needs a test.** Some conditions were written correctly but
   had no effect until a test walked every path.

---

<sub>Educational prototype, not legal advice. Always confirm requirements with the responsible authority.</sub>
