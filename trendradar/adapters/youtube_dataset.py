"""YouTube trending history from the CC0 Kaggle dataset."""

from __future__ import annotations

import csv
import io
import os
import zipfile
from datetime import date
from pathlib import Path

from trendradar.config import load_config
from trendradar.http import cache_file, fetch_bytes
from trendradar.records import Record

NAME = "youtube_dataset"
KAGGLE_URL = (
    "https://www.kaggle.com/api/v1/datasets/download/"
    "shebilmsp/youtube-trending-dataset-updated-daily"
)


def _zip_path() -> Path:
    override = os.environ.get("TRENDRADAR_YOUTUBE_ZIP")
    if override:
        return Path(override)
    path = cache_file("youtube-trending.zip")
    if not path.exists():
        print("  downloading YouTube trending dataset", flush=True)
        path.write_bytes(fetch_bytes(KAGGLE_URL, pause=False, timeout=180))
    return path


def _engagement(row: dict) -> float:
    views = float(row.get("views") or 0)
    likes = float(row.get("likes") or 0)
    comments = float(row.get("comments") or 0)
    if views <= 0:
        return 0.0
    return (likes + comments * 2) / views


def collect(mode: str, start: date, end: date) -> list[Record]:
    if mode != "backfill":
        return []
    wanted = set(load_config().get("youtube_countries") or [])
    path = _zip_path()
    records: list[Record] = []
    with zipfile.ZipFile(path) as archive:
        names = [
            name
            for name in archive.namelist()
            if name.startswith("videos/country=") and name.endswith(".csv")
        ]
        print(f"  youtube_dataset files={len(names)}", flush=True)
        for name in names:
            # videos/country=US/year=2025/month=12/trending_US_2025-12-10.csv
            parts = name.split("/")
            country = parts[1].split("=", 1)[-1]
            if wanted and country not in wanted:
                continue
            day = name.rsplit("_", 1)[-1].replace(".csv", "")
            if day < start.isoformat() or day > end.isoformat():
                continue
            with archive.open(name) as raw:
                text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace")
                rows = list(csv.DictReader(text))
            if not rows:
                continue
            rates = sorted(_engagement(row) for row in rows)
            median = rates[len(rates) // 2]
            for rank, row in enumerate(rows, start=1):
                title = (row.get("title") or "").strip()
                tags = [tag.strip() for tag in (row.get("tags") or "").split(",") if tag.strip()]
                topic = tags[0].lstrip("#") if tags else title
                rate = _engagement(row)
                # Lower ranks and below-median engagement are the comparison set.
                is_top = rank <= 35 and rate >= median * 0.6
                duration = row.get("duration") or ""
                fmt = "video"
                records.append(
                    Record(
                        platform="youtube",
                        format=fmt,
                        topic=topic or title,
                        country=country,
                        date=day,
                        rank=rank,
                        metrics={
                            "title": title,
                            "views": float(row.get("views") or 0),
                            "likes": float(row.get("likes") or 0),
                            "comments": float(row.get("comments") or 0),
                            "engagement_rate": round(rate, 6),
                            "category": row.get("category_name"),
                            "channel": row.get("channel_title"),
                            "duration_seconds": float(duration) if str(duration).isdigit() else None,
                            "video_id": row.get("video_id"),
                        },
                        source_url=f"https://www.youtube.com/watch?v={row.get('video_id')}",
                        source_name=NAME,
                        is_top=is_top,
                    )
                )
    return records
