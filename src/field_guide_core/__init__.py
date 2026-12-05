"""Shared job-market collector for the Field Guides (Built In listings, Greenhouse boards)."""
from .config import GuideConfig, active, configure

__version__ = "0.1.0"
__all__ = ["GuideConfig", "active", "configure", "__version__"]
