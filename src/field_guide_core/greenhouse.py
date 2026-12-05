"""Stage a small employer-board sample using the public Greenhouse Job Board API."""
from __future__ import annotations

import csv
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

API_URL = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs"
ENGINEER_TITLE = re.compile(r"\bengineers?\b", re.IGNORECASE)


@dataclass(frozen=True)
class GreenhouseConfig:
    """What a guide collects from public Greenhouse employer boards."""

    source: str
    staging_root: Path
    boards: dict[str, str]  # board token -> company name
    markets: dict[str, str]  # market id -> regex alternation of location names
    title_pattern: re.Pattern  # topic terms the title must contain (besides "engineer")
    user_agent: str
    listing_csv_fields: tuple[str, ...]

    @property
    def market_patterns(self) -> dict[str, re.Pattern]:
        return {m: re.compile(rf"\b(?:{names})\b", re.IGNORECASE) for m, names in self.markets.items()}

    @property
    def csv_fields(self) -> tuple[str, ...]:
        return self.listing_csv_fields + (
            "source", "source_board", "source_post_id", "source_url", "source_updated_at", "markets",
        )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def now():
    return datetime.now(timezone.utc)


def fetch_board(url, user_agent="FieldGuideCore/1.0"):
    request = Request(url, headers={
        "Accept": "application/json",
        "User-Agent": user_agent,
    })
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=30) as response:
        return response.status, json.load(response)


def listing_rows(config, board, company, url, payload, scraped_date):
    market_patterns = config.market_patterns
    jobs = payload["jobs"]
    if not isinstance(jobs, list) or payload["meta"]["total"] != len(jobs):
        raise ValueError("Invalid or incomplete Greenhouse jobs list")

    rows = []
    for job in jobs:
        title = job["title"]
        location = job["location"]["name"]
        post_id = job["id"]
        link = job["absolute_url"]
        if not (
            isinstance(title, str) and isinstance(location, str)
            and type(post_id) is int and post_id > 0
            and isinstance(link, str) and link.startswith("https://")
        ):
            raise ValueError("Invalid Greenhouse posting fields")
        markets = [market for market, pattern in market_patterns.items() if pattern.search(location)]
        if not (markets and config.title_pattern.search(title) and ENGINEER_TITLE.search(title)):
            continue
        rows.append({
            "title": title,
            "company": company,
            "location": location,
            "link": link,
            "id": f"greenhouse:{board}:{post_id}",
            "scraped_date": scraped_date,
            "source": config.source,
            "source_board": board,
            "source_post_id": post_id,
            "source_url": url,
            "source_updated_at": job.get("updated_at"),
            "markets": "|".join(markets),
        })
    return rows


def count_markets(config, rows):
    counts = dict.fromkeys(config.markets, 0)
    for row in rows:
        for market in row["markets"].split("|"):
            counts[market] += 1
    return counts


def write_csv(config, path, rows):
    with path.open("x", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=config.csv_fields)
        writer.writeheader()
        writer.writerows(rows)


def collect(config, run_dir, *, fetch=None, pause=time.sleep):
    boards = config.boards
    source = config.source
    if fetch is None:
        def fetch(url):
            return fetch_board(url, config.user_agent)
    start = now()
    run_dir.mkdir(parents=True, exist_ok=False)
    print(f"START {start.isoformat()} {source} {run_dir}", flush=True)

    rows = []
    results = {}
    stopped = False
    for board, company in boards.items():
        url = API_URL.format(board=board)
        result = {"url": url}
        results[board] = result
        if stopped:
            result["error"] = "Skipped after an access restriction or rate limit"
            continue
        try:
            status, payload = fetch(url)
            result["http_status"] = status
            result["fetched_at"] = now().isoformat()
            if status != 200:
                raise ValueError(f"Unexpected HTTP status {status}")
            eligible = listing_rows(config, board, company, url, payload, start.date().isoformat())
            result.update(postings=len(payload["jobs"]), eligible=len(eligible))
            rows.extend(eligible)
            print(f"HTTP {status} {url} postings={result['postings']} eligible={len(eligible)}", flush=True)
        except HTTPError as exc:
            result["http_status"] = exc.code
            if exc.headers and exc.headers.get("Retry-After"):
                result["retry_after"] = exc.headers["Retry-After"]
            result["error"] = f"HTTP {exc.code}"
            stopped = exc.code in {401, 403, 429} or "retry_after" in result
            exc.close()
        except (URLError, OSError, ValueError, KeyError, TypeError) as exc:
            result["error"] = str(exc)
        if "error" in result:
            print(f"FAILED {url} {result['error']}", file=sys.stderr, flush=True)
        if board != next(reversed(boards)) and not stopped:
            pause(1)

    successful = sum("postings" in result for result in results.values())
    unique = {}
    for row in rows:
        unique.setdefault(row["id"], row)
    deduped = list(unique.values())
    if rows:
        write_csv(config, run_dir / "all_jobs.csv", rows)
        write_csv(config, run_dir / "all_jobs_dedup.csv", deduped)

    if not successful:
        status = "all_sources_failed"
    elif not rows:
        status = "zero_eligible"
    elif successful != len(boards):
        status = "partial"
    else:
        status = "success"
    summary = {
        "source": source,
        "run_id": run_dir.name,
        "started_at": start.isoformat(),
        "finished_at": now().isoformat(),
        "status": status,
        "boards": results,
        "boards_successful": successful,
        "board_postings": sum(result.get("postings", 0) for result in results.values()),
        "eligible_listings": len(rows),
        "deduplicated_listings": len(deduped),
        "duplicates_removed": len(rows) - len(deduped),
        "eligible_by_market": count_markets(config, rows),
        "deduplicated_by_market": count_markets(config, deduped),
    }
    receipt = run_dir / "run.json"
    with receipt.open("x", encoding="utf-8") as output:
        json.dump(summary, output, indent=2)
        output.write("\n")
    print(f"{status}: {len(rows)} eligible, {len(deduped)} distinct; receipt {receipt}", flush=True)
    return 0 if status == "success" else 1


def main(config, argv=None):
    run_id = now().strftime("%Y%m%dT%H%M%S%fZ")
    return collect(config, config.staging_root / run_id)
