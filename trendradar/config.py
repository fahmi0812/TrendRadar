"""Load config.json and filesystem paths."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
DB_PATH = DATA_DIR / "trendradar.sqlite"
PUBLIC_DIR = ROOT / "public"
CONFIG_PATH = ROOT / "config.json"


def load_config() -> dict:
    with CONFIG_PATH.open(encoding="utf-8") as fh:
        return json.load(fh)


def countries() -> list[dict]:
    return load_config()["countries"]


def country_codes() -> list[str]:
    return [row["code"] for row in countries()]
