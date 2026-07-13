"""Guidance mode (Mode 1): given a country + profile, return what documents are
required and the timeline for each — no uploaded files needed.

The same applies_when logic used by the deterministic document-check engine
drives this output, so the two modes stay in sync automatically. The difference
is that here we return *what to get* (requirements + timeline + sources) instead
of *what is wrong with what you submitted*.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Mapping, Optional

from . import applies_when as _aw
from .rules import CountryRules, DocumentRule, load_country_rules


def _doc_applies(doc: DocumentRule, profile: Mapping, attr_ids: set) -> bool:
    if doc.applies_when is None:
        return True
    return _aw.evaluate(doc.applies_when, profile, attributes=attr_ids)


def _doc_to_option(doc: DocumentRule) -> dict:
    return {
        "doc_id": doc.id,
        "label": doc.label,
        "source": doc.source,
        "how_to_obtain": doc.how_to_obtain,
        "timeline": doc.timeline,
        "is_conditional": doc.applies_when is not None,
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
    doc_lookup = {doc.id: doc for doc in rules.documents}
    needed_attrs: set[str] = set()

    # Collect every required document whose applies_when is satisfied
    required_docs: list[DocumentRule] = []
    for doc in rules.documents:
        if not doc.required:
            continue
        if doc.applies_when is not None:
            needed_attrs |= _aw.referenced_attributes(doc.applies_when, attr_ids)
        if _doc_applies(doc, profile, attr_ids):
            required_docs.append(doc)

    # Group by requirement_id (fall back to doc.id when not set)
    groups: dict[str, list[DocumentRule]] = defaultdict(list)
    group_order: list[str] = []
    for doc in required_docs:
        req_id = doc.requirement_id or doc.id
        if req_id not in groups:
            group_order.append(req_id)
        groups[req_id].append(doc)

    # Build the human-facing requirements list
    requirements: list[dict] = []
    for req_id in group_order:
        docs = groups[req_id]
        fulfill_with: list[dict] = []
        label = docs[0].label

        for doc in docs:
            if doc.one_of:
                # Virtual group node — show each alternative so the user
                # knows they can pick any one of them
                label = doc.label
                for alt_id in doc.one_of:
                    alt = doc_lookup.get(alt_id)
                    if alt:
                        fulfill_with.append(_doc_to_option(alt))
            else:
                fulfill_with.append(_doc_to_option(doc))

        # True only if every way of fulfilling this requirement is something
        # the applicant is physically unable to obtain before arriving in
        # Germany (e.g. a residence permit). Drives the split between the
        # "upload now" checklist and the "you'll need this after you
        # register" list on the frontend — see rules.is_post_arrival_only.
        post_arrival_only = bool(docs) and all(
            rules.is_post_arrival_only(doc) for doc in docs
        )

        requirements.append({
            "requirement_id": req_id,
            "label": label,
            "fulfill_with": fulfill_with,
            "post_arrival_only": post_arrival_only,
        })

    unanswered = sorted(a for a in needed_attrs if a not in profile)

    return GuidanceReport(
        applicant_country=rules.country,
        category=rules.category,
        category_label=rules.category_label,
        applicable_requirements=rules.applicable_requirements,
        requirements=requirements,
        process_steps=list(rules.process_steps),
        unanswered_questions=unanswered,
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
