"""Guidance mode: given a country + profile, return what documents are
required and the timeline for each — no uploaded files needed.

The same applies_when logic used by the deterministic document-check engine
drives this output, so the two modes stay in sync automatically. The difference
is that here we return *what to get* (requirements + timeline + sources) instead
of *what is wrong with what you submitted*.
"""
from __future__ import annotations

from typing import Optional

from . import applies_when as _aw
from .rules import CountryRules, DocumentRule, load_country_rules


def _doc_to_option(doc: DocumentRule) -> dict:
    return {
        "doc_id": doc.id,
        "label": doc.label,
        "source": doc.source,
        "how_to_obtain": doc.how_to_obtain,
        "timeline": doc.timeline,
        "is_conditional": doc.applies_when is not None,
    }


def requirement_slots(
    rules: CountryRules,
    profile: Optional[dict] = None,
) -> list[tuple[str, DocumentRule]]:
    """The things this applicant has to provide, as ``(slot_id, rule)`` pairs.

    Every required rule that applies is one slot; the options inside a
    ``one_of`` rule share a slot. The slot id is the ``requirement_id``, unless
    several rules under that id apply at once (a partial scholarship needs both
    the award letter and a blocked account). Then each keeps its own rule id,
    so neither hides the other.
    """
    profile = dict(profile or {})
    groups: dict[str, list[DocumentRule]] = {}
    for doc in rules.documents:
        if doc.required and rules.applies_to(doc, profile):
            groups.setdefault(doc.requirement_id or doc.id, []).append(doc)
    return [
        (req_id if len(docs) == 1 else doc.id, doc)
        for req_id, docs in groups.items()
        for doc in docs
    ]


def requirement_doc_groups(
    rules: CountryRules,
    profile: Optional[dict] = None,
) -> dict[str, list[DocumentRule]]:
    """slot id -> the concrete, field-bearing documents that can fill it. Used by
    classify.py to score an upload's fields against each still-open slot."""
    return {
        slot_id: rules.alternatives(doc, profile)
        for slot_id, doc in requirement_slots(rules, profile)
    }


def build_guidance(
    rules: CountryRules,
    profile: Optional[dict] = None,
) -> "GuidanceReport":
    """Core guidance logic. Takes already-loaded rules so callers can inject
    rules in tests without hitting the filesystem."""
    from .report import GuidanceReport

    profile = dict(profile or {})
    attr_ids = rules.attribute_ids()

    requirements: list[dict] = []
    for slot_id, doc in requirement_slots(rules, profile):
        conditions = []
        if doc.applies_when is not None:
            conditions.append({
                "rule": doc.applies_when,
                "explanation": _aw.explain(doc.applies_when, profile, attributes=attr_ids),
            })
        requirements.append({
            "requirement_id": slot_id,
            "label": doc.label,
            "fulfill_with": [_doc_to_option(d) for d in rules.alternatives(doc, profile)],
            # The rule's own id. For a one_of group (e.g.
            # "health_insurance_stage1_under30") it never appears in
            # fulfill_with, but it is what the deterministic engine reports in
            # missing_documents; the frontend maps it back to the upload row.
            "doc_ids": [doc.id],
            # True only if every way of filling the slot needs the applicant to
            # be in Germany already; drives the "upload now" / "after you
            # register" split in the frontend.
            "post_arrival_only": rules.is_post_arrival_only(doc, profile),
            "conditions": conditions,
        })

    return GuidanceReport(
        applicant_country=rules.country,
        category=rules.category,
        category_label=rules.category_label,
        applicable_requirements=rules.applicable_requirements,
        requirements=requirements,
        process_steps=list(rules.process_steps),
        unanswered_questions=rules.open_questions(profile),
    )


def run_guidance(
    country: str,
    profile: Optional[dict] = None,
) -> "GuidanceReport":
    """Entry point: load rules for *country* and return a GuidanceReport for
    the given *profile*. Pass an empty or partial profile — unanswered_questions
    will tell the caller which attributes are still needed."""
    rules = load_country_rules(country)
    return build_guidance(rules, profile)
