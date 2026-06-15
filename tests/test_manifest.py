import json
from pathlib import Path

import pytest

from buerokratie.manifest import (
    ManifestError,
    build_manifest_from_dir,
    build_manifest_from_inputs,
    load_manifest,
)


def _write(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj))


def test_loads_valid_manifest(tmp_path: Path):
    _write(
        tmp_path / "manifest.json",
        {
            "applicant_country": "US",
            "files": [
                {"path": "passport.pdf", "doc_id": "passport"},
                {"path": "txn.pdf", "doc_id": "academic_transcript"},
            ],
        },
    )
    m = load_manifest(tmp_path)
    assert m.applicant_country == "US"
    assert {e.doc_id for e in m.entries} == {"passport", "academic_transcript"}
    by_id = m.by_doc_id()
    assert by_id["passport"].path == (tmp_path / "passport.pdf").resolve()


def test_missing_manifest_raises(tmp_path: Path):
    with pytest.raises(ManifestError, match="no manifest.json"):
        load_manifest(tmp_path)


def test_duplicate_doc_id_rejected(tmp_path: Path):
    _write(
        tmp_path / "manifest.json",
        {
            "applicant_country": "US",
            "files": [
                {"path": "a.pdf", "doc_id": "passport"},
                {"path": "b.pdf", "doc_id": "passport"},
            ],
        },
    )
    with pytest.raises(ManifestError, match="more than once"):
        load_manifest(tmp_path)


@pytest.mark.parametrize(
    "broken",
    [
        {},
        {"applicant_country": "US"},
        {"applicant_country": "", "files": []},
        {"applicant_country": "US", "files": [{"path": "a"}]},
        {"applicant_country": "US", "files": [{"doc_id": "x"}]},
    ],
)
def test_structural_errors(tmp_path: Path, broken):
    _write(tmp_path / "manifest.json", broken)
    with pytest.raises(ManifestError):
        load_manifest(tmp_path)


# --- build_manifest_from_inputs: the in-memory frontend seam ---

def test_from_inputs_builds_manifest(tmp_path: Path):
    a = tmp_path / "passport.pdf"
    b = tmp_path / "scan_xyz.pdf"
    m = build_manifest_from_inputs(
        "US",
        [(a, "passport"), (b, "blocked_account")],
        profile={"funding_source": "savings"},
    )
    assert m.applicant_country == "US"
    assert m.profile == {"funding_source": "savings"}
    by_id = m.by_doc_id()
    # absolute caller paths are preserved (resolved)
    assert by_id["passport"].path == a.resolve()
    assert by_id["blocked_account"].path == b.resolve()


def test_from_inputs_defaults_empty_profile(tmp_path: Path):
    m = build_manifest_from_inputs("US", [(tmp_path / "a.pdf", "passport")])
    assert m.profile == {}


def test_from_inputs_empty_country_rejected(tmp_path: Path):
    with pytest.raises(ManifestError):
        build_manifest_from_inputs("  ", [(tmp_path / "a.pdf", "passport")])


def test_from_inputs_empty_doc_id_rejected(tmp_path: Path):
    with pytest.raises(ManifestError):
        build_manifest_from_inputs("US", [(tmp_path / "a.pdf", "")])


def test_from_inputs_duplicate_doc_id_rejected(tmp_path: Path):
    with pytest.raises(ManifestError, match="more than once"):
        build_manifest_from_inputs(
            "US", [(tmp_path / "a.pdf", "passport"), (tmp_path / "b.pdf", "passport")]
        )


# --- build_manifest_from_dir: the filename-convention CLI seam ---

def test_from_dir_maps_stem_to_doc_id(tmp_path: Path):
    (tmp_path / "passport.pdf").write_bytes(b"%PDF-")
    (tmp_path / "academic_transcript.pdf").write_bytes(b"%PDF-")
    m = build_manifest_from_dir(tmp_path, "US", profile={"funding_source": "savings"})
    assert m.applicant_country == "US"
    assert m.profile == {"funding_source": "savings"}
    by_id = m.by_doc_id()
    assert set(by_id) == {"passport", "academic_transcript"}
    assert by_id["passport"].path == (tmp_path / "passport.pdf").resolve()


def test_from_dir_skips_manifest_and_non_pdf(tmp_path: Path):
    (tmp_path / "passport.pdf").write_bytes(b"%PDF-")
    (tmp_path / "manifest.json").write_text("{}")
    (tmp_path / "notes.txt").write_text("ignore me")
    m = build_manifest_from_dir(tmp_path, "US")
    assert {e.doc_id for e in m.entries} == {"passport"}


def test_from_dir_is_case_insensitive_on_extension(tmp_path: Path):
    (tmp_path / "passport.PDF").write_bytes(b"%PDF-")
    m = build_manifest_from_dir(tmp_path, "US")
    assert {e.doc_id for e in m.entries} == {"passport"}
