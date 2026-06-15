"""Final report assembly + JSON serialization.

Pulls together the deterministic verdict and the LLM findings into one
object the CLI can print.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass

from .deterministic import DeterministicReport
from .llm import LLMFinding


@dataclass(frozen=True)
class FullReport:
    applicant_country: str
    missing_documents: list[str]
    empty_fields: list[dict]
    extraction_errors: list[dict]
    llm_findings: list[dict]
    # declared profile attributes the engine still needs to resolve conditional
    # requirements — what a front-end should ask the applicant next.
    unanswered_questions: list[str]

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(asdict(self), indent=indent, ensure_ascii=False)


def build_report(
    country: str,
    det: DeterministicReport,
    findings: list[LLMFinding],
) -> FullReport:
    return FullReport(
        applicant_country=country,
        missing_documents=list(det.missing_documents),
        empty_fields=[
            {"doc_id": e.doc_id, "field_id": e.field_id, "label": e.field_label}
            for e in det.empty_fields
        ],
        extraction_errors=[
            {"doc_id": d, "error": msg} for d, msg in det.extraction_errors
        ],
        llm_findings=[
            {
                "doc_id": f.doc_id,
                "field_id": f.field_id,
                "verdict": f.verdict,
                "explanation": f.explanation,
                "suggestion": f.suggestion,
            }
            for f in findings
        ],
        unanswered_questions=list(det.unanswered_questions),
    )
