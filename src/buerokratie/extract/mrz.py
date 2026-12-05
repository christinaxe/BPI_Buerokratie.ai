"""TD3 passport Machine-Readable-Zone (MRZ) parser — ICAO Doc 9303.

A passport bio page is almost always a scan, so reading the printed labels
with OCR is noisy. The MRZ — the two 44-character lines at the bottom in the
OCR-B font — is a fixed-format, check-digit-protected encoding of the same
data. Parsing it is far more reliable than OCR'ing the visual zone, and it
directly yields the two attributes the decision engine needs:
``nationality`` and ``date_of_birth`` (-> age).

This module is pure Python (no deps) so it is unit-testable without any PDF or
OCR machinery. ``ocr.py`` is responsible for turning a scanned page into the
raw text we hand to :func:`parse_mrz`.

Reference specimen (ICAO 9303):
    P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<
    L898902C36UTO7408122F1204159ZE184226B<<<<<10
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from typing import Optional

TD3_LINE_LEN = 44

# value of each MRZ character for the check-digit algorithm
_CHAR_VALUE = {**{str(d): d for d in range(10)},
               **{chr(ord("A") + i): 10 + i for i in range(26)},
               "<": 0}
_WEIGHTS = (7, 3, 1)


class MRZError(ValueError):
    """Raised when the input cannot be interpreted as a TD3 MRZ at all."""


@dataclass(frozen=True)
class MRZResult:
    document_type: str
    issuing_country: str
    surname: str
    given_names: str
    document_number: str
    nationality: str
    date_of_birth: Optional[str]          # ISO YYYY-MM-DD, or None if unparseable
    sex: str
    expiry_date: Optional[str]            # ISO YYYY-MM-DD, or None
    # per-field check-digit outcomes; all True == high confidence read
    checks: dict = field(default_factory=dict)

    @property
    def all_checks_pass(self) -> bool:
        return bool(self.checks) and all(self.checks.values())

    def age_on(self, reference: _dt.date) -> Optional[int]:
        """Age in whole years on ``reference`` (e.g. the enrollment date)."""
        if not self.date_of_birth:
            return None
        dob = _dt.date.fromisoformat(self.date_of_birth)
        years = reference.year - dob.year
        if (reference.month, reference.day) < (dob.month, dob.day):
            years -= 1
        return years


def check_digit(data: str) -> int:
    """ICAO 9303 check digit for an MRZ field."""
    total = 0
    for i, ch in enumerate(data):
        if ch not in _CHAR_VALUE:
            # unreadable char -> contributes 0, will likely fail the check
            val = 0
        else:
            val = _CHAR_VALUE[ch]
        total += val * _WEIGHTS[i % 3]
    return total % 10


def _parse_date(
    yymmdd: str, *, is_expiry: bool = False, today: Optional[_dt.date] = None
) -> Optional[str]:
    if len(yymmdd) != 6 or not yymmdd.isdigit():
        return None
    yy, mm, dd = int(yymmdd[0:2]), int(yymmdd[2:4]), int(yymmdd[4:6])
    today = today or _dt.date.today()
    year = 2000 + yy
    if is_expiry:
        # expiry dates are normally in the future; passports run ~10 years, so
        # only a date more than 20 years ahead belongs to the 1900s
        if year > today.year + 20:
            year -= 100
    elif (year, mm, dd) > (today.year, today.month, today.day):
        year -= 100  # nobody is born in the future
    try:
        return _dt.date(year, mm, dd).isoformat()
    except ValueError:
        return None


def _clean_line(line: str) -> str:
    return line.strip().upper().replace(" ", "")


def _clean_name(part: str) -> str:
    """Recover a name from an MRZ name segment, dropping OCR'd filler noise.

    The MRZ pads names with '<'. OCR often misreads the trailing filler as
    junk like 'S 66S86666666'. We split on '<', and keep leading alphabetic
    tokens only, stopping at the first token containing a digit (filler noise).
    """
    tokens = [t for t in part.replace("<", " ").split() if t]
    kept: list[str] = []
    for tok in tokens:
        if any(ch.isdigit() for ch in tok):
            break
        kept.append(tok)
    return " ".join(kept).strip()


def find_td3_lines(text: str) -> Optional[tuple[str, str]]:
    """Locate the two TD3 MRZ lines in arbitrary OCR text, if present."""
    candidates = [
        _clean_line(ln) for ln in text.splitlines()
        if len(_clean_line(ln)) >= 30 and "<" in _clean_line(ln)
    ]
    # MRZ lines are ~44 chars and contain '<'; take the last adjacent pair
    for i in range(len(candidates) - 1):
        a, b = candidates[i], candidates[i + 1]
        if 40 <= len(a) <= 48 and 40 <= len(b) <= 48:
            return a[:TD3_LINE_LEN].ljust(TD3_LINE_LEN, "<"), b[:TD3_LINE_LEN].ljust(TD3_LINE_LEN, "<")
    return None


def parse_mrz(text: str, *, today: Optional[_dt.date] = None) -> MRZResult:
    """Parse raw OCR text (or two clean lines) into an :class:`MRZResult`."""
    lines = find_td3_lines(text)
    if lines is None:
        raise MRZError("no TD3 MRZ line pair found in input")
    return parse_td3(*lines, today=today)


def parse_td3(line1: str, line2: str, *, today: Optional[_dt.date] = None) -> MRZResult:
    line1 = _clean_line(line1).ljust(TD3_LINE_LEN, "<")[:TD3_LINE_LEN]
    line2 = _clean_line(line2).ljust(TD3_LINE_LEN, "<")[:TD3_LINE_LEN]

    document_type = line1[0:2].replace("<", "")
    issuing_country = line1[2:5].replace("<", "")
    name_field = line1[5:44]
    surname_raw, _, given_raw = name_field.partition("<<")
    surname = _clean_name(surname_raw)
    given_names = _clean_name(given_raw)

    doc_number = line2[0:9].replace("<", "")
    doc_number_cd = line2[9]
    nationality = line2[10:13].replace("<", "")
    dob_raw = line2[13:19]
    dob_cd = line2[19]
    sex = line2[20].replace("<", "")
    expiry_raw = line2[21:27]
    expiry_cd = line2[27]
    personal = line2[28:42]
    personal_cd = line2[42]
    composite_cd = line2[43]

    checks = {
        "document_number": _cd_ok(line2[0:9], doc_number_cd),
        "date_of_birth": _cd_ok(dob_raw, dob_cd),
        "expiry_date": _cd_ok(expiry_raw, expiry_cd),
    }
    if personal.replace("<", ""):
        checks["personal_number"] = _cd_ok(personal, personal_cd)
    composite_data = line2[0:10] + line2[13:20] + line2[21:28] + line2[28:43]
    checks["composite"] = _cd_ok(composite_data, composite_cd)

    return MRZResult(
        document_type=document_type,
        issuing_country=issuing_country,
        surname=surname,
        given_names=given_names,
        document_number=doc_number,
        nationality=nationality,
        date_of_birth=_parse_date(dob_raw, today=today),
        sex=sex,
        expiry_date=_parse_date(expiry_raw, is_expiry=True, today=today),
        checks=checks,
    )


def _cd_ok(data: str, expected: str) -> bool:
    if expected in ("<", "") or not expected.isdigit():
        return False
    return check_digit(data) == int(expected)
