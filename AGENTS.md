# Field Guide Core

- Work from `origin/main`; run `pytest` and push verified changes to `main` with a normal fast-forward push.
- Core owns the crawler code shared by the three Field Guides. Role, location, user agent and data layout belong in each guide's `GuideConfig`, not here.
- The guides pin Core by commit SHA. After changing behavior, push first, then bump the pin in each guide and verify its CI.
- Keep storage layout, CSV columns and YAML output stable; `tests/fixtures/builtin/expected` holds output of the legacy extractor.
- Never add proxy routing, credential handling or robots/ToS circumvention.
