#!/usr/bin/env python3
"""
Simple HTTP-based job scraper for Built In - no Playwright needed.
Uses requests library instead of browser automation.
Downloads job details sequentially.
"""
import sys
import threading
import time

import requests

from . import paths
from .config import active
from .http import ACCESS_REFUSED
from .paths import dated_output_path, find_scraped_date, infer_job_id_from_filename, iter_files, load_csv_rows, resolve_csv_path

# Thread-safe set for tracking existing job IDs (filled by main())
existing_files: set[str] = set()
existing_lock = threading.Lock()


def fetch_html(url, timeout=60, retries=3):
    """Fetch HTML from a single URL with retries."""
    cfg = active()
    for attempt in range(retries):
        try:
            time.sleep(cfg.request_pause)
            with requests.Session() as session:
                session.trust_env = False
                response = session.get(
                    url, timeout=timeout,
                    headers={"User-Agent": cfg.user_agent},
                )
                response.raise_for_status()
                return response.text, None
        except requests.RequestException as e:
            if e.response is not None and e.response.status_code in ACCESS_REFUSED:
                raise
            if attempt < retries - 1:
                time.sleep(5 * (attempt + 1))
                continue
            return None, str(e)


# Thread-safe counter and lock
counter_lock = threading.Lock()
success_count = 0
skipped_count = 0
failed_count = 0


def get_job_id(url):
    """Extract job ID from URL."""
    from urllib.parse import urlparse
    parsed = urlparse(url)
    return parsed.path.split('/')[-1] if parsed.path.split('/')[-1] else 'unknown'


def process_url(idx, row, total):
    """Process a single URL - fetch and save HTML."""
    global success_count, skipped_count, failed_count

    url = row["link"]
    job_id = get_job_id(url)
    scraped_date = (row.get("scraped_date") or "").strip() or find_scraped_date(job_id)
    if not scraped_date:
        failed_count += 1
        print(f"  [{idx}/{total}] Missing scraped_date for {job_id}")
        return False, f"{url}|missing scraped_date"

    # Check if already downloaded
    with existing_lock:
        if job_id in existing_files:
            global skipped_count
            skipped_count += 1
            print(f"  [{idx}/{total}] SKIP: {job_id}")
            return "skip"

    html, error = fetch_html(url)

    with counter_lock:
        if html:
            filename = save_html(url, html, scraped_date)
            with existing_lock:
                existing_files.add(job_id)
            success_count += 1
            print(f"  [{idx}/{total}] {filename}")
            return True
        else:
            failed_count += 1
            print(f"  [{idx}/{total}] Failed: {error[:50] if error else 'Unknown'}")
            return False, f"{url}|{error}"


def save_html(url, html, scraped_date):
    """Save HTML to file."""
    from urllib.parse import urlparse
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, 'html.parser')

    # Get job ID from URL
    job_id = get_job_id(url)

    # Get title for filename
    title_tag = soup.find('h1')
    if title_tag:
        title = title_tag.get_text().strip()[:30]
        title = ''.join(c if c.isalnum() or c in (' ', '-', '_') else '_' for c in title)
        title = title.strip('_').strip('-')
    else:
        title = f"job_{job_id}"

    title = title.replace(' ', '_')
    title = ''.join(c if c.isalnum() or c in ('_', '-') else '' for c in title)

    # No timestamp - just {title}_{job_id}.html
    filename = f"{title}_{job_id}.html"

    output_file = dated_output_path(paths.RAW_HTML_DIR, scraped_date, filename)
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(html)

    return filename


def main(argv=None):
    import argparse
    cfg = active()
    parser = argparse.ArgumentParser(description='Download job HTMLs')
    parser.add_argument('--csv', type=str, help='Path to CSV file with job links (default: data/all_jobs_dedup.csv)')
    parser.add_argument('--limit', type=int, help='Limit number of URLs to download (for testing)')
    args = parser.parse_args(argv)

    global success_count, skipped_count, failed_count
    success_count = skipped_count = failed_count = 0
    existing_files.clear()
    existing_files.update(infer_job_id_from_filename(path) for path in iter_files(paths.RAW_HTML_DIR, "*.html"))

    print("="*60)
    print("Simple HTTP Job Scraper (no Playwright)")
    print("="*60)

    # Read URLs from CSV
    if args.csv:
        csv_file = resolve_csv_path(args.csv, relative_to=cfg.root)
    else:
        csv_file = paths.GLOBAL_DEDUP_CSV
    if not csv_file.exists():
        print(f"ERROR: {csv_file} not found!")
        return

    rows = [row for row in load_csv_rows(csv_file) if row.get("link")]

    if args.limit:
        rows = rows[:args.limit]
        print(f"\nTEST MODE: Limited to {args.limit} URLs")

    print(f"\nFound {len(rows)} URLs in {csv_file}")
    print(f"Already downloaded: {len(existing_files)}")
    print(f"Retries per URL: 3")
    print(f"Output root: {paths.RAW_HTML_DIR}")
    print(f"\nStarting download...\n")

    failed_urls = []

    for i, row in enumerate(rows, 1):
        result = process_url(i, row, len(rows))
        if result is not True and result != "skip":
            failed_urls.append(result[1] if isinstance(result, tuple) else result)

    # Save failed URLs
    if failed_urls:
        paths.FAILED_QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(paths.FAILED_QUEUE_FILE, 'w', encoding='utf-8') as f:
            f.write('\n'.join(failed_urls))
        sys.exit(f"{len(failed_urls)} URLs failed - saved to {paths.FAILED_QUEUE_FILE}")

    print("\n" + "="*60)
    print(f"COMPLETE: {success_count} downloaded, {skipped_count} skipped, {failed_count} failed")
    print(f"Files saved to: {paths.RAW_HTML_DIR}")
    print("="*60)

