# Field Guide Core

- Work from `origin/main`; run `pytest` and push verified changes to `main` with a normal fast-forward push.
- Core owns the crawler code shared by the three Field Guides. Role, location, user agent and data layout belong in each guide's `GuideConfig`, not here.
- The guides pin Core by commit SHA. After changing behavior, push first, then bump the pin in each guide and verify its CI.
- Keep storage layout, CSV columns and YAML output stable; `tests/fixtures/builtin/expected` holds output of the legacy extractor.
- Never add proxy routing or credential handling.
- No `robots.txt` or Terms of Use check comes before a collection or stops it, and no guide doc or intake criterion asks for one (Alexey, 2026-12-17: «we don't check robots»). `tests/test_docs.py` refuses the opposite wording here and in `README.md`.
