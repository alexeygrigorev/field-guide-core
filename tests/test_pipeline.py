import csv
from pathlib import Path

import pytest
import requests

from builtin_server import FIXTURES, BuiltInStub
from field_guide_core import GuideConfig, cli, configure, extract_html, paths

CSV_FIELDS = [
    "title", "company", "location", "work_type", "level", "compensation",
    "link", "id", "city", "search_role", "scraped_date",
]


def make_config(root: Path, base: str) -> GuideConfig:
    return GuideConfig.with_standard_layout(
        "test", root, user_agent="CoreTest/1.0", request_pause=0,
        cities={"london": {"name": "London, UK", "base_url": f"{base}/jobs?city=London"}},
        roles=("Data Engineer",),
    )


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_monthly_end_to_end_matches_legacy_schema_and_extraction(tmp_path):
    with BuiltInStub() as stub:
        config = make_config(tmp_path, stub.base)
        cli.run(config, "monthly", ["--date", "2026-12-05"])

    # storage conventions: scrapes/<date>/all_jobs.csv + dedup, builtin/<city>_<stamp>.json + stats, data_raw/<date>/
    rows = read(tmp_path / "data/scrapes/2026-12-05/all_jobs.csv")
    assert list(rows[0]) == CSV_FIELDS
    assert sorted(r["id"] for r in rows) == ["7208603", "7829276"]
    assert {r["city"] for r in rows} == {"london"} and rows[0]["search_role"] == "Data Engineer"
    assert read(tmp_path / "data/scrapes/2026-12-05/all_jobs_dedup.csv")
    assert (tmp_path / "data/all_jobs_dedup.csv").exists()
    assert (tmp_path / "data/builtin/london_20261205.json").exists()
    assert (tmp_path / "data/builtin/stats_london_20261205.json").exists()
    assert len(list((tmp_path / "jobs/raw/2026-12-05").glob("*.html"))) == 2

    # extraction output is byte-identical to what the legacy agentic extractor produced from the same HTML
    produced = {p.name.split("_", 1)[0]: p for p in (tmp_path / "data_raw/2026-12-05").glob("*.yaml")}
    assert sorted(produced) == ["7208603", "7829276"]
    for job_id, path in produced.items():
        assert path.read_text(encoding="utf-8") == (FIXTURES / "expected" / f"{job_id}.yaml").read_text(encoding="utf-8")


def test_access_refusal_stops_the_run_without_publishing(tmp_path):
    with BuiltInStub(refuse_after=1) as stub:
        config = make_config(tmp_path, stub.base)
        with pytest.raises(requests.HTTPError):
            cli.run(config, "monthly", ["--date", "2026-12-05"])
        assert len(stub.state["requests"]) == 2  # no retry after the 429
    assert not (tmp_path / "data/scrapes/2026-12-05/all_jobs.csv").exists()


def test_bounded_run_restricts_cities_roles_and_pages(tmp_path):
    with BuiltInStub() as stub:
        config = make_config(tmp_path, stub.base)
        cli.run(config, "monthly", ["--date", "2026-12-05", "--cities", "london", "--roles", "Data Engineer", "--pages-per-role", "1"])
    assert [r["id"] for r in read(tmp_path / "data/scrapes/2026-12-05/all_jobs.csv")] == ["7208603"]


def test_extraction_helper_matches_legacy_single_file(tmp_path):
    configure(make_config(tmp_path, "http://unused"))
    job = extract_html.extract_job_data(FIXTURES / "jobs" / "7829276.html")
    assert (job["title"], job["company"], job["location"]) == ("AI Data Engineer", "Convatec", "London, GBR")
    assert paths.RAW_YAML_DIR == tmp_path / "data_raw"
