"""Guards for behaviour that lives in web/index.html."""
import re

from buerokratie.config import PROJECT_ROOT
from buerokratie.rules import load_country_rules

PAGE = (PROJECT_ROOT / "web" / "index.html").read_text(encoding="utf-8")
COUNTRIES = ("fr", "in", "tr", "us")


def test_every_profile_attribute_has_a_chat_question():
    bank = re.search(r"const QUESTION_BANK = \{(.*?)\n\};", PAGE, re.S).group(1)
    questions = set(re.findall(r"^  (\w+): \{", bank, re.M))
    attributes = {a.id for c in COUNTRIES for a in load_country_rules(c).profile_schema}
    assert questions == attributes


def test_typed_text_is_never_inserted_as_html():
    assert "if (who === 'user') bub.textContent = html;" in PAGE
    assert "${escapeHtml(val)}" in PAGE
    assert "${escapeHtml(loggedInUser.email)}" in PAGE


def test_ai_badge_is_not_put_on_rule_based_text():
    assert 'class="src-icon">AI<' not in PAGE
