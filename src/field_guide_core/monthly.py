#!/usr/bin/env python3
"""One-command monthly live snapshot runner: listings -> dedup -> HTML -> structured YAML."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date

import pandas as pd

from . import clean_dedup, download_html, extract_html, listings, paths
from .config import active


def run_step(label: str, command: str, fn, argv: list[str]) -> None:
    print(f"\n{'=' * 60}\nSTEP: {label}\nCMD: {command} {' '.join(argv)}\n{'=' * 60}")
    fn(argv)


def main(argv: list[str] | None = None) -> None:
    cfg = active()
    parser = argparse.ArgumentParser(description=f"Run monthly Built In job snapshot for the {cfg.name} guide")
    parser.add_argument("--date", default=date.today().isoformat(), help="Snapshot date (YYYY-MM-DD)")
    parser.add_argument("--sample-per-city", type=int, default=cfg.default_sample_per_city, help="Random sample size per city-month (0 = all)")
    parser.add_argument("--pages-per-role", type=int, default=cfg.default_pages_per_role, help="Pages per (city, role) (0 = all)")
    parser.add_argument("--cities", nargs="*", default=[], help="Restrict the crawl to these configured cities (bounded runs)")
    parser.add_argument("--roles", nargs="*", default=None, help="Restrict the crawl to these role searches (bounded runs)")
    args = parser.parse_args(argv)

    scraped_date = args.date
    scrape_args = [
        *args.cities,
        "--date", scraped_date,
        "--sample-per-city", str(args.sample_per_city),
        "--pages-per-role", str(args.pages_per_role),
    ]
    if args.roles is not None:
        scrape_args += ["--roles", *args.roles]
    run_step("1. Scrape Built In listings", "scrape_builtin_requests", listings.main, scrape_args)

    raw_csv = paths.combined_csv_path(scraped_date)
    if not raw_csv.exists():
        print(f"No jobs scraped for {scraped_date}; exiting.")
        return

    run_step("2. Clean & deduplicate", "clean_dedup", clean_dedup.main, [str(raw_csv)])

    dedup_csv = paths.dedup_csv_path(scraped_date)
    if not dedup_csv.exists():
        print(f"No dedup CSV found at {dedup_csv}; exiting.")
        return

    run_step("3. Download job HTML pages", "download_all_html", download_html.main, ["--csv", str(dedup_csv)])
    run_step("4. Extract structured YAML", "extract_from_html", extract_html.main, ["--all", "--csv", str(dedup_csv)])

    # Print per-city summary
    df = pd.read_csv(dedup_csv)
    yaml_dir = paths.RAW_YAML_DIR / scraped_date
    yaml_ids = {p.name.split("_", 1)[0] for p in yaml_dir.glob("*.yaml")} if yaml_dir.exists() else set()

    print(f"\n{'=' * 60}")
    print(f"SNAPSHOT SUMMARY ({scraped_date})")
    print(f"{'=' * 60}")
    print(f"{'City':15s} {'Listings':>10s} {'Extracted YAML':>15s}")
    print("-" * 42)
    city_counts = Counter(df["city"].fillna("unknown"))
    extracted_counts: Counter[str] = Counter()
    for _, row in df.iterrows():
        if str(row.get("id", "")) in yaml_ids:
            extracted_counts[str(row.get("city", "unknown"))] += 1
    for city in sorted(city_counts):
        print(f"{city:15s} {city_counts[city]:10d} {extracted_counts[city]:15d}")
    print("-" * 42)
    print(f"{'TOTAL':15s} {len(df):10d} {len(yaml_ids):15d}")
