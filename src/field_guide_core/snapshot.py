"""Staged snapshot collector: resumable listing walk, then resumable detail fetch.

Used by guides that crawl Built In per (city, query) and keep raw stage files under
`<root>/data/<date>/`:

  listing_cards.jsonl     one card per (city, query, id) as first seen
  coverage_listing.json   per (city, query): pages, cards, unique ids, status, error
  detail.jsonl            JSON-LD extract per fetched posting (appended; reruns resume)

The guide supplies cities, queries, the user agent and a title classifier whose
"excluded" class is never fetched. Direct requests only; HTTP 401/403/429 stops the run.
"""
from __future__ import annotations

import argparse
import html
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup


class AccessRefused(RuntimeError):
    pass


@dataclass(frozen=True)
class SnapshotConfig:
    name: str
    root: Path  # snapshots live under <root>/data/<date>
    user_agent: str
    cities: dict[str, tuple[str, str]]  # id -> (display name, Built In location query string)
    queries: tuple[str, ...]
    default_cities: tuple[str, ...]
    classify: Callable[[str], tuple[str, str]]  # title -> (role_class, rule_id)
    delay: float = 3.0
    retry_backoff: float = 3.0
    site: str = "https://builtin.com"
    default_max_pages: int = 200
    extra: dict = field(default_factory=dict)


def get(cfg: SnapshotConfig, url: str, retries: int = 3) -> str:
    last = None
    for attempt in range(retries):
        time.sleep(cfg.delay)
        try:
            with requests.Session() as s:
                s.trust_env = False
                r = s.get(url, headers={"User-Agent": cfg.user_agent}, timeout=60)
            if r.status_code in (401, 403, 429):
                raise AccessRefused(f"HTTP {r.status_code} for {url}")
            r.raise_for_status()
            return r.text
        except AccessRefused:
            raise
        except requests.RequestException as e:
            last = e
            time.sleep(cfg.retry_backoff * (attempt + 1))
    raise RuntimeError(f"failed after {retries} attempts: {url}: {last}")


def search_url(cfg: SnapshotConfig, city: str, query: str, page: int) -> str:
    u = f"{cfg.site}/jobs?{cfg.cities[city][1]}&allLocations=true&search={quote(query)}"
    return u + (f"&page={page}" if page > 1 else "")


def parse_cards(cfg: SnapshotConfig, htm: str) -> list[dict]:
    soup = BeautifulSoup(htm, "html.parser")
    out = []
    for a in soup.select('h2 a[href*="/job/"]'):
        href = a.get("href", "")
        card = a.find_parent("div", id=lambda x: x and x.startswith("job-card-"))
        c = {"id": href.rstrip("/").rsplit("/", 1)[-1], "title": a.get_text(strip=True),
             "link": cfg.site + href if href.startswith("/") else href,
             "company": "", "card_location": "", "card_work_type": ""}
        if card:
            cl = card.find("a", href=lambda x: x and "/company/" in x)
            if cl:
                img = cl.find("img")
                c["company"] = (img["alt"].replace(" Logo", "").replace(" logo", "").strip()
                                if img and img.get("alt") else cl.get_text(strip=True))
            for key, icon in (("card_location", "fa-location-dot"), ("card_work_type", "fa-house-building")):
                i = card.find("i", class_=lambda c: c and icon in c)
                if i and i.parent:
                    c[key] = i.parent.get_text(strip=True)
        out.append(c)
    return out


def listing(cfg: SnapshotConfig, date: str, cities: list[str], queries: list[str], max_pages: int):
    d = cfg.root / "data" / date
    d.mkdir(parents=True, exist_ok=True)
    cards_f, cov_f = d / "listing_cards.jsonl", d / "coverage_listing.json"
    cov = json.loads(cov_f.read_text(encoding="utf-8")) if cov_f.exists() else []
    done = {(c["city"], c["query"]) for c in cov}
    for city in cities:
        for q in queries:
            if (city, q) in done:
                continue
            seen, pages, status, err = set(), 0, "complete", None
            total_cards = 0
            try:
                for p in range(1, max_pages + 1):
                    cards = parse_cards(cfg, get(cfg, search_url(cfg, city, q, p)))
                    new = [c for c in cards if c["id"] not in seen]
                    pages += 1
                    total_cards += len(cards)
                    if not new:
                        break
                    with cards_f.open("a", encoding="utf-8") as f:
                        for c in new:
                            seen.add(c["id"])
                            f.write(json.dumps({**c, "search_city": city, "search_query": q,
                                                "page": p, "scraped_date": date}) + "\n")
                else:
                    status = "page-cap-hit"
            except AccessRefused as e:
                status, err = "access-refused", str(e)
            except Exception as e:  # recorded, not hidden
                status, err = "failed", str(e)
            cov.append({"city": city, "query": q, "pages_fetched": pages, "cards": total_cards,
                        "unique_ids": len(seen), "status": status, "error": err})
            cov_f.write_text(json.dumps(cov, indent=1), encoding="utf-8")
            print(city, q, pages, len(seen), status, err or "", flush=True)
            if status == "access-refused":
                sys.exit(f"STOP: {err}")


def jsonld(htm: str) -> dict | None:
    soup = BeautifulSoup(htm, "html.parser")
    for t in soup.find_all("script", type=lambda x: x and "ld" in x and "json" in x):
        if not t.string:
            continue
        try:
            d = json.loads(html.unescape(t.string.strip()))
        except ValueError:
            continue
        for i in (d["@graph"] if isinstance(d, dict) and "@graph" in d else [d] if isinstance(d, dict) else d):
            if isinstance(i, dict) and i.get("@type") == "JobPosting":
                return i
    return None


def places(jl: dict) -> list[str]:
    jlc = jl.get("jobLocation")
    out = []
    for p in (jlc if isinstance(jlc, list) else [jlc]):
        a = (p or {}).get("address") or {}
        s = ", ".join(x for x in (a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry")) if x)
        if s and s not in out:
            out.append(s)
    return out


def detail(cfg: SnapshotConfig, date: str, limit: int | None):
    d = cfg.root / "data" / date
    det_f = d / "detail.jsonl"
    done = set()
    if det_f.exists():
        done = {json.loads(l)["id"] for l in det_f.open(encoding="utf-8")}
    cards = {}
    for l in (d / "listing_cards.jsonl").open(encoding="utf-8"):
        c = json.loads(l)
        cards.setdefault(c["id"], c)
    todo = [c for c in cards.values() if cfg.classify(c["title"])[0] != "excluded" and c["id"] not in done]
    print(f"{len(cards)} unique cards, {len(todo)} to fetch, {len(done)} done", flush=True)
    for n, c in enumerate(todo[:limit], 1):
        rec = {"id": c["id"], "link": c["link"], "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        try:
            jl = jsonld(get(cfg, c["link"]))
            if jl is None:
                rec["error"] = "no JobPosting JSON-LD"
            else:
                org = jl.get("hiringOrganization") or {}
                sal = (jl.get("baseSalary") or {})
                v = sal.get("value") if isinstance(sal, dict) else None
                rec.update({
                    "title": jl.get("title", ""), "company": org.get("name", ""),
                    "date_posted_raw": jl.get("datePosted", ""), "valid_through_raw": jl.get("validThrough", ""),
                    "locations": places(jl), "remote": jl.get("jobLocationType") == "TELECOMMUTE",
                    "applicant_countries": [x.get("name") for x in (jl.get("applicantLocationRequirements") if isinstance(jl.get("applicantLocationRequirements"), list) else [jl.get("applicantLocationRequirements") or {}])],
                    "employment_type": jl.get("employmentType", ""), "industry": jl.get("industry", ""),
                    "salary": v if v is not None else sal if sal else None,
                    "description_html": jl.get("description", ""),
                })
        except AccessRefused as e:
            sys.exit(f"STOP: {e}")
        except Exception as e:
            rec["error"] = str(e)
        with det_f.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if n % 25 == 0:
            print(f"  {n}/{len(todo)}", flush=True)


def main(cfg: SnapshotConfig, argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=f"Collect {cfg.name} postings from Built In")
    ap.add_argument("stage", choices=["listing", "detail"])
    ap.add_argument("--date", required=True)
    ap.add_argument("--cities", nargs="*", default=list(cfg.default_cities))
    ap.add_argument("--queries", nargs="*", default=list(cfg.queries))
    ap.add_argument("--max-pages", type=int, default=cfg.default_max_pages)
    ap.add_argument("--limit", type=int)
    a = ap.parse_args(argv)
    if a.stage == "listing":
        listing(cfg, a.date, a.cities, a.queries, a.max_pages)
    else:
        detail(cfg, a.date, a.limit)
