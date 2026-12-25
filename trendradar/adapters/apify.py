"""Optional Apify post samples. Off unless APIFY_TOKEN is set and APIFY_ENABLED=1."""

from __future__ import annotations

import os
from datetime import date

from trendradar.records import Record

NAME = "apify"

# One actor slot per platform. Fill in the actor id when you turn this on.
ACTORS = {
    "tiktok": "",
    "instagram": "",
    "facebook": "",
    "threads": "",
}


def collect(mode: str, start: date, end: date) -> list[Record]:
    token = os.environ.get("APIFY_TOKEN", "").strip()
    enabled = os.environ.get("APIFY_ENABLED", "").strip() == "1"
    if not token or not enabled:
        print("  apify skipped: set APIFY_TOKEN and APIFY_ENABLED=1 to turn it on", flush=True)
        return []
    print("  apify is enabled but actor ids are still blank; nothing collected", flush=True)
    return []
