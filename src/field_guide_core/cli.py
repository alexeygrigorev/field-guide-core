"""Command dispatch shared by every guide's thin entry points.

A guide's script does `run(CONFIG, "monthly")`; `python -m field_guide_core module:CONFIG command`
does the same from the shell.
"""
from __future__ import annotations

import argparse
import importlib
import sys
from typing import Callable

from . import clean_dedup, download_html, extract_html, listings, monthly
from .config import GuideConfig, configure

COMMANDS: dict[str, Callable[[list[str] | None], object]] = {
    "scrape": listings.main,
    "dedup": clean_dedup.main,
    "download": download_html.main,
    "extract": extract_html.main,
    "monthly": monthly.main,
}


def run(config: GuideConfig, command: str, argv: list[str] | None = None):
    """Run one collector command for `config`; argv defaults to the process arguments."""
    configure(config)
    return COMMANDS[command](sys.argv[1:] if argv is None else argv)


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(prog="field_guide_core", description=__doc__)
    parser.add_argument("guide", help="module:attribute holding the guide's GuideConfig")
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("rest", nargs=argparse.REMAINDER, help="arguments passed to the command")
    args = parser.parse_args(argv)
    module, _, attr = args.guide.partition(":")
    config = getattr(importlib.import_module(module), attr or "CONFIG")
    return run(config, args.command, args.rest)
