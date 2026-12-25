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


def apify_config() -> dict:
    cfg = load_config().get("apify") or {}
    platforms = cfg.get("platforms") or ["douyin"]
    if not isinstance(platforms, list):
        platforms = [str(platforms)]
    return {
        "budget_usd": float(cfg.get("budget_usd") or 10),
        "weekly_max_usd": float(cfg.get("weekly_max_usd") or 1.25),
        "enable_other_platforms": bool(cfg.get("enable_other_platforms")),
        "platforms": [str(name).strip() for name in platforms if str(name).strip()],
        "topics": int(cfg.get("topics") or 10),
        "posts": int(cfg.get("posts") or 20),
        "actor": str(cfg.get("actor") or "logiover/douyin-scraper"),
        "price_per_1k": float(cfg.get("price_per_1k") or 3.5),
    }
