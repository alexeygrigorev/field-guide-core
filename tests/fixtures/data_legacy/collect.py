#!/usr/bin/env python3
"""Collect Data Engineer postings from Built In (same access path as the
agentic/AI field-guide scrapers: direct HTTPS requests, 3 s delay between
requests, no proxy, stop on 401/403/429).

Stage 1  listing: walk every reachable listing page per (city, query) until a
         page yields no new cards. Cards go to data/<date>/listing_cards.jsonl,
         per-(city, query) coverage to data/<date>/coverage_listing.json.
Stage 2  detail: fetch the posting page of every card whose title is
         core/adjacent under titles.py (excluded hits are never fetched) and
         read its JSON-LD. Results are appended to data/<date>/detail.jsonl so
         the run is resumable.
Stage 3  build: scripts/build.py merges everything into the published tables.

Usage: collect.py listing|detail --date YYYY-MM-DD [--cities london berlin ...]
"""
from __future__ import annotations
import argparse, html, json, sys, time
from pathlib import Path
from urllib.parse import quote
import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from titles import classify

ROOT = Path(__file__).resolve().parent.parent
UA = "DataEngineeringFieldGuide/1.0"
DELAY = 3.0
CITIES = {
    "london": ("London, UK", "city=London&state=England&country=GBR"),
    "berlin": ("Berlin, Germany", "city=Berlin&state=Berlin&country=DEU"),
    "newyork": ("New York, USA", "city=New+York&state=New+York&country=USA"),
    "amsterdam": ("Amsterdam, Netherlands", "city=Amsterdam&state=North+Holland&country=NLD"),
    "paris": ("Paris, France", "city=Paris&state=Ile-de-France&country=FRA"),
    "dublin": ("Dublin, Ireland", "city=Dublin&state=Dublin&country=IRL"),
    "toronto": ("Toronto, Canada", "city=Toronto&state=Ontario&country=CAN"),
    "munich": ("Munich, Germany", "city=Munich&state=Bavaria&country=DEU"),
    "chicago": ("Chicago, USA", "city=Chicago&state=Illinois&country=USA"),
    "sf_bay_area": ("San Francisco Bay Area, USA", "city=San+Francisco&state=California&country=USA"),
}
QUERIES = ["Data Engineer", "Data Engineering", "ETL", "Analytics Engineer", "Data Platform"]


class AccessRefused(RuntimeError):
    pass


def get(url: str, retries: int = 3) -> str:
    last = None
    for attempt in range(retries):
        time.sleep(DELAY)
        try:
            with requests.Session() as s:
                s.trust_env = False
                r = s.get(url, headers={"User-Agent": UA}, timeout=60)
            if r.status_code in (401, 403, 429):
                raise AccessRefused(f"HTTP {r.status_code} for {url}")
            r.raise_for_status()
            return r.text
        except AccessRefused:
            raise
        except requests.RequestException as e:
            last = e
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"failed after {retries} attempts: {url}: {last}")


def search_url(city: str, query: str, page: int) -> str:
    u = f"https://builtin.com/jobs?{CITIES[city][1]}&allLocations=true&search={quote(query)}"
    return u + (f"&page={page}" if page > 1 else "")


def parse_cards(htm: str) -> list[dict]:
    soup = BeautifulSoup(htm, "html.parser")
    out = []
    for a in soup.select('h2 a[href*="/job/"]'):
        href = a.get("href", "")
        card = a.find_parent("div", id=lambda x: x and x.startswith("job-card-"))
        c = {"id": href.rstrip("/").rsplit("/", 1)[-1], "title": a.get_text(strip=True),
             "link": "https://builtin.com" + href if href.startswith("/") else href,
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


def listing(date: str, cities: list[str], queries: list[str], max_pages: int):
    d = ROOT / "data" / date
    d.mkdir(parents=True, exist_ok=True)
    cards_f, cov_f = d / "listing_cards.jsonl", d / "coverage_listing.json"
    cov = json.loads(cov_f.read_text()) if cov_f.exists() else []
    done = {(c["city"], c["query"]) for c in cov}
    for city in cities:
        for q in queries:
            if (city, q) in done:
                continue
            seen, pages, status, err = set(), 0, "complete", None
            total_cards = 0
            try:
                for p in range(1, max_pages + 1):
                    cards = parse_cards(get(search_url(city, q, p)))
                    new = [c for c in cards if c["id"] not in seen]
                    pages += 1
                    total_cards += len(cards)
                    if not new:
                        break
                    with cards_f.open("a") as f:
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
            cov_f.write_text(json.dumps(cov, indent=1))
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


def detail(date: str, limit: int | None):
    d = ROOT / "data" / date
    det_f = d / "detail.jsonl"
    done = set()
    if det_f.exists():
        done = {json.loads(l)["id"] for l in det_f.open()}
    cards = {}
    for l in (d / "listing_cards.jsonl").open():
        c = json.loads(l)
        cards.setdefault(c["id"], c)
    todo = [c for c in cards.values() if classify(c["title"])[0] != "excluded" and c["id"] not in done]
    print(f"{len(cards)} unique cards, {len(todo)} to fetch, {len(done)} done", flush=True)
    for n, c in enumerate(todo[:limit], 1):
        rec = {"id": c["id"], "link": c["link"], "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        try:
            jl = jsonld(get(c["link"]))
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
        with det_f.open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if n % 25 == 0:
            print(f"  {n}/{len(todo)}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["listing", "detail"])
    ap.add_argument("--date", required=True)
    ap.add_argument("--cities", nargs="*", default=["london", "berlin", "newyork", "amsterdam"])
    ap.add_argument("--queries", nargs="*", default=QUERIES)
    ap.add_argument("--max-pages", type=int, default=200)
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    listing(a.date, a.cities, a.queries, a.max_pages) if a.stage == "listing" else detail(a.date, a.limit)
