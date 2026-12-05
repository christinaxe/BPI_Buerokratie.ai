"""Load and validate per-country YAML rule sets.

A rule set is plain data: required documents and the expected fields for
each. Adding a country = adding a YAML file. See `rules/us.yaml` for shape.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

import yaml

from . import applies_when as _aw
from .config import RULES_DIR

VALID_SOURCE_TYPES = {"digital_pdf", "scanned_pdf", "image"}
VALID_PROFILE_TYPES = {"int", "bool", "string", "enum"}
VALID_PROFILE_SOURCES = {"extracted", "declared"}


class RuleSchemaError(ValueError):
    """Raised when a rule file is structurally invalid."""


@dataclass(frozen=True)
class ProfileAttr:
    """A declared applicant-profile attribute the rules branch on."""
    id: str
    type: str
    source: str                      # "extracted" (from a doc) or "declared" (asked)
    values: tuple[str, ...] = ()     # allowed values for type == "enum"


@dataclass(frozen=True)
class FieldRule:
    id: str
    label: str
    required: bool
    expected_pattern: Optional[str] = None  # regex hint, used by the LLM prompt
    notes: Optional[str] = None


@dataclass(frozen=True)
class DocumentRule:
    id: str
    label: str
    source_type: str
    required: bool
    fields: tuple[FieldRule, ...] = ()
    # if set, this doc is a virtual "any of these doc_ids satisfies me" group
    one_of: tuple[str, ...] = ()
    notes: Optional[str] = None
    # conditional requirement: only required when this expression is true for
    # the applicant profile (None == always required). See applies_when.py.
    applies_when: Optional[str] = None
    # map rule field id -> candidate PDF AcroForm field names (for official
    # forms whose field names differ from our ids). See extract/pdf_form.py.
    field_aliases: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # guidance fields — used by run_guidance() to produce requirement + timeline output
    requirement_id: Optional[str] = None
    source: Optional[str] = None
    how_to_obtain: Optional[str] = None
    timeline: Optional[dict] = field(default=None, hash=False)


@dataclass(frozen=True)
class CountryRules:
    country: str
    documents: tuple[DocumentRule, ...]
    profile_schema: tuple[ProfileAttr, ...] = ()
    # top-level category fields from the YAML
    category: Optional[int] = None
    category_label: Optional[str] = None
    applicable_requirements: dict = field(default_factory=dict, hash=False)
    process_steps: tuple = ()

    def document(self, doc_id: str) -> Optional[DocumentRule]:
        for d in self.documents:
            if d.id == doc_id:
                return d
        return None

    def attribute_ids(self) -> set[str]:
        return {a.id for a in self.profile_schema}

    def applies_to(self, doc: DocumentRule, profile: Mapping) -> bool:
        """True when *doc*'s ``applies_when`` holds for *profile* (or it has none)."""
        if doc.applies_when is None:
            return True
        return _aw.evaluate(doc.applies_when, profile, attributes=self.attribute_ids())

    def is_ruled_out(self, doc: DocumentRule, profile: Mapping) -> bool:
        """True only when *doc*'s condition is settled and False. While an
        answer is still missing the document stays possible."""
        if doc.applies_when is None:
            return False
        if _aw.undetermined(doc.applies_when, profile, attributes=self.attribute_ids()):
            return False
        return not self.applies_to(doc, profile)

    def alternatives(
        self, doc: DocumentRule, profile: Optional[Mapping] = None
    ) -> list[DocumentRule]:
        """The concrete documents that can satisfy *doc* for this applicant: the
        options of a ``one_of`` group that are not ruled out, or *doc* itself."""
        if not doc.one_of:
            return [doc]
        options = (self.document(alt_id) for alt_id in doc.one_of)
        return [
            d for d in options
            if d is not None and not self.is_ruled_out(d, profile or {})
        ]

    def open_questions(self, profile: Mapping) -> list[str]:
        """Profile attributes still needed to settle this applicant's checklist,
        in ``profile_schema`` order (so broad questions come first)."""
        attrs = self.attribute_ids()

        def missing(doc: DocumentRule) -> set[str]:
            if doc.applies_when is None:
                return set()
            return _aw.undetermined(doc.applies_when, profile, attributes=attrs)

        needed: set[str] = set()
        for doc in self.documents:
            if not doc.required:
                continue
            needed |= missing(doc)
            if doc.one_of and self.applies_to(doc, profile):
                for alt_id in doc.one_of:
                    alt = self.document(alt_id)
                    if alt is not None:
                        needed |= missing(alt)
        return [a.id for a in self.profile_schema if a.id in needed]

    def is_post_arrival_only(
        self, doc: DocumentRule, profile: Optional[Mapping] = None
    ) -> bool:
        """True when *doc* can only ever be satisfied by document(s) the
        applicant is physically unable to obtain before landing in Germany
        (e.g. a residence permit, or an Anmeldebescheinigung).

        For a ``one_of`` group this is true only if *every* option open to the
        applicant is post-arrival — if at least one (e.g. private insurance
        bought from abroad) can be obtained pre-departure, the requirement is
        still something the applicant can act on now, so it stays in the
        pre-departure checklist.
        """
        options = self.alternatives(doc, profile)
        return bool(options) and all(_phase(d) == "post_arrival" for d in options)


def _phase(doc: DocumentRule) -> Optional[str]:
    return (doc.timeline or {}).get("phase") if doc.timeline else None


def load_country_rules(country_code: str, rules_dir: Path = RULES_DIR) -> CountryRules:
    """Read `rules/<code>.yaml` and return a validated CountryRules."""
    path = rules_dir / f"{country_code.lower()}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"no rule file for country '{country_code}' at {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return _parse_country(raw, source=str(path))


def _parse_country(raw: object, source: str) -> CountryRules:
    if not isinstance(raw, dict):
        raise RuleSchemaError(f"{source}: top level must be a mapping")
    country = raw.get("country")
    if not isinstance(country, str) or not country.strip():
        raise RuleSchemaError(f"{source}: 'country' must be a non-empty string")
    profile_schema = _parse_profile_schema(raw.get("profile_schema"), source=source)
    attr_ids = {a.id for a in profile_schema}

    docs_raw = raw.get("documents")
    if not isinstance(docs_raw, list) or not docs_raw:
        raise RuleSchemaError(f"{source}: 'documents' must be a non-empty list")

    docs: list[DocumentRule] = []
    seen_ids: set[str] = set()
    for i, d in enumerate(docs_raw):
        doc = _parse_doc(d, source=f"{source} documents[{i}]")
        if doc.id in seen_ids:
            raise RuleSchemaError(f"{source}: duplicate document id '{doc.id}'")
        seen_ids.add(doc.id)
        docs.append(doc)

    for d in docs:
        # validate one_of references point at real doc ids in the same file
        for ref in d.one_of:
            if ref not in seen_ids:
                raise RuleSchemaError(
                    f"{source}: document '{d.id}' one_of references unknown doc '{ref}'"
                )
        # validate applies_when parses; a conditional needs a profile_schema
        if d.applies_when is not None:
            if not attr_ids and _referenced_names(d.applies_when):
                raise RuleSchemaError(
                    f"{source}: document '{d.id}' uses applies_when but the file "
                    f"declares no profile_schema"
                )
            try:
                _aw.evaluate(d.applies_when, {}, attributes=attr_ids)  # parse check
            except _aw.ConditionError as e:
                raise RuleSchemaError(
                    f"{source}: document '{d.id}' has invalid applies_when: {e}"
                ) from e

    category_raw = raw.get("category")
    process_steps_raw = raw.get("process_steps", [])
    if not isinstance(process_steps_raw, list):
        process_steps_raw = []

    return CountryRules(
        country=country,
        documents=tuple(docs),
        profile_schema=profile_schema,
        category=int(category_raw) if category_raw is not None else None,
        category_label=raw.get("category_label"),
        applicable_requirements=dict(raw.get("applicable_requirements") or {}),
        process_steps=tuple(
            dict(s) for s in process_steps_raw if isinstance(s, dict)
        ),
    )


def _referenced_names(expr: str) -> set[str]:
    import ast
    return {n.id for n in ast.walk(ast.parse(expr, mode="eval"))
            if isinstance(n, ast.Name) and n.id.lower() not in ("true", "false", "none", "null")}


def _parse_profile_schema(raw: object, source: str) -> tuple[ProfileAttr, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise RuleSchemaError(f"{source}: 'profile_schema' must be a list")
    attrs: list[ProfileAttr] = []
    seen: set[str] = set()
    for i, a in enumerate(raw):
        where = f"{source} profile_schema[{i}]"
        if not isinstance(a, dict):
            raise RuleSchemaError(f"{where}: must be a mapping")
        aid = a.get("id")
        if not isinstance(aid, str) or not aid.strip():
            raise RuleSchemaError(f"{where}: 'id' must be a non-empty string")
        if aid in seen:
            raise RuleSchemaError(f"{where}: duplicate attribute id '{aid}'")
        seen.add(aid)
        atype = a.get("type")
        if atype not in VALID_PROFILE_TYPES:
            raise RuleSchemaError(
                f"{where}: 'type' must be one of {sorted(VALID_PROFILE_TYPES)}"
            )
        asource = a.get("source")
        if asource not in VALID_PROFILE_SOURCES:
            raise RuleSchemaError(
                f"{where}: 'source' must be one of {sorted(VALID_PROFILE_SOURCES)}"
            )
        values = a.get("values", [])
        if atype == "enum" and (not isinstance(values, list) or not values):
            raise RuleSchemaError(f"{where}: enum attribute needs a non-empty 'values' list")
        attrs.append(ProfileAttr(id=aid, type=atype, source=asource, values=tuple(values)))
    return tuple(attrs)


def _parse_doc(d: object, source: str) -> DocumentRule:
    if not isinstance(d, dict):
        raise RuleSchemaError(f"{source}: must be a mapping")
    doc_id = d.get("id")
    label = d.get("label")
    if not isinstance(doc_id, str) or not doc_id.strip():
        raise RuleSchemaError(f"{source}: 'id' must be a non-empty string")
    if not isinstance(label, str) or not label.strip():
        raise RuleSchemaError(f"{source}: 'label' must be a non-empty string")
    required = bool(d.get("required", True))

    applies_when = d.get("applies_when")
    if applies_when is not None and not isinstance(applies_when, str):
        raise RuleSchemaError(f"{source}: 'applies_when' must be a string")

    one_of_raw = d.get("one_of")
    if one_of_raw is not None:
        if not isinstance(one_of_raw, list) or not all(isinstance(x, str) for x in one_of_raw):
            raise RuleSchemaError(f"{source}: 'one_of' must be a list of strings")
        return DocumentRule(
            id=doc_id, label=label, source_type="virtual",
            required=required, one_of=tuple(one_of_raw),
            notes=d.get("notes"), applies_when=applies_when,
            requirement_id=d.get("requirement_id"),
        )

    source_type = d.get("source_type")
    if source_type not in VALID_SOURCE_TYPES:
        raise RuleSchemaError(
            f"{source}: 'source_type' must be one of {sorted(VALID_SOURCE_TYPES)}, got {source_type!r}"
        )

    fields_raw = d.get("fields", [])
    if not isinstance(fields_raw, list):
        raise RuleSchemaError(f"{source}: 'fields' must be a list (or omitted)")
    fields_parsed: list[FieldRule] = []
    seen_field_ids: set[str] = set()
    for j, f_raw in enumerate(fields_raw):
        f = _parse_field(f_raw, source=f"{source} fields[{j}]")
        if f.id in seen_field_ids:
            raise RuleSchemaError(f"{source}: duplicate field id '{f.id}'")
        seen_field_ids.add(f.id)
        fields_parsed.append(f)

    field_aliases = _parse_field_aliases(d.get("field_aliases"), source=source)

    timeline = d.get("timeline")
    if timeline is not None and not isinstance(timeline, dict):
        raise RuleSchemaError(f"{source}: 'timeline' must be a mapping if present")

    return DocumentRule(
        id=doc_id, label=label, source_type=source_type,
        required=required, fields=tuple(fields_parsed),
        notes=d.get("notes"), applies_when=applies_when,
        field_aliases=field_aliases,
        requirement_id=d.get("requirement_id"),
        source=d.get("source"),
        how_to_obtain=d.get("how_to_obtain"),
        timeline=dict(timeline) if timeline else None,
    )


def _parse_field_aliases(raw: object, source: str) -> dict[str, tuple[str, ...]]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise RuleSchemaError(f"{source}: 'field_aliases' must be a mapping")
    out: dict[str, tuple[str, ...]] = {}
    for fid, names in raw.items():
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise RuleSchemaError(
                f"{source}: field_aliases['{fid}'] must be a list of strings"
            )
        out[str(fid)] = tuple(names)
    return out


def _parse_field(f: object, source: str) -> FieldRule:
    if not isinstance(f, dict):
        raise RuleSchemaError(f"{source}: must be a mapping")
    fid = f.get("id")
    label = f.get("label")
    if not isinstance(fid, str) or not fid.strip():
        raise RuleSchemaError(f"{source}: 'id' must be a non-empty string")
    if not isinstance(label, str) or not label.strip():
        raise RuleSchemaError(f"{source}: 'label' must be a non-empty string")
    required = bool(f.get("required", True))
    pattern = f.get("expected_pattern")
    if pattern is not None:
        if not isinstance(pattern, str):
            raise RuleSchemaError(f"{source}: 'expected_pattern' must be a string")
        try:
            re.compile(pattern)
        except re.error as e:
            raise RuleSchemaError(f"{source}: invalid 'expected_pattern' regex: {e}") from e
    notes = f.get("notes")
    if notes is not None and not isinstance(notes, str):
        raise RuleSchemaError(f"{source}: 'notes' must be a string")
    return FieldRule(id=fid, label=label, required=required,
                     expected_pattern=pattern, notes=notes)


def is_filled(raw_value: Optional[str], source_type: str) -> bool:
    """Single source of truth for 'is this field considered filled'.

    Tuned per source so OCR noise (lone punctuation, single chars) doesn't
    register as content. See docs/design-decisions.md #14.
    """
    if raw_value is None:
        return False
    s = raw_value.strip()
    if not s:
        return False
    if source_type in ("scanned_pdf", "image"):
        return len(s) >= 2 and any(ch.isalnum() for ch in s)
    return True
