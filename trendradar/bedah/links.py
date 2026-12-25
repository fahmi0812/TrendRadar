"""User-supplied Instagram / X (and other) links. No login scraping."""

from __future__ import annotations

import csv
from pathlib import Path
from urllib.parse import urlparse

HOST_PLATFORM = {
    "www.instagram.com": "instagram",
    "instagram.com": "instagram",
    "www.x.com": "x",
    "x.com": "x",
    "twitter.com": "x",
    "www.twitter.com": "x",
    "www.youtube.com": "youtube",
    "youtube.com": "youtube",
    "youtu.be": "youtube",
    "www.tiktok.com": "tiktok",
    "tiktok.com": "tiktok",
}


def infer_platform(url: str) -> str:
    host = urlparse(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return HOST_PLATFORM.get(host) or HOST_PLATFORM.get("www." + host) or ""


def infer_id(url: str, platform: str) -> str:
    path = urlparse(url).path.strip("/")
    parts = [p for p in path.split("/") if p]
    if platform == "youtube":
        if "shorts" in parts:
            return parts[parts.index("shorts") + 1] if parts.index("shorts") + 1 < len(parts) else ""
        if "watch" in path:
            from urllib.parse import parse_qs

            return (parse_qs(urlparse(url).query).get("v") or [""])[0]
        return parts[-1] if parts else ""
    if platform in {"instagram", "x", "tiktok"}:
        return parts[-1] if parts else ""
    return parts[-1] if parts else url


def load_links_csv(path: str | Path) -> list[dict]:
    rows = []
    with Path(path).open(encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            url = (raw.get("url") or raw.get("link") or "").strip()
            if not url:
                continue
            platform = (raw.get("platform") or infer_platform(url)).strip().lower()
            if not platform:
                continue
            vid = (raw.get("id") or infer_id(url, platform)).strip()
            rows.append(
                {
                    "platform": platform,
                    "country": (raw.get("country") or "GLOBAL").strip() or "GLOBAL",
                    "id": vid,
                    "url": url,
                    "title": raw.get("title") or "",
                    "label": (raw.get("label") or "user_link").strip() or "user_link",
                    "source_query": raw.get("source_query") or f"user {platform}-links",
                }
            )
    return rows
