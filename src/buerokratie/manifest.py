"""Per-applicant manifest.json loader.

The manifest is the user-declared mapping from physical files to logical
document IDs (see docs/design-decisions.md #13). For a PoC it beats filename
conventions and an ML classifier.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


class ManifestError(ValueError):
    """Raised when an applicant manifest is structurally invalid."""


@dataclass(frozen=True)
class ManifestEntry:
    path: Path        # absolute, resolved against the applicant dir
    doc_id: str


@dataclass(frozen=True)
class Manifest:
    applicant_country: str
    applicant_dir: Path
    entries: tuple[ManifestEntry, ...]
    # applicant-profile answers (age, funding_source, ...) that drive the
    # conditional `applies_when` rules. Empty == nothing declared/inferred yet.
    profile: dict = field(default_factory=dict)

    def by_doc_id(self) -> dict[str, ManifestEntry]:
        return {e.doc_id: e for e in self.entries}


def _require_country(country: object, *, where: str) -> str:
    if not isinstance(country, str) or not country.strip():
        raise ManifestError(f"{where}: 'applicant_country' missing or not a string")
    return country


def _resolve_entries(
    applicant_dir: Path,
    pairs: "list[tuple[object, object]]",
    *,
    where: str,
) -> tuple[ManifestEntry, ...]:
    """Validate doc_ids, reject duplicates, and resolve each path.

    ``pairs`` is ``(path, doc_id)``; an absolute path ignores ``applicant_dir``
    (pathlib's ``/`` semantics), so the same code serves both folder-relative
    manifest entries and the absolute temp files a frontend hands us.
    """
    applicant_dir = Path(applicant_dir)
    entries: list[ManifestEntry] = []
    seen: set[str] = set()
    for path, doc_id in pairs:
        if not isinstance(doc_id, str) or not doc_id.strip():
            raise ManifestError(f"{where}: doc_id missing or not a string")
        if doc_id in seen:
            raise ManifestError(f"{where}: doc_id '{doc_id}' listed more than once")
        seen.add(doc_id)
        full = (applicant_dir / path).resolve()
        entries.append(ManifestEntry(path=full, doc_id=doc_id))
    return tuple(entries)


def build_manifest_from_inputs(
    country: str,
    files: "list[tuple[object, str]]",
    *,
    profile: Optional[dict] = None,
    applicant_dir: Optional[Path] = None,
) -> Manifest:
    """Build a Manifest from explicit ``(path, doc_id)`` pairs — the in-memory
    seam a localhost frontend calls with the doc types and profile answers it
    collected at upload. No manifest.json on disk."""
    where = "build_manifest_from_inputs"
    country = _require_country(country, where=where)
    base = Path(applicant_dir) if applicant_dir is not None else Path.cwd()
    entries = _resolve_entries(base, list(files), where=where)
    return Manifest(
        applicant_country=country,
        applicant_dir=base.resolve(),
        entries=entries,
        profile=dict(profile or {}),
    )


def build_manifest_from_dir(
    applicant_dir: Path,
    country: str,
    *,
    profile: Optional[dict] = None,
) -> Manifest:
    """Build a Manifest by scanning a folder under the convention
    ``filename stem == doc_id`` (e.g. ``passport.pdf`` -> ``passport``). Skips
    manifest.json and non-PDFs. Unknown stems are harmless: the deterministic
    engine only consumes doc_ids that appear in the rules."""
    applicant_dir = Path(applicant_dir).resolve()
    pairs = [
        (p, p.stem)
        for p in sorted(applicant_dir.iterdir())
        if p.is_file() and p.suffix.lower() == ".pdf"
    ]
    return build_manifest_from_inputs(
        country, pairs, profile=profile, applicant_dir=applicant_dir
    )


def load_manifest(applicant_dir: Path) -> Manifest:
    applicant_dir = Path(applicant_dir).resolve()
    manifest_path = applicant_dir / "manifest.json"
    if not manifest_path.exists():
        raise ManifestError(f"no manifest.json in {applicant_dir}")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))

    if not isinstance(raw, dict):
        raise ManifestError(f"{manifest_path}: top level must be an object")

    country = _require_country(raw.get("applicant_country"), where=str(manifest_path))

    files_raw = raw.get("files")
    if not isinstance(files_raw, list):
        raise ManifestError(f"{manifest_path}: 'files' must be a list")

    profile = raw.get("profile", {})
    if not isinstance(profile, dict):
        raise ManifestError(f"{manifest_path}: 'profile' must be an object if present")

    # validate per-file shape here (the path field is JSON-specific), then hand
    # the (path, doc_id) pairs to the shared resolver for dedup + resolution.
    # we don't require the file to exist yet — the deterministic test cases stub
    # extraction; extractor tests assert existence themselves.
    pairs: list[tuple[object, object]] = []
    for i, f in enumerate(files_raw):
        if not isinstance(f, dict):
            raise ManifestError(f"{manifest_path}: files[{i}] must be an object")
        path_str = f.get("path")
        if not isinstance(path_str, str) or not path_str.strip():
            raise ManifestError(f"{manifest_path}: files[{i}].path missing")
        pairs.append((path_str, f.get("doc_id")))

    entries = _resolve_entries(applicant_dir, pairs, where=str(manifest_path))

    return Manifest(
        applicant_country=country,
        applicant_dir=applicant_dir,
        entries=entries,
        profile=dict(profile),
    )
