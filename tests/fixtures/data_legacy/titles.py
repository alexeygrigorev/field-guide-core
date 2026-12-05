"""Auditable title policy for Data Engineer postings.

classify(title) -> (role_class, rule_id). role_class is one of
  core      - the role itself (data engineer and direct synonyms)
  adjacent  - closely related roles, kept but never mixed into core figures
  excluded  - search hit that is not a data engineering role
Rules are evaluated in order; the first match wins. Every record stores the
rule id so the decision can be re-run and audited.
"""
from __future__ import annotations
import re

# (rule_id, class, regex) -- matched against the lower-cased title.
RULES: list[tuple[str, str, str]] = [
    # explicit non-data-engineering titles that merely contain "data"
    ("X1-analyst-scientist", "excluded", r"\bdata (analyst|scientist|annotation|entry|labeler)\b"),
    ("C1-data-engineer", "core", r"\bdata\s+(?:\w+\s+)?engineer(s|ing)?\b(?!\s+(manager|director|lead|head))"),
    ("C2-engineer-data", "core", r"\bengineer\W+(?:\(\s*)?data\b(?!\s*(science|scientist|analy))"),
    ("C3-data-platform-infra-pipeline-eng", "core", r"\bdata\s+(platform|infrastructure|pipeline|reliability|integration|ops|warehouse)\s+(engineer|developer)"),
    ("C4-etl-bigdata", "core", r"\b(etl|elt|big data|dataops)\b.*\b(engineer|developer)\b|\b(engineer|developer)\b.*\b(etl|elt|big data|dataops)\b"),
    ("A0-stack-specific", "adjacent", r"\b(lakehouse|databricks|snowflake|spark|dbt|airflow|kafka)\b.*\b(engineer|developer)\b|\b(engineer|developer)\b.*\b(lakehouse|databricks|snowflake|spark|dbt|airflow|kafka)\b"),
    ("A1-data-eng-management", "adjacent", r"\b(manager|director|head|lead|vp)\b.*\bdata\s+(engineering|platform|infrastructure)\b|\bdata\s+(engineering|platform|infrastructure)\b.*\b(manager|director|head|lead)\b"),
    ("A2-analytics-bi-engineer", "adjacent", r"\b(analytics|bi|business intelligence)\s+(engineer|developer)\b"),
    ("A3-data-architect", "adjacent", r"\bdata\s+(architect|modeler|modeller)\b"),
    ("A4-database-engineer", "adjacent", r"\b(database|dba|data warehouse|data warehousing)\s+(engineer|developer|administrator|architect)\b"),
    ("A5-ml-data-platform", "adjacent", r"\b(ml|machine learning|ai)\s+(data|platform)\s+engineer\b|\bmlops\b"),
    ("A6-data-platform-role", "adjacent", r"\bdata\s+(platform|infrastructure|pipeline|governance|quality)s?\b"),
]
_COMPILED = [(r, c, re.compile(p)) for r, c, p in RULES]


def classify(title: str) -> tuple[str, str]:
    t = " ".join((title or "").lower().split())
    # Rule X1 first, then the rest in order.
    for rule, cls, rx in _COMPILED:
        if rx.search(t):
            return cls, rule
    return "excluded", "X0-no-data-engineering-term"


if __name__ == "__main__":
    import sys
    for line in sys.stdin:
        print(*classify(line.strip()), line.strip(), sep="\t")
