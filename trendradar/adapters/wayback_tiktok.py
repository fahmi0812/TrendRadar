"""TikTok Creative Center popular hashtags from Wayback snapshots."""

from __future__ import annotations

import json
import re
from datetime import date, datetime

from trendradar.http import fetch_json, fetch_text
from trendradar.records import Record

NAME = "wayback_tiktok"
PAGE = "ads.tiktok.com/business/creativecenter/inspiration/popular/hashtag/pc/en"
CDX = (
    "https://web.archive.org/cdx/search/cdx?url={url}&from={start}&to={end}"
    "&output=json&fl=timestamp&collapse=timestamp:6"
)


def parse_creative_center(html: str) -> list[dict]:
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        html,
        flags=re.S,
    )
    if not match:
        return []
    data = json.loads(match.group(1))
    found: list[dict] = []

    def walk(node):
        if isinstance(node, dict):
            if "hashtagName" in node and "rank" in node:
                found.append(node)
                return
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    found.sort(key=lambda row: int(row.get("rank") or 999))
    return found


def collect(mode: str, start: date, end: date) -> list[Record]:
    if mode != "backfill":
        return []
    rows = fetch_json(CDX.format(url=PAGE, start=start.strftime("%Y"), end=end.strftime("%Y")))
    stamps = [row[0] for row in rows[1:]]
    print(f"  wayback_tiktok: {len(stamps)} snapshots", flush=True)
    records: list[Record] = []
    for stamp in stamps:
        snap = f"https://web.archive.org/web/{stamp}id_/https://{PAGE}"
        try:
            html = fetch_text(snap)
        except Exception:
            snap = f"https://web.archive.org/web/{stamp}/https://{PAGE}"
            try:
                html = fetch_text(snap)
            except Exception as exc:
                print(f"  skip {snap}: {exc}", flush=True)
                continue
        items = parse_creative_center(html)
        observed = datetime.strptime(stamp[:8], "%Y%m%d").date().isoformat()
        views = [float(item.get("videoViews") or 0) for item in items]
        median = sorted(views)[len(views) // 2] if views else 0
        for item in items:
            rank = int(item.get("rank") or 0) or None
            video_views = float(item.get("videoViews") or 0)
            country = (item.get("countryInfo") or {}).get("id") or "WW"
            if country == "ALL":
                country = "WW"
            is_top = (rank or 99) <= 12 and video_views >= median
            records.append(
                Record(
                    platform="tiktok",
                    format="video",
                    topic=str(item.get("hashtagName") or ""),
                    country=country,
                    date=observed,
                    rank=rank,
                    metrics={
                        "video_views": video_views,
                        "publish_count": item.get("publishCnt"),
                        "promoted": bool(item.get("isPromoted")),
                    },
                    source_url=snap,
                    source_name=NAME,
                    is_top=is_top,
                )
            )
    return records
