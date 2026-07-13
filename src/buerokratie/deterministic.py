"""The deterministic decision layer.

Given a rule set, an applicant manifest (files + profile), and an extractor,
produce a report of (missing docs, empty required fields, fields worth sending
to the LLM).

Conditional requirements: a document/group may carry an ``applies_when``
expression evaluated against the applicant profile. A document whose condition
is unmet is simply not required (it drops out of the missing-doc check). This
is what turns the flat checklist into the branching US decision logic.

The extractor is ``(DocumentRule, Path) -> dict[field_id, str | None]``. Passing
the whole rule lets the extractor apply the document's field aliases and pick
the right strategy from its ``source_type``; keeping extraction behind a
callable means this module never imports PDF/OCR libraries.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping, Optional

from . import applies_when as _aw
from .manifest import Manifest
from .rules import CountryRules, DocumentRule, is_filled

Extractor = Callable[[DocumentRule, Path], "dict[str, Optional[str]]"]


@dataclass(frozen=True)
class EmptyField:
    doc_id: str
    field_id: str
    field_label: str


@dataclass(frozen=True)
class FieldForLLM:
    doc_id: str
    doc_label: str
    field_id: str
    field_label: str
    value: str
    expected_pattern: Optional[str]
    notes: Optional[str]


@dataclass(frozen=True)
class DeterministicReport:
    missing_documents: tuple[str, ...]
    empty_fields: tuple[EmptyField, ...]
    fields_for_llm: tuple[FieldForLLM, ...]
    extraction_errors: tuple[tuple[str, str], ...] = ()  # (doc_id, message)
    # profile attributes a conditional rule needs but the profile hasn't
    # answered yet — drives the hybrid "ask only what's needed" step.
    unanswered_questions: tuple[str, ...] = ()
    # raw extracted field dicts per document — used by the consistency layer
    # to compare values across documents (e.g. DOB on passport vs visa form).
    extracted_fields: dict = field(default_factory=dict, compare=False, hash=False)


def _doc_applies(doc: DocumentRule, profile: Mapping, attr_ids: set[str]) -> bool:
    if doc.applies_when is None:
        return True
    return _aw.evaluate(doc.applies_when, profile, attributes=attr_ids)


def run_deterministic(
    rules: CountryRules,
    manifest: Manifest,
    extract: Extractor,
    profile: Optional[Mapping] = None,
) -> DeterministicReport:
    # effective profile = manifest profile, overridden by any explicit arg
    eff_profile = dict(manifest.profile or {})
    if profile:
        eff_profile.update(profile)
    profile = eff_profile

    attr_ids = rules.attribute_ids()
    manifest_doc_ids = {e.doc_id for e in manifest.entries}

    missing: list[str] = []
    empty: list[EmptyField] = []
    for_llm: list[FieldForLLM] = []
    errors: list[tuple[str, str]] = []
    needed_attrs: set[str] = set()
    extracted_by_doc: dict[str, dict] = {}

    # 1. missing required documents — but only those that *apply* to this profile
    for doc in rules.documents:
        if not doc.required:
            continue
        if doc.applies_when is not None:
            needed_attrs |= _aw.referenced_attributes(doc.applies_when, attr_ids)
        if not _doc_applies(doc, profile, attr_ids):
            continue
        if rules.is_post_arrival_only(doc):
            # The applicant cannot possibly have this yet (e.g. residence
            # permit, Anmeldebescheinigung) — don't flag it as "missing" at
            # document-check time. It's surfaced separately as a post-arrival
            # to-do list instead (see guidance.build_guidance).
            continue
        if doc.one_of:
            if not any(alt in manifest_doc_ids for alt in doc.one_of):
                missing.append(doc.id)
        elif doc.id not in manifest_doc_ids:
            missing.append(doc.id)

    # 2. field checks for every present, concrete document
    for entry in manifest.entries:
        rule = rules.document(entry.doc_id)
        if rule is None or rule.one_of:
            continue
        try:
            extracted = extract(rule, entry.path)
            extracted_by_doc[rule.id] = extracted
        except Exception as e:  # extractor failures are reported, not raised
            errors.append((rule.id, f"{type(e).__name__}: {e}"))
            continue

        for fr in rule.fields:
            raw = extracted.get(fr.id)
            if not is_filled(raw, rule.source_type):
                if fr.required:
                    empty.append(EmptyField(rule.id, fr.id, fr.label))
                continue
            for_llm.append(
                FieldForLLM(
                    doc_id=rule.id,
                    doc_label=rule.label,
                    field_id=fr.id,
                    field_label=fr.label,
                    value=raw.strip(),  # type: ignore[union-attr]
                    expected_pattern=fr.expected_pattern,
                    notes=fr.notes,
                )
            )

    # attributes a conditional rule needs but the profile hasn't answered
    unanswered = sorted(a for a in needed_attrs if a not in profile)

    return DeterministicReport(
        missing_documents=tuple(missing),
        empty_fields=tuple(empty),
        fields_for_llm=tuple(for_llm),
        extraction_errors=tuple(errors),
        unanswered_questions=tuple(unanswered),
        extracted_fields=extracted_by_doc,
    )
