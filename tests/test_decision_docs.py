"""docs/decision-logic.md is generated from rules/ and must stay in step."""
import importlib.util

from buerokratie.config import PROJECT_ROOT

_SCRIPT = PROJECT_ROOT / "scripts" / "generate_decision_diagrams.py"
_spec = importlib.util.spec_from_file_location("generate_decision_diagrams", _SCRIPT)
generator = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(generator)


def test_decision_diagrams_are_up_to_date():
    assert generator.OUTPUT.read_text(encoding="utf-8") == generator.render(), (
        "run: python scripts/generate_decision_diagrams.py"
    )


def test_conditions_read_as_plain_words():
    assert generator.describe("age_at_enrollment >= 30") == "age at enrollment 30 or older"
    assert generator.describe("aps_exempt == false") == "not APS exempt"
    assert generator.describe("funding_source in [savings, parental]") == (
        "funding source: savings / parental"
    )

    assert generator.describe(
        "program_language == german and has_dsd_ii",
        implied="program_language == german",
        attributes={"program_language", "has_dsd_ii"},
    ) == "has DSD II"
