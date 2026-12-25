"""TikTok hashtag and sound history from the Hugging Face Creative Center dump."""

from __future__ import annotations

from datetime import date

from trendradar.http import cache_file, fetch_bytes
from trendradar.records import Record

NAME = "tiktok_hf"
BASE = "https://huggingface.co/datasets/lingbow/tiktok-trending-hashtags-music/resolve/main"


def _load_table(filename: str):
    import pyarrow.parquet as pq

    path = cache_file(filename)
    if not path.exists():
        path.write_bytes(fetch_bytes(f"{BASE}/{filename}", pause=False))
    return pq.read_table(path).to_pylist()


def _sample_day(rows: list[dict], metric_key: str) -> list[dict]:
    """Keep about 70% leaders and 30% weaker rows from the same board."""
    rows = sorted(rows, key=lambda row: int(row.get("rank") or 999))
    if not rows:
        return []
    leaders = [row for row in rows if int(row.get("rank") or 999) <= 20]
    weak = [
        row
        for row in rows
        if int(row.get("rank") or 0) >= 70
        or row.get("rank_diff_label") == "decrease"
    ]
    # Aim near 70/30 when the board has weaker rows.
    want_weak = max(1, round(len(leaders) * 0.3 / 0.7)) if leaders else 0
    picked_weak = weak[:want_weak]
    chosen = []
    seen = set()
    for row in leaders + picked_weak:
        key = (row.get("hashtag_name") or row.get("music_title"), row.get("rank"))
        if key in seen:
            continue
        seen.add(key)
        chosen.append(row)
    return chosen


def collect(mode: str, start: date, end: date) -> list[Record]:
    if mode != "backfill":
        return []
    records: list[Record] = []
    hashtags = [
        row
        for row in _load_table("trending_hashtags.parquet")
        if int(row.get("window_days") or 0) == 7
        and start.isoformat() <= str(row.get("date")) <= end.isoformat()
    ]
    music = [
        row
        for row in _load_table("trending_music.parquet")
        if int(row.get("window_days") or 0) == 7
        and start.isoformat() <= str(row.get("date")) <= end.isoformat()
    ]
    print(f"  tiktok_hf hashtags={len(hashtags)} music={len(music)}", flush=True)

    by_day: dict[str, list[dict]] = {}
    for row in hashtags:
        by_day.setdefault(str(row["date"]), []).append(row)
    for day, rows in by_day.items():
        for row in _sample_day(rows, "video_views"):
            rank = int(row.get("rank") or 0) or None
            records.append(
                Record(
                    platform="tiktok",
                    format="video",
                    topic=str(row.get("hashtag_name") or ""),
                    country=str(row.get("country_code") or "US"),
                    date=day,
                    rank=rank,
                    metrics={
                        "video_views": row.get("video_views"),
                        "publish_count": row.get("publish_count"),
                        "rank_diff_label": row.get("rank_diff_label"),
                        "industry": row.get("industry"),
                    },
                    source_url="https://huggingface.co/datasets/lingbow/tiktok-trending-hashtags-music",
                    source_name=NAME,
                    is_top=(rank or 99) <= 20,
                )
            )

    by_day = {}
    for row in music:
        by_day.setdefault(str(row["date"]), []).append(row)
    for day, rows in by_day.items():
        for row in _sample_day(rows, "rank"):
            rank = int(row.get("rank") or 0) or None
            title = str(row.get("music_title") or "")
            author = str(row.get("music_author") or "")
            topic = f"{title} — {author}".strip(" —")
            records.append(
                Record(
                    platform="tiktok",
                    format="video",
                    topic=topic,
                    country=str(row.get("country_code") or "US"),
                    date=day,
                    rank=rank,
                    metrics={
                        "kind": "sound",
                        "rank_diff_label": row.get("rank_diff_label"),
                        "duration": row.get("duration"),
                    },
                    source_url="https://huggingface.co/datasets/lingbow/tiktok-trending-hashtags-music",
                    source_name="tiktok_hf_music",
                    is_top=(rank or 99) <= 20,
                )
            )
    return records
