"""Direct HTTP access shared by the listing scraper.

Requests are paced, never routed through a proxy, and an access refusal (401/403/429)
is raised to the caller so a scheduled run stops instead of publishing partial data.
"""
from __future__ import annotations

import random
import time

import requests

ACCESS_REFUSED = {401, 403, 429}


def fetch_text(url: str, *, user_agent: str, pause: float = 3.0, retries: int = 3, timeout: int = 60) -> str | None:
    """GET a page and return its text, or None after exhausting retries."""
    for attempt in range(retries):
        try:
            time.sleep(pause)
            with requests.Session() as session:
                session.trust_env = False
                resp = session.get(url, headers={"User-Agent": user_agent}, timeout=timeout)
                resp.raise_for_status()
                return resp.text
        except requests.RequestException as e:
            if e.response is not None and e.response.status_code in ACCESS_REFUSED:
                raise
            if attempt < retries - 1:
                time.sleep(3 * (attempt + 1) + random.uniform(0, 2))
            else:
                print(f"    Failed after {retries} attempts ({url}): {e}")
    return None
