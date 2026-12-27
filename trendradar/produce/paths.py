"""Filesystem locations for produce inputs, cache, and outputs."""

from __future__ import annotations

from pathlib import Path

from trendradar.config import DATA_DIR, PUBLIC_DIR, ROOT

OPPORTUNITIES_PATH = PUBLIC_DIR / "data" / "opportunities.json"
FORMULAS_PATH = PUBLIC_DIR / "data" / "formulas.json"
BROLL_CACHE_DIR = ROOT / ".cache" / "broll"
DEFAULT_BROLL_DIR = ROOT / "assets" / "broll"
DEFAULT_OUTPUT_ROOT = DATA_DIR / "produce"

VIDEO_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
