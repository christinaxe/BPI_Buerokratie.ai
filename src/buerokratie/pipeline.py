"""End-to-end pipeline: load → extract → deterministic → LLM → report."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from .deterministic import run_deterministic
from .extract import extract as default_extract
from .llm.client import LLMClient
from .manifest import (
    Manifest,
    build_manifest_from_dir,
    build_manifest_from_inputs,
    load_manifest,
)
from .report import FullReport, build_report
from .rules import load_country_rules


def run_manifest(
    manifest: Manifest,
    *,
    llm_client: Optional[LLMClient] = None,
    skip_llm: bool = False,
) -> FullReport:
    """The core: rules -> deterministic -> optional LLM -> report. Every entry
    point below resolves a Manifest however it likes, then hands it here."""
    rules = load_country_rules(manifest.applicant_country)
    det = run_deterministic(rules, manifest, default_extract)

    if skip_llm or not det.fields_for_llm:
        findings = []
    else:
        client = llm_client or LLMClient()
        findings = client.evaluate(det.fields_for_llm)

    return build_report(manifest.applicant_country, det, findings)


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
