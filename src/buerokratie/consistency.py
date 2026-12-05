"""Cross-source consistency checks.

The same applicant attribute often appears in several documents (passport MRZ
*and* the visa form). They should agree — but only after normalizing format:
the MRZ uses 3-letter country codes (``USA``) while the form may use 2-letter
(``US``), and dates appear as ISO, ``DD.MM.YYYY``, etc.

This module normalizes, then compares. Identity fields (nationality, DOB) are
*high confidence* because they come from check-digit-protected MRZ data; names
are *advisory* because they ride on OCR (see :mod:`buerokratie.names`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, Mapping, Optional

from .names import compare_names

# minimal alpha-2 -> alpha-3 map for the countries this PoC sees; extend as
# needed (a full table would come from pycountry in production).
_A2_A3 = {
    "US": "USA", "DE": "DEU", "GB": "GBR", "IN": "IND", "FR": "FRA",
    "IT": "ITA", "ES": "ESP", "CA": "CAN", "CN": "CHN", "BR": "BRA",
    "MX": "MEX", "AT": "AUT", "CH": "CHE", "NL": "NLD", "PL": "POL",
    "TR": "TUR",
}

Confidence = Literal["high", "advisory"]
Verdict = Literal["match", "probable", "mismatch", "unknown"]


@dataclass(frozen=True)
class ConsistencyFinding:
    field: str
    left: Optional[str]
    right: Optional[str]
    verdict: Verdict
    confidence: Confidence


def normalize_country(code: Optional[str]) -> Optional[str]:
    """Canonicalize a country code to alpha-3 upper-case where possible."""
    if not code:
        return None
    c = code.strip().upper()
    if len(c) == 2:
        return _A2_A3.get(c, c)
    return c


def normalize_date(value: Optional[str]) -> Optional[str]:
    """Best-effort date -> ISO YYYY-MM-DD. Returns the input if unrecognized."""
    if not value:
        return None
    s = value.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s
    m = re.match(r"^(\d{2})[.\-/](\d{2})[.\-/](\d{4})$", s)  # DD.MM.YYYY / DD/MM/YYYY
    if m:
        dd, mm, yyyy = m.groups()
        return f"{yyyy}-{mm}-{dd}"
    return s


def _verdict(equal: bool) -> Verdict:
    return "match" if equal else "mismatch"


def check_consistency(
    left: Mapping[str, Optional[str]],
    right: Mapping[str, Optional[str]],
) -> list[ConsistencyFinding]:
    """Compare two extracted field dicts (e.g. passport vs visa form).

    Only fields present (non-empty) in *both* sources are compared; absent
    fields are skipped rather than reported as mismatches.
    """
    findings: list[ConsistencyFinding] = []

    def both(key):
        a, b = left.get(key), right.get(key)
        return (a, b) if (a and b) else (None, None)

    # high-confidence identity fields
    a, b = both("nationality")
    if a and b:
        na, nb = normalize_country(a), normalize_country(b)
        findings.append(ConsistencyFinding("nationality", na, nb, _verdict(na == nb), "high"))

    a, b = both("date_of_birth")
    if a and b:
        da, db = normalize_date(a), normalize_date(b)
        findings.append(ConsistencyFinding("date_of_birth", da, db, _verdict(da == db), "high"))

    # advisory name fields (OCR noise tolerated via fuzzy compare)
    for key in ("surname", "given_names"):
        a, b = both(key)
        if a and b:
            cmp = compare_names(a, b)
            findings.append(ConsistencyFinding(key, a, b, cmp.verdict, "advisory"))

    return findings


def conflicts(findings: list[ConsistencyFinding]) -> list[ConsistencyFinding]:
    """High-confidence mismatches — the ones that should block/flag review."""
    return [f for f in findings if f.confidence == "high" and f.verdict == "mismatch"]
