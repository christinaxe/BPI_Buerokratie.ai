"""Guidance mode: given a country + profile, return what documents are
required and the timeline for each — no uploaded files needed.

The same applies_when logic used by the deterministic document-check engine
drives this output, so the two modes stay in sync automatically. The difference
is that here we return *what to get* (requirements + timeline + sources) instead
of *what is wrong with what you submitted*.
"""
from __future__ import annotations

from collections import defaultdict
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


def expand_alternatives(
    docs: list[DocumentRule],
    doc_lookup: dict[str, DocumentRule],
) -> list[DocumentRule]:
    """Expand any ``one_of`` virtual group docs into their concrete,
    field-bearing alternatives; plain docs pass through unchanged. Used both
    to build the user-facing ``fulfill_with`` options and (by classify.py) to
    find the docs to score an uploaded file's fields against."""
    expanded: list[DocumentRule] = []
    for doc in docs:
        if doc.one_of:
            for alt_id in doc.one_of:
                alt = doc_lookup.get(alt_id)
                if alt:
                    expanded.append(alt)
        else:
            expanded.append(doc)
    return expanded


def requirement_doc_groups(
    rules: CountryRules,
    profile: Optional[dict] = None,
) -> dict[str, list[DocumentRule]]:
    """requirement_id -> concrete, field-bearing DocumentRule alternatives
    (``one_of`` expanded), gated by the same ``required``/``applies_when``
    rules as :func:`build_guidance`. Used by classify.py to score an upload's
    extracted fields against each still-open requirement."""
    profile = dict(profile or {})
    doc_lookup = {doc.id: doc for doc in rules.documents}
    groups: dict[str, list[DocumentRule]] = defaultdict(list)
    for doc in rules.documents:
        if not doc.required or not rules.applies_to(doc, profile):
            continue
        groups[doc.requirement_id or doc.id].append(doc)
    return {
        req_id: expand_alternatives(docs, doc_lookup)
        for req_id, docs in groups.items()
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
        if rules.applies_to(doc, profile):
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
        label = docs[0].label
        for doc in docs:
            if doc.one_of:
                # Virtual group node — label comes from the group, not the
                # individual alternatives the user can pick from
                label = doc.label
        # One entry per doc in this group with its own applies_when —
        # computed on the pre-expansion `docs`, not `fulfill_with`: a
        # one_of umbrella doc (e.g. health_insurance_under30) carries the
        # condition and disappears after expand_alternatives(), while its
        # leaf alternatives never had one of their own. This is also what
        # lets a requirement_id with multiple simultaneously-true
        # conditions (e.g. proof_of_funds under funding_source ==
        # partial_scholarship, which satisfies both scholarship_letter and
        # blocked_account at once) report every reason, not just one.
        conditions = [
            {
                "rule": doc.applies_when,
                "explanation": _aw.explain(doc.applies_when, profile, attributes=attr_ids),
            }
            for doc in docs
            if doc.applies_when is not None
        ]

        fulfill_with = [_doc_to_option(d) for d in expand_alternatives(docs, doc_lookup)]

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
            # Pre-expansion doc ids for this requirement (before
            # expand_alternatives() replaces a one_of umbrella doc with its
            # leaf alternatives). A one_of group's own id — e.g.
            # "health_insurance_stage1_under30" — never appears in
            # fulfill_with, but is exactly what the deterministic engine
            # reports in missing_documents when none of its alternatives are
            # present. The frontend uses this to map that id back to the
            # fulfill_with[0] row it actually rendered.
            "doc_ids": [d.id for d in docs],
            "post_arrival_only": post_arrival_only,
            "conditions": conditions,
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
