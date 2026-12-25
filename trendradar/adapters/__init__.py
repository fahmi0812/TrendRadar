"""Adapter registry. Add a source by writing one file and listing it here."""

from trendradar.adapters import (
    apify,
    douyin,
    google_trends,
    keenable_live,
    keenable_timemachine,
    tiktok_hf,
    wayback_tiktok,
    wayback_x,
    wikimedia,
    youtube_api,
    youtube_dataset,
)

# Order is the run order. A broken adapter is skipped; the others still run.
ADAPTERS = [
    wayback_x,
    wayback_tiktok,
    tiktok_hf,
    youtube_dataset,
    youtube_api,
    google_trends,
    wikimedia,
    keenable_live,
    keenable_timemachine,
    douyin,
    apify,
]
