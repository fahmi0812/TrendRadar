"""Tiny weekly sample during a host build when APIFY_TOKEN is present."""

from __future__ import annotations

import os
import sys


def main() -> int:
    if not os.environ.get("APIFY_TOKEN", "").strip():
        print("apify build skipped: no token")
        return 0
    os.environ.setdefault("APIFY_ENABLED", "1")
    os.environ.setdefault("APIFY_TOPICS", "2")
    os.environ.setdefault("APIFY_POSTS", "4")
    os.environ.setdefault("APIFY_MAX_USD", "0.25")
    from trendradar.pipeline import run_apify

    result = run_apify()
    print(result["detail"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
