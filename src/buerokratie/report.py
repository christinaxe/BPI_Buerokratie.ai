"""Final report assembly + JSON serialization.

Pulls together the deterministic verdict and the LLM findings into one
object the CLI can print. Also defines GuidanceReport for guidance-mode output.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Optional

from .deterministic import DeterministicReport
from .llm import LLMFinding


@dataclass(frozen=True)
class GuidanceReport:
    """Output of run_guidance() (guidance mode). Tells the applicant what they need,
    how to get it, and when, before they have uploaded any documents."""
    applicant_country: str
    category: Optional[int]
    category_label: Optional[str] = None
    applicable_requirements: dict = field(default_factory=dict)
    requirements: list = field(default_factory=list)       # list[dict]
    process_steps: list = field(default_factory=list)      # list[dict]
    unanswered_questions: list = field(default_factory=list)

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(asdict(self), indent=indent, ensure_ascii=False)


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
    # cross-document conflicts: high-confidence mismatches (e.g. DOB differs
    # between passport and visa form).
    inconsistencies: list[dict] = field(default_factory=list)
    # advisory name comparisons across documents (accounts for transliteration
    # and OCR noise — never hard-fails, always informational).
    name_matches: list[dict] = field(default_factory=list)
    # doc_id -> human-readable label from the rule file, so callers can render
    # any doc_id in this report without keeping their own label table.
    document_labels: dict = field(default_factory=dict)

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(asdict(self), indent=indent, ensure_ascii=False)


def build_report(
    country: str,
    det: DeterministicReport,
    findings: list[LLMFinding],
    inconsistencies: list[dict] | None = None,
    name_matches: list[dict] | None = None,
    document_labels: dict | None = None,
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
        inconsistencies=inconsistencies or [],
        name_matches=name_matches or [],
        document_labels=document_labels or {},
    )
