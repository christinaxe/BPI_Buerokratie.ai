"""Walk every path through every country's intake and check what comes out."""
import pytest

from buerokratie.config import RULES_DIR
from buerokratie.guidance import build_guidance
from buerokratie.rules import load_country_rules

COUNTRIES = sorted(p.stem.upper() for p in RULES_DIR.glob("*.yaml"))


def _answers(attr):
    if attr.type == "int":
        return [24, 35]
    if attr.type == "bool":
        return [True, False]
    return list(attr.values)


def _walk(rules, attrs, profile):
    """Yield every finished (profile, report), answering questions in the
    order the chat asks them."""
    report = build_guidance(rules, profile)
    if not report.unanswered_questions:
        yield profile, report
        return
    question = report.unanswered_questions[0]
    assert question not in profile
    for answer in _answers(attrs[question]):
        yield from _walk(rules, attrs, {**profile, question: answer})


@pytest.mark.parametrize("country", COUNTRIES)
def test_every_intake_path_ends_in_a_usable_checklist(country):
    rules = load_country_rules(country)
    attrs = {a.id: a for a in rules.profile_schema}
    asked = set()
    for profile, report in _walk(rules, attrs, {}):
        asked |= set(profile)
        slots = [r["requirement_id"] for r in report.requirements]
        options = [o["doc_id"] for r in report.requirements for o in r["fulfill_with"]]
        assert all(r["fulfill_with"] for r in report.requirements), profile
        assert len(slots) == len(set(slots)), profile
        assert len(options) == len(set(options)), profile  # one upload row each
    assert asked == set(attrs), "a declared attribute is never asked"
