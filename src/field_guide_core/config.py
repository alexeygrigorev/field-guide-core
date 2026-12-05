"""Per-guide configuration for the shared Built In collector.

Each Field Guide supplies one GuideConfig: where its data lives, which cities and
role searches it collects, and how it identifies itself. Everything else is shared.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import paths


@dataclass(frozen=True)
class GuideConfig:
    name: str
    root: Path  # base for relative CSV arguments (the guide's collector directory)
    user_agent: str
    cities: dict[str, dict[str, str]]  # id -> {"name": ..., "base_url": ...}
    roles: tuple[str, ...]
    data_dir: Path
    builtin_json_dir: Path
    raw_html_dir: Path
    raw_yaml_dir: Path
    structured_yaml_dir: Path
    failed_queue_file: Path
    spam_companies: tuple[str, ...] = ("Alignerr",)
    request_pause: float = 3.0
    default_pages_per_role: int = 0  # 0 = every listing page
    default_sample_per_city: int = 0  # 0 = no cap
    commit_scope: str = ""  # human-readable scope used in snapshot commit messages
    extra: dict = field(default_factory=dict)

    @classmethod
    def with_standard_layout(cls, name: str, root: Path, **kwargs) -> "GuideConfig":
        """Layout used by the live collectors: data/, data/builtin, jobs/raw, data_raw, data_structured."""
        root = Path(root).resolve()
        return cls(
            name=name,
            root=root,
            data_dir=root / "data",
            builtin_json_dir=root / "data" / "builtin",
            raw_html_dir=root / "jobs" / "raw",
            raw_yaml_dir=root / "data_raw",
            structured_yaml_dir=root / "data_structured",
            failed_queue_file=root / "jobs" / "queue" / "failed_urls.txt",
            **kwargs,
        )


_ACTIVE: GuideConfig | None = None


def configure(config: GuideConfig) -> GuideConfig:
    """Make `config` the active guide for the collector modules."""
    global _ACTIVE
    _ACTIVE = config
    paths.configure(config)
    return config


def active() -> GuideConfig:
    if _ACTIVE is None:
        raise RuntimeError("field_guide_core is not configured; call configure(GuideConfig(...)) first")
    return _ACTIVE
