"""End-to-end pipeline: load → extract → deterministic → LLM → report.

Two distinct modes:
  run_guidance(country, profile)         — Guidance mode: no documents yet;
                                           return required documents + timeline.
  run_check(country, profile, files)     — Check mode: documents uploaded;
                                           validate presence and field completeness.
"""
from __future__ import annotations

from itertools import combinations
from pathlib import Path
from typing import Optional

from .consistency import check_consistency, conflicts
from .deterministic import run_deterministic
from .guidance import run_guidance as _run_guidance
from .llm.client import LLMClient
from .manifest import (
    Manifest,
    build_manifest_from_dir,
    build_manifest_from_inputs,
    load_manifest,
)
from .report import FullReport, GuidanceReport, build_report
from .rules import load_country_rules


def run_guidance(
    country: str,
    profile: Optional[dict] = None,
) -> GuidanceReport:
    """Guidance mode: no documents yet.

    Takes a country code and the applicant's profile answers and returns the
    full set of required documents (branched on the profile), with timeline,
    source, and how-to-obtain details for each.

    ``unanswered_questions`` in the result lists which profile attributes the
    engine still needs — a frontend should ask exactly those and re-call.

    Example::

        report = run_guidance("US", {"age_at_enrollment": 25, "funding_source": "savings"})
        print(report.to_json())
    """
    return _run_guidance(country, profile)


def run_manifest(
    manifest: Manifest,
    *,
    llm_client: Optional[LLMClient] = None,
    skip_llm: bool = False,
) -> FullReport:
    """The core: rules -> deterministic -> optional LLM -> report. Every entry
    point below resolves a Manifest however it likes, then hands it here."""
    from .extract import extract as default_extract  # lazy: only needed for check mode
    rules = load_country_rules(manifest.applicant_country)
    det = run_deterministic(rules, manifest, default_extract)

    if skip_llm or not det.fields_for_llm:
        findings = []
    else:
        client = llm_client or LLMClient()
        findings = client.evaluate(det.fields_for_llm)

    # Compare every pair of successfully extracted documents for cross-document
    # conflicts (e.g. DOB on passport vs visa form) and name discrepancies.
    inconsistencies: list[dict] = []
    name_matches: list[dict] = []
    for (doc_a, fields_a), (doc_b, fields_b) in combinations(
        det.extracted_fields.items(), 2
    ):
        findings_ab = check_consistency(fields_a, fields_b)
        hard = conflicts(findings_ab)
        for finding in findings_ab:
            entry = {
                "field": finding.field,
                "doc_a": doc_a,
                "doc_b": doc_b,
                "value_a": finding.left,
                "value_b": finding.right,
                "verdict": finding.verdict,
                "confidence": finding.confidence,
            }
            if finding in hard:
                inconsistencies.append(entry)
            elif finding.confidence == "advisory":
                name_matches.append(entry)

    return build_report(
        manifest.applicant_country, det, findings,
        document_labels={d.id: d.label for d in rules.documents},
        inconsistencies=inconsistencies,
        name_matches=name_matches,
    )


def run(
    applicant_dir: Path,
    *,
    country: Optional[str] = None,
    profile: Optional[dict] = None,
    llm_client: Optional[LLMClient] = None,
    skip_llm: bool = False,
) -> FullReport:
    """Run on a folder. If it contains a manifest.json that is used as-is
    (``country``/``profile`` ignored); otherwise the manifest is built from the
    folder under the ``filename stem == doc_id`` convention and needs an explicit
    ``country``."""
    applicant_dir = Path(applicant_dir)
    if (applicant_dir / "manifest.json").exists():
        manifest = load_manifest(applicant_dir)
    else:
        manifest = build_manifest_from_dir(applicant_dir, country, profile=profile)
    return run_manifest(manifest, llm_client=llm_client, skip_llm=skip_llm)


def run_check(
    country: str,
    profile: Optional[dict],
    files: "list[tuple[Path, str]]",
    *,
    llm_client: Optional[LLMClient] = None,
    skip_llm: bool = False,
) -> FullReport:
    """In-memory entry point for a frontend: pass the country, profile answers,
    and ``(path, doc_id)`` pairs collected at upload — no manifest.json needed."""
    manifest = build_manifest_from_inputs(country, files, profile=profile)
    return run_manifest(manifest, llm_client=llm_client, skip_llm=skip_llm)
