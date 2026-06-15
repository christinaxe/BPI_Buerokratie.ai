"""CLI entry point: python -m buerokratie <applicant_dir> [options]

If the folder has a manifest.json it is used as-is. Otherwise the manifest is
built from the folder under the convention "filename stem == doc_id" (e.g.
passport.pdf -> doc_id passport), and you supply the country/profile that a
filename can't carry via --country / --profile.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .llm.client import LMStudioConfigError
from .manifest import ManifestError
from .pipeline import run


def _coerce(value: str):
    """Coerce a profile value string to bool/int, else leave it a string —
    enough for the profile_schema types (int age, bool flags, enum strings)."""
    low = value.lower()
    if low in ("true", "false"):
        return low == "true"
    try:
        return int(value)
    except ValueError:
        return value


def _parse_profile(items: list[str]) -> dict:
    profile: dict = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"--profile expects KEY=VALUE, got {item!r}")
        key, value = item.split("=", 1)
        profile[key.strip()] = _coerce(value.strip())
    return profile


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="buerokratie")
    p.add_argument("applicant_dir", type=Path,
                   help="folder with the applicant's PDFs (and optionally manifest.json)")
    p.add_argument("--country",
                   help="applicant country code (e.g. US); required when there is no manifest.json")
    p.add_argument("--profile", action="append", default=[], metavar="KEY=VALUE",
                   help="profile answer, repeatable (e.g. --profile funding_source=savings)")
    p.add_argument("--skip-llm", action="store_true",
                   help="run only the deterministic layer; do not call LM Studio")
    args = p.parse_args(argv)

    try:
        profile = _parse_profile(args.profile)
        report = run(args.applicant_dir, country=args.country,
                     profile=profile, skip_llm=args.skip_llm)
    except (ManifestError, ValueError) as e:
        print(f"input error: {e}", file=sys.stderr)
        return 1
    except LMStudioConfigError as e:
        print(f"LM Studio error: {e}", file=sys.stderr)
        return 2
    except FileNotFoundError as e:
        print(f"missing file: {e}", file=sys.stderr)
        return 1

    print(report.to_json())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
