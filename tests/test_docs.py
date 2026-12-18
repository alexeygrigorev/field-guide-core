"""The instruction docs never ask for a robots.txt or Terms of Use check.

A README sentence about Built In's robots.txt and an AGENTS.md line about robots/ToS
circumvention were read by later sessions as a preflight that stops the collection.
Alexey (2026-12-17): «we don't check robots». This test refuses that wording for good.

Built In is the only collection source. The Greenhouse module, documented as a second source,
replaced the Built In collection in a guide. Alexey (2026-12-17): «greenchouse remove».
This test refuses a second-source module and wording for good.
"""
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCS = ("AGENTS.md", "README.md")
RULE = "we don't check robots"
SOURCE_RULE = "only collection source"
SECOND_SOURCE = re.compile(r"greenhouse", re.I)

# A line that brings up a source's robots.txt, robots in the crawl sense, ToS or Terms of Use.
# A neutral sentence about them was read as a preflight that stops the collection, so any mention counts.
# The line carrying RULE is the rule itself and is skipped.
STOP_WORDING = (
    r"robots?\.txt",
    r"\brobots?\b.{0,80}(scrap|crawl|fetch|collect|access|spider|http)",
    r"(scrap|crawl|fetch|collect|access|spider|http).{0,80}\brobots?\b",
    r"\btos\b",
    r"terms? of (use|service)",
    r"robots?\W{0,12}(and|or|/)\W{0,6}(tos|terms)",
    r"robots.{0,60}(disallow|refus|prohibit|forbid|restrict|not permitted|suspend|circumvent)",
    r"(disallow|refus|prohibit|forbid|restrict|circumvent).{0,60}robots",
    r"permitted fetch",
    r"refuses collection",
)

# Sentences that stopped or could stop the Built In collection before this rule.
REMOVED = (
    "Built In's robots.txt disallows `/jobs*?search=` and its Community Terms of Use restrict "
    "automated access. Each guide decides whether to run the Built In source.",
    "Never add proxy routing, credential handling or robots/ToS circumvention.",
    "Verify actual collection started with a run/pane receipt and first successful permitted fetch "
    "or partial output; if the documented source refuses collection, stop and provide the exact evidence.",
    "Check `robots.txt` before scraping.",
    "Confirm the site's Terms of Service allow automated collection.",
)


def stop_lines(text: str) -> list[str]:
    kept = (line for line in text.splitlines() if RULE not in line)
    return [line for line in kept if any(re.search(p, line, re.I) for p in STOP_WORDING)]


@pytest.mark.parametrize("name", DOCS)
def test_doc_keeps_the_rule_and_no_stop_wording(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert RULE in text, f"{name} lost the rule"
    assert stop_lines(text) == [], f"{name} brings up a robots.txt or Terms of Use check"


@pytest.mark.parametrize("sentence", REMOVED)
def test_removed_sentences_are_recognized(sentence):
    assert stop_lines(sentence) == [sentence]


def test_the_rule_line_itself_passes():
    rule = "No `robots.txt` or Terms of Use check comes before a collection or stops it (Alexey, 2026-12-17: «we don't check robots»)."
    assert stop_lines(rule) == []


def test_core_ships_no_second_source():
    import field_guide_core

    assert not hasattr(field_guide_core, "greenhouse")
    src = ROOT / "src" / "field_guide_core"
    assert [p.name for p in src.glob("*greenhouse*")] == []
    for path in [*src.glob("*.py"), ROOT / "pyproject.toml"]:
        assert not SECOND_SOURCE.search(path.read_text(encoding="utf-8")), f"{path.name} names a second source"


@pytest.mark.parametrize("name", DOCS)
def test_doc_keeps_the_source_rule_and_presents_no_second_source(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert SOURCE_RULE in text, f"{name} lost the source rule"
    other = [line for line in text.splitlines() if SOURCE_RULE not in line and SECOND_SOURCE.search(line)]
    assert other == [], f"{name} presents a second collection source"
