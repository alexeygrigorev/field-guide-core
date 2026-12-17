# field-guide-core

Shared job-market collector for the Engineering Field Guides
([AI](https://github.com/alexeygrigorev/ai-engineering-field-guide),
[Agentic](https://github.com/alexeygrigorev/agentic-engineering-field-guide) and
[Data](https://github.com/alexeygrigorev/data-engineering-field-guide)).
Each guide keeps only a thin config and entry points; the crawl, dedup, download and
extraction code lives here.

## Use it from a guide

Pin an exact commit (or a `v*` tag) so a collection run is reproducible:

```toml
dependencies = ["field-guide-core @ git+https://github.com/alexeygrigorev/field-guide-core@<commit-sha>"]
```

The repository is public, so CI and the scheduled host need no credentials.

```python
from pathlib import Path
from field_guide_core import GuideConfig, cli

CONFIG = GuideConfig.with_standard_layout(
    "Data Engineering", Path(__file__).resolve().parent,
    user_agent="DataEngineeringFieldGuide/1.0",
    cities={"london": {"name": "London, UK", "base_url": "https://builtin.com/jobs?city=London&state=England&country=GBR&allLocations=true"}},
    roles=("Data Engineer",),
)

if __name__ == "__main__":
    cli.run(CONFIG, "monthly")   # or "scrape", "dedup", "download", "extract"
```

Or from the shell: `python -m field_guide_core my_guide_config:CONFIG monthly --date 2026-12-25`.

## What it does

`monthly` runs the link-then-scrape snapshot that every guide uses:

1. `scrape` – Built In listing pages per (city, role) -> `data/builtin/<city>_<YYYYMMDD>.json`,
   `data/builtin/stats_<city>_<YYYYMMDD>.json`, `data/scrapes/<date>/all_jobs.csv`
2. `dedup` – spam filter, (title, company) and global-id dedup -> `data/scrapes/<date>/all_jobs_dedup.csv`, `data/all_jobs_dedup.csv`
3. `download` – job detail HTML -> `jobs/raw/<date>/` (git-ignored)
4. `extract` – JSON-LD -> `data_raw/<date>/<id>_<company>_<title>.yaml`

`field_guide_core.snapshot` is the staged variant used by the Data guide: a resumable listing walk per (city, query)
then a resumable detail fetch (`listing_cards.jsonl`, `coverage_listing.json`, `detail.jsonl` under `<root>/data/<date>/`),
configured with a `SnapshotConfig` that carries the guide's title classifier.

Bounded runs: `monthly --cities london --roles "Data Engineer" --pages-per-role 1`.

## Access behavior

- Requests are direct, paced (`request_pause`, default 3 s), never proxied, and never read proxy environment variables.
- HTTP 401/403/429 aborts the run (no retry, no partial snapshot is published).
- No `robots.txt` or Terms of Use check comes before a collection or stops it (Alexey, 2026-12-17: «we don't check robots»). `tests/test_docs.py` refuses the opposite wording here and in `AGENTS.md`.
- Built In is the only collection source. The Greenhouse employer-board module was removed (Alexey, 2026-12-17: «greenhouse? where is it coming from? I needed the usual builtin scrape», «greenchouse remove»). `tests/test_docs.py` refuses a second-source module here and wording here and in `AGENTS.md`.

## Develop

```bash
pip install -e '.[test]'
pytest
```

Tests run the whole pipeline against a local stand-in for Built In and compare extraction
byte-for-byte with output of the legacy per-guide extractor.
