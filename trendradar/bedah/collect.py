"""python -m trendradar videos — build a short-video library (idempotent)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from trendradar.adapters import douyin, tiktok_embed, yt_shorts
from trendradar.bedah import MANIFEST_COLUMNS
from trendradar.bedah.download import download_one
from trendradar.bedah.links import load_links_csv
from trendradar.bedah.parse import utc_today


def write_manifest(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") if row.get(col) is not None else "" for col in MANIFEST_COLUMNS})


def write_douyin_hot(library: Path) -> int:
    try:
        payload = __import__("trendradar.http", fromlist=["fetch_json"]).fetch_json(
            douyin.HOT_URL, cache=False
        )
        items = douyin.parse_hot_items(payload)
    except Exception as exc:
        print(f"  douyin hot list skipped: {exc}", flush=True)
        return 0
    path = library / "douyin-hot.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["platform", "country", "rank", "title", "hot_value", "url", "event_time", "download_status", "note"]
        )
        for rank, item in enumerate(items, start=1):
            writer.writerow(
                [
                    "douyin",
                    "CN",
                    rank,
                    item.get("title") or "",
                    item.get("hot_value") or "",
                    item.get("link") or "",
                    "",
                    "metadata_only",
                    "Douyin needs cookies; hot list is topics, no video ids",
                ]
            )
    print(f"  douyin metadata-only topics={len(items)}", flush=True)
    return len(items)


def collect_library(
    out_dir: str | Path,
    markets: list[str],
    top_n: int = 50,
    under_n: int = 30,
    links_csv: str | Path | None = None,
) -> dict:
    library = Path(out_dir)
    library.mkdir(parents=True, exist_ok=True)
    today = utc_today()
    jobs = []
    print("discovering YouTube Shorts…", flush=True)
    yt_candidates = yt_shorts.discover(markets)
    (library / "meta").mkdir(parents=True, exist_ok=True)
    (library / "meta" / "yt-candidates.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in yt_candidates) + ("\n" if yt_candidates else ""),
        encoding="utf-8",
    )
    jobs.extend(yt_shorts.select_top_under(yt_candidates, markets, top_n, under_n, today=today))
    print("discovering TikTok embed tags…", flush=True)
    jobs.extend(tiktok_embed.discover(markets, per_market=max(10, under_n)))
    if links_csv:
        print(f"loading user links {links_csv}", flush=True)
        jobs.extend(load_links_csv(links_csv))
    results = []
    for index, job in enumerate(jobs, start=1):
        result = download_one(job, library, today=today)
        results.append(result)
        print(
            f"  {index}/{len(jobs)} {result.get('platform')} {result.get('country')} "
            f"{result.get('id')} {result.get('download_status')}",
            flush=True,
        )
    ok_rows = [row for row in results if row.get("download_status") == "ok"]
    fail_rows = [row for row in results if row.get("download_status") != "ok"]
    write_manifest(library / "manifest.csv", ok_rows)
    write_manifest(library / "failed.csv", fail_rows)
    write_douyin_hot(library)
    print(f"library {library} ok={len(ok_rows)} failed={len(fail_rows)}", flush=True)
    return {"ok": len(ok_rows), "failed": len(fail_rows), "jobs": len(jobs)}
