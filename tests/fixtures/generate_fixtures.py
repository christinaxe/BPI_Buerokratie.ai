"""Generate synthetic AcroForm PDFs for the test fixtures.

Run via the pytest session fixture in tests/conftest.py — no need to invoke
manually unless you want to inspect the PDFs by hand:

    python -m tests.fixtures.generate_fixtures

Every page carries a "SYNTHETIC TEST DATA — NOT REAL" watermark so an
escaped file can never be mistaken for a real document.
"""
from __future__ import annotations

from pathlib import Path

from reportlab.lib.colors import HexColor, lightgrey
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

FIXTURES = Path(__file__).parent / "applications"


def _watermark(c: canvas.Canvas) -> None:
    c.saveState()
    c.setFont("Helvetica-Bold", 48)
    c.setFillColor(HexColor("#f0c0c0"))
    c.translate(LETTER[0] / 2, LETTER[1] / 2)
    c.rotate(35)
    c.drawCentredString(0, 0, "SYNTHETIC TEST DATA")
    c.drawCentredString(0, -60, "NOT REAL")
    c.restoreState()


def _make_pdf(out_path: Path, title: str, fields: list[tuple[str, str, str]]) -> None:
    """Build a one-page PDF with text labels and AcroForm fields.

    `fields` is a list of (field_id, display_label, value) tuples.
    field_id is what pypdf will report back as the AcroForm field name and
    MUST match the field id in the country YAML rule file.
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
            x=240, y=y - 4, width=260, height=18,
            borderWidth=0, fillColor=lightgrey,
            forceBorder=False,
            fontName="Helvetica", fontSize=11,
        )
        y -= 32

    c.showPage()
    c.save()


# shared synthetic documents for the US fixtures (under-30, savings profile)
_US_PASSPORT = ("passport.pdf", "Passport — bio page (synthetic)", [
    ("surname", "Surname", "Doe"),
    ("given_names", "Given names", "Jane Q"),
    ("date_of_birth", "Date of birth (YYYY-MM-DD)", "1999-04-12"),
    ("passport_number", "Passport number", "A12345678"),
    ("nationality", "Nationality", "USA"),
])
_US_VISA_FORM = ("national_visa_form.pdf", "National visa application (synthetic)", [
    ("surname", "Surname", "Doe"),
    ("given_names", "Given names", "Jane Q"),
    ("nationality", "Nationality", "USA"),
])
_US_TRANSCRIPT = ("transcript.pdf", "Academic transcript (synthetic)", [
    ("institution", "Issuing institution", "Example State University"),
    ("gpa", "GPA", "3.7"),
    ("graduation_date", "Graduation date", "2022-05-15"),
])
_US_GKV = ("public_gkv.pdf", "Public health insurance (synthetic)", [
    ("insurer_name", "Insurer", "Techniker Krankenkasse"),
])
_US_BLOCKED = ("blocked_account.pdf", "Blocked-account confirmation (synthetic)", [
    ("bank_name", "Issuing bank", "Example Bank GmbH"),
    ("amount_eur", "Amount (EUR)", "11904.00"),
])


def generate_us_complete() -> None:
    base = FIXTURES / "us_complete"
    for name, title, fields in (_US_PASSPORT, _US_VISA_FORM, _US_TRANSCRIPT, _US_GKV, _US_BLOCKED):
        _make_pdf(base / name, title, fields)


def generate_us_missing_passport() -> None:
    base = FIXTURES / "us_missing_passport"
    # everything except the passport
    for name, title, fields in (_US_VISA_FORM, _US_TRANSCRIPT, _US_GKV, _US_BLOCKED):
        _make_pdf(base / name, title, fields)


def generate_in_empty_fields() -> None:
    base = FIXTURES / "in_empty_fields"
    _make_pdf(
        base / "passport.pdf",
        "Passport — bio page (synthetic)",
        [
            ("surname", "Surname", "Patel"),
            ("given_names", "Given names", "Arjun"),
            ("date_of_birth", "Date of birth", ""),     # intentionally empty
            ("passport_number", "Passport number", "A1234567"),
        ],
    )
    _make_pdf(
        base / "transcript.pdf",
        "Bachelor's degree certificate (synthetic)",
        [
            ("institution", "Issuing university", "Example Indian University"),
            ("gpa", "Final percentage / CGPA", ""),     # intentionally empty
            ("graduation_date", "Graduation date", "2021-06-30"),
        ],
    )
    _make_pdf(
        base / "aps.pdf",
        "APS certificate (synthetic)",
        [
            ("aps_number", "APS certificate number", ""),  # intentionally empty
            ("issued_date", "Issue date", "2024-02-14"),
        ],
    )
    _make_pdf(
        base / "sponsor.pdf",
        "Sponsor declaration (synthetic)",
        [
            ("sponsor_name", "Sponsor full name", "Test Parent"),
            ("sponsor_relationship", "Relationship to applicant", "Parent"),
        ],
    )


def generate_all() -> None:
    generate_us_complete()
    generate_us_missing_passport()
    generate_in_empty_fields()


if __name__ == "__main__":
    generate_all()
    print(f"Wrote synthetic fixtures under {FIXTURES}")
