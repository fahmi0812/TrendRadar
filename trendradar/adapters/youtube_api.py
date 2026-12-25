"""Ongoing YouTube mostPopular chart. Skips when YOUTUBE_API_KEY is missing."""

from __future__ import annotations

import os
from datetime import date

from trendradar.config import load_config
from trendradar.http import fetch_json
from trendradar.records import Record

NAME = "youtube_api"


def collect(mode: str, start: date, end: date) -> list[Record]:
    if mode != "daily":
        return []
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        print("  youtube_api skipped: YOUTUBE_API_KEY is not set", flush=True)
        return []
    records: list[Record] = []
    today = end.isoformat()
    for country in load_config().get("youtube_countries") or []:
        url = (
            "https://www.googleapis.com/youtube/v3/videos"
            f"?part=snippet,statistics,contentDetails&chart=mostPopular"
            f"&maxResults=50&regionCode={country}&key={key}"
        )
        try:
            payload = fetch_json(url, pause=True, cache=False)
        except Exception as exc:
            print(f"  youtube_api {country} failed: {exc}", flush=True)
            continue
        items = payload.get("items") or []
        rates = []
        parsed = []
        for rank, item in enumerate(items, start=1):
            stats = item.get("statistics") or {}
            snippet = item.get("snippet") or {}
            views = float(stats.get("viewCount") or 0)
            likes = float(stats.get("likeCount") or 0)
            comments = float(stats.get("commentCount") or 0)
            rate = ((likes + comments * 2) / views) if views else 0
            rates.append(rate)
            parsed.append((rank, item, snippet, views, likes, comments, rate))
        median = sorted(rates)[len(rates) // 2] if rates else 0
        for rank, item, snippet, views, likes, comments, rate in parsed:
            tags = snippet.get("tags") or []
            title = snippet.get("title") or ""
            topic = tags[0] if tags else title
            records.append(
                Record(
                    platform="youtube",
                    format="video",
                    topic=topic,
                    country=country,
                    date=today,
                    rank=rank,
                    metrics={
                        "title": title,
                        "views": views,
                        "likes": likes,
                        "comments": comments,
                        "engagement_rate": round(rate, 6),
                        "channel": snippet.get("channelTitle"),
                        "video_id": item.get("id"),
                    },
                    source_url=f"https://www.youtube.com/watch?v={item.get('id')}",
                    source_name=NAME,
                    is_top=rank <= 35 and rate >= median * 0.6,
                )
            )
    return records
