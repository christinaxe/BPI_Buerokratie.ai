"""Generate the two Path-2 (Review) demo folders for the live demo.

  demo/clean/   - a complete, internally-consistent Turkish application. The
                  engine should find nothing wrong: every problem list comes
                  back empty.
  demo/broken/  - the same application with eight problems deliberately
                  planted (see the comments above _broken_docs). The engine
                  should flag each one.

Run it from the repo root:

    python -m demo.generate_demo

It writes synthetic AcroForm PDFs plus a manifest.json into each folder, the
same shape `python -m buerokratie <folder>` consumes. The PDFs are built against
the current rules/tr.yaml required-document set, not the older test fixtures.

Every page carries a "SYNTHETIC DEMO DATA - NOT REAL" watermark so a stray file
can never be mistaken for a real document. This generator is intentionally
self-contained (it does not import the test fixtures) so the demo folder is a
standalone deliverable.
"""
from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib.colors import HexColor, lightgrey
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

HERE = Path(__file__).parent

PROFILE = {
    "age_at_enrollment": 24,
    "visa_stage_insurance_choice": "pre_arranged_gkv",
    "program_language": "english",
    "prior_degree_in_english": True,
    "university_accepts_moi": True,
    "has_german_academic_credential": False,
    "has_dsd_ii": False,
    "funding_source": "savings",
}


def _watermark(c: canvas.Canvas) -> None:
    c.saveState()
    c.setFont("Helvetica-Bold", 44)
    c.setFillColor(HexColor("#f0c0c0"))
    c.translate(LETTER[0] / 2, LETTER[1] / 2)
    c.rotate(35)
    c.drawCentredString(0, 0, "SYNTHETIC DEMO DATA")
    c.drawCentredString(0, -55, "NOT REAL")
    c.restoreState()


def _make_pdf(out_path: Path, title: str, fields: list[tuple[str, str, str]]) -> None:
    """Build a one-page PDF with text labels and AcroForm text fields.

    `fields` is a list of (field_id, display_label, value) tuples. field_id is
    what pypdf reports back as the AcroForm field name and must match the field
    id in rules/tr.yaml so the extractor can read it. A document with no fields
    just gets a titled page.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(out_path), pagesize=LETTER)
    _watermark(c)

    c.setFont("Helvetica-Bold", 16)
    c.drawString(72, 720, title)

    y = 680
    for fid, label, value in fields:
        c.setFont("Helvetica", 11)
        c.drawString(72, y, f"{label}:")
        c.acroForm.textfield(
            name=fid,
            value=value,
            x=240,
            y=y - 4,
            width=260,
            height=18,
            borderWidth=0,
            fillColor=lightgrey,
            forceBorder=False,
            fontName="Helvetica",
            fontSize=11,
        )
        y -= 32

    c.showPage()
    c.save()


# Document content. Doc IDs match the required documents in rules/tr.yaml for
# an under-30 Turkish applicant who chooses pre-arranged GKV, English-medium
# proof via MOI, and savings via a blocked account.
def _clean_docs() -> dict[str, tuple[str, str, list[tuple[str, str, str]]]]:
    return {
        "passport": (
            "passport.pdf",
            "Passport - bio page (synthetic)",
            [
                ("surname", "Surname", "Yilmaz"),
                ("given_names", "Given names", "Elif"),
                ("date_of_birth", "Date of birth (YYYY-MM-DD)", "1999-04-12"),
                ("passport_number", "Passport number", "U12345678"),
                ("nationality", "Nationality", "TUR"),
            ],
        ),
        "national_visa_form": (
            "national_visa_form.pdf",
            "National visa application (synthetic)",
            [
                ("surname", "Surname", "Yilmaz"),
                ("given_names", "Given names", "Elif"),
                ("nationality", "Nationality", "TUR"),
            ],
        ),
        "biometric_photos": (
            "biometric_photos.pdf",
            "Biometric passport photos (synthetic)",
            [],
        ),
        "admission_letter": (
            "admission_letter.pdf",
            "University admission letter (synthetic)",
            [
                ("university_name", "University name", "Technische Universitaet Berlin"),
                ("program_name", "Programme / degree name", "M.Sc. Data Engineering"),
                ("semester_start", "Semester start date", "2025-10-01"),
            ],
        ),
        "transcript_of_records": (
            "transcript_of_records.pdf",
            "Transcript of Records (synthetic)",
            [
                ("issuing_institution", "Issuing institution", "Istanbul Technical University"),
                ("degree_program", "Degree programme", "Computer Engineering"),
                ("cgpa", "Cumulative GPA", "3.42"),
                ("graduation_status", "Graduation status", "Completed"),
            ],
        ),
        "pre_arranged_gkv": (
            "pre_arranged_gkv.pdf",
            "Pre-arranged GKV confirmation (synthetic)",
            [("insurer_name", "Insurer", "Techniker Krankenkasse")],
        ),
        "moi_letter": (
            "moi_letter.pdf",
            "Medium of Instruction letter (synthetic)",
            [],
        ),
        "blocked_account": (
            "blocked_account.pdf",
            "Blocked-account confirmation (synthetic)",
            [
                ("bank_name", "Issuing bank / provider", "Fintiba GmbH"),
                ("amount_eur", "Amount (EUR)", "11904.00"),
            ],
        ),
        "proof_of_german_residence": (
            "proof_of_german_residence.pdf",
            "Anmeldebescheinigung (synthetic)",
            [("registered_address", "Registered address", "Musterstrasse 1, 10115 Berlin")],
        ),
        "residence_permit_fee": (
            "residence_permit_fee.pdf",
            "Residence permit fee receipt (synthetic)",
            [],
        ),
    }


def _broken_docs() -> dict[str, tuple[str, str, list[tuple[str, str, str]]]]:
    docs = _clean_docs()
    # 1 + 2: planted name mismatch (Demir) and nationality conflict (GBR) on
    # the visa form.
    docs["national_visa_form"] = (
        "national_visa_form.pdf",
        "National visa application (synthetic)",
        [
            ("surname", "Surname", "Demir"),
            ("given_names", "Given names", "Elif"),
            ("nationality", "Nationality", "GBR"),
        ],
    )
    # 3: empty required field - blocked-account amount left blank.
    docs["blocked_account"] = (
        "blocked_account.pdf",
        "Blocked-account confirmation (synthetic)",
        [
            ("bank_name", "Issuing bank / provider", "Fintiba GmbH"),
            ("amount_eur", "Amount (EUR)", ""),
        ],
    )
    # 4: planted date-of-birth conflict - the transcript shows a different
    # DOB than the passport (passport has 1999-04-12).
    docs["transcript_of_records"] = (
        "transcript_of_records.pdf",
        "Transcript of Records (synthetic)",
        [
            ("issuing_institution", "Issuing institution", "Istanbul Technical University"),
            ("degree_program", "Degree programme", "Computer Engineering"),
            ("cgpa", "Cumulative GPA", "3.42"),
            ("graduation_status", "Graduation status", "Completed"),
            ("date_of_birth", "Date of birth", "2003-11-02"),
        ],
    )
    # 5: empty required field - admission letter's semester start left blank.
    docs["admission_letter"] = (
        "admission_letter.pdf",
        "University admission letter (synthetic)",
        [
            ("university_name", "University name", "Technische Universitaet Berlin"),
            ("program_name", "Programme / degree name", "M.Sc. Data Engineering"),
            ("semester_start", "Semester start date", ""),
        ],
    )
    # 6, 7, 8: missing documents - drop the biometric photos, MOI letter, and
    # pre-arranged GKV confirmation entirely.
    del docs["biometric_photos"]
    del docs["moi_letter"]
    del docs["pre_arranged_gkv"]
    return docs


def _write_folder(name: str, docs: dict) -> Path:
    base = HERE / name
    base.mkdir(parents=True, exist_ok=True)
    # Clear PDFs from a previous run first — otherwise a doc dropped from
    # `docs` since the last generation (e.g. when _broken_docs() stops
    # planting a document as missing) would leave its old PDF behind,
    # orphaned and no longer listed in manifest.json.
    for stale in base.glob("*.pdf"):
        stale.unlink()
    files = []
    for doc_id, (filename, title, fields) in docs.items():
        _make_pdf(base / filename, title, fields)
        files.append({"path": filename, "doc_id": doc_id})
    manifest = {"applicant_country": "TR", "profile": PROFILE, "files": files}
    (base / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return base


def generate_all() -> None:
    clean = _write_folder("clean", _clean_docs())
    broken = _write_folder("broken", _broken_docs())
    print(f"Wrote {clean} ({len(_clean_docs())} docs)")
    print(f"Wrote {broken} ({len(_broken_docs())} docs - biometric_photos, moi_letter, pre_arranged_gkv omitted)")


if __name__ == "__main__":
    generate_all()
