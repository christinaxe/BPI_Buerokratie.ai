"""buerokratie.ai PoC — local visa-document verification and guidance.

Two modes:
  run_guidance(country, profile)     — Guidance mode: return required documents
                                       + timeline before any files are uploaded.
  run_check(country, profile, files) — Check mode: validate uploaded documents
                                       against the profile's requirements.
"""

from .pipeline import run, run_check, run_guidance, run_manifest

__version__ = "0.1.0"

__all__ = ["run", "run_check", "run_guidance", "run_manifest", "__version__"]
