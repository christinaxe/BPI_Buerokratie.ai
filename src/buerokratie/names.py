"""Name normalization and fuzzy comparison.

Passport MRZ names are A-Z only and OCR-noisy, while the application form holds
the real (digital, accented) name. Comparing them with ``==`` is wrong on two
counts: the MRZ has been transliterated by ICAO rules (``Müller`` -> ``MUELLER``,
``O'Brien`` -> ``OBRIEN``), and OCR introduces small errors. This module:

* applies the same ICAO transliteration to the form name before comparing,
* compares with a fuzzy similarity score (Jaro-Winkler) rather than equality,
* returns a confidence verdict so the caller can flag — never hard-fail — on a
  name, since names are advisory (decisions ride on the check-digit-protected
  ``nationality`` and ``date_of_birth``).

Pure standard library; no third-party dependency.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Literal

# multi-character ICAO transliterations (applied before generic accent folding)
_ICAO_SPECIAL = {
    "ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss",
    "æ": "ae", "ø": "oe", "å": "aa", "œ": "oe",
    "ñ": "n", "ç": "c", "ð": "d", "þ": "th",
}

# similarity thresholds for the confidence verdict
_MATCH = 0.92
_PROBABLE = 0.80

Verdict = Literal["match", "probable", "mismatch", "unknown"]


@dataclass(frozen=True)
class NameComparison:
    verdict: Verdict
    score: float
    left_norm: str
    right_norm: str


def transliterate_icao(name: str) -> str:
    """Fold a name to the A-Z form the MRZ would use (uppercased)."""
    s = (name or "").lower()
    for k, v in _ICAO_SPECIAL.items():
        s = s.replace(k, v)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.upper()


def normalize_for_compare(name: str) -> str:
    """Canonical compare key: ICAO-folded, letters only, no spaces/punctuation."""
    return "".join(c for c in transliterate_icao(name) if c.isalpha())


def normalized_tokens(name: str) -> list[str]:
    """ICAO-folded name split into alphabetic tokens (order-independent compare)."""
    folded = transliterate_icao(name)
    return ["".join(c for c in tok if c.isalpha()) for tok in folded.split() if tok.strip()]


def jaro_winkler(a: str, b: str, *, prefix_weight: float = 0.1) -> float:
    """Jaro-Winkler similarity in [0, 1]. Standard algorithm, no deps."""
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    match_dist = max(len(a), len(b)) // 2 - 1
    a_matches = [False] * len(a)
    b_matches = [False] * len(b)
    matches = 0
    for i, ca in enumerate(a):
        lo = max(0, i - match_dist)
        hi = min(i + match_dist + 1, len(b))
        for j in range(lo, hi):
            if not b_matches[j] and b[j] == ca:
                a_matches[i] = b_matches[j] = True
                matches += 1
                break
    if matches == 0:
        return 0.0
    # transpositions
    t = 0
    k = 0
    for i, ca in enumerate(a):
        if a_matches[i]:
            while not b_matches[k]:
                k += 1
            if ca != b[k]:
                t += 1
            k += 1
    t /= 2
    jaro = (matches / len(a) + matches / len(b) + (matches - t) / matches) / 3
    # common prefix up to 4 chars
    prefix = 0
    for ca, cb in zip(a, b):
        if ca == cb and prefix < 4:
            prefix += 1
        else:
            break
    return jaro + prefix * prefix_weight * (1 - jaro)


def compare_names(left: str, right: str) -> NameComparison:
    """Compare two names (e.g. passport MRZ vs application form).

    Uses the max of a whole-string and a token-sorted comparison so word order
    and extra middle tokens don't penalise an otherwise-good match.
    """
    ln = normalize_for_compare(left)
    rn = normalize_for_compare(right)
    if not ln or not rn:
        return NameComparison("unknown", 0.0, ln, rn)

    whole = jaro_winkler(ln, rn)
    lt = "".join(sorted(normalized_tokens(left)))
    rt = "".join(sorted(normalized_tokens(right)))
    token = jaro_winkler(lt, rt) if lt and rt else 0.0
    score = max(whole, token)

    if score >= _MATCH:
        verdict: Verdict = "match"
    elif score >= _PROBABLE:
        verdict = "probable"
    else:
        verdict = "mismatch"
    return NameComparison(verdict, round(score, 4), ln, rn)
