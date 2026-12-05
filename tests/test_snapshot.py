"""The shared snapshot collector must write exactly what Data's legacy collect.py wrote."""
import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest
import requests

from builtin_server import FIXTURES, card
from field_guide_core import snapshot

LEGACY = Path(__file__).parent / "fixtures" / "data_legacy"
sys.path.insert(0, str(LEGACY))
spec = importlib.util.spec_from_file_location("legacy_collect", LEGACY / "collect.py")
legacy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(legacy)
from titles import classify  # noqa: E402  (legacy title policy, same function the guide passes in)

CITIES = {"london": ("London, UK", "city=London&state=England&country=GBR")}
QUERIES = ("Data Engineer",)


class FakeResponse:
    def __init__(self, status, text=""):
        self.status_code, self.text = status, text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


def fake_site(refuse_listing_page=None):
    """Stands in for builtin.com: three listing pages, then empty; two detail pages."""

    def fake_get(self, url, headers=None, timeout=None):
        assert headers["User-Agent"].endswith("/1.0")
        if "/job/" in url:
            return FakeResponse(200, (FIXTURES / "jobs" / f"{url.rsplit('/', 1)[-1]}.html").read_text(encoding="utf-8"))
        page = int(url.split("page=")[1]) if "page=" in url else 1
        if page == refuse_listing_page:
            return FakeResponse(429)
        ids = {1: ["7208603", "7829276"], 2: ["7829276", "9999999"]}.get(page, [])
        cards = "".join(card("", i) if i != "9999999" else card("", "7208603").replace("7208603", "9999999").replace("AI Data Engineer", "Data Scientist") for i in ids)
        return FakeResponse(200, f"<html><body>{cards}</body></html>")

    return fake_get


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: None)


def config(root):
    return snapshot.SnapshotConfig(
        name="Test", root=root, user_agent="DataEngineeringFieldGuide/1.0", cities=CITIES,
        queries=QUERIES, default_cities=("london",), classify=classify,
    )


def run_legacy(root, argv, monkeypatch):
    monkeypatch.setattr(legacy, "ROOT", root)
    monkeypatch.setattr(legacy, "CITIES", CITIES)
    monkeypatch.setattr(sys, "argv", ["collect.py", *argv])
    ns = {"__name__": "__main__"}
    code = (LEGACY / "collect.py").read_text(encoding="utf-8")
    # re-run the legacy CLI block against the patched module globals
    exec(compile(code[code.index('if __name__'):], "legacy_cli", "exec"), {**vars(legacy), **ns})


def stage_files(root, date="2026-12-05"):
    d = root / "data" / date
    det = [{k: v for k, v in json.loads(line).items() if k != "fetched_at"} for line in (d / "detail.jsonl").read_text(encoding="utf-8").splitlines()]
    return (d / "listing_cards.jsonl").read_text(), (d / "coverage_listing.json").read_text(), det


def test_listing_and_detail_match_legacy_collector(tmp_path, monkeypatch):
    monkeypatch.setattr(requests.Session, "get", fake_site())
    old, new = tmp_path / "old", tmp_path / "new"
    for stage in ("listing", "detail"):
        run_legacy(old, [stage, "--date", "2026-12-05", "--cities", "london", "--queries", "Data Engineer"], monkeypatch)
        snapshot.main(config(new), [stage, "--date", "2026-12-05"])
    assert stage_files(new) == stage_files(old)
    cards, coverage, detail = stage_files(new)
    assert len(cards.splitlines()) == 3  # 7208603, 7829276, 9999999; the duplicate on page 2 is dropped
    assert json.loads(coverage)[0]["status"] == "complete" and json.loads(coverage)[0]["pages_fetched"] == 3
    assert [d["id"] for d in detail] == ["7208603", "7829276"]  # "Data Scientist" is excluded and never fetched


def test_detail_resumes_and_refusal_stops(tmp_path, monkeypatch):
    monkeypatch.setattr(requests.Session, "get", fake_site(refuse_listing_page=2))
    old, new = tmp_path / "old", tmp_path / "new"
    with pytest.raises(SystemExit) as legacy_stop:
        run_legacy(old, ["listing", "--date", "2026-12-05", "--queries", "Data Engineer"], monkeypatch)
    with pytest.raises(SystemExit) as new_stop:
        snapshot.main(config(new), ["listing", "--date", "2026-12-05"])
    assert str(new_stop.value) == str(legacy_stop.value)
    assert str(new_stop.value).startswith("STOP: HTTP 429")
    cov = json.loads((new / "data/2026-12-05/coverage_listing.json").read_text())
    assert cov[0]["status"] == "access-refused"
    assert (new / "data/2026-12-05/listing_cards.jsonl").read_text() == (old / "data/2026-12-05/listing_cards.jsonl").read_text()
