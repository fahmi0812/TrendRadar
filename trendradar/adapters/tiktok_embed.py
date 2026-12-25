"""TikTok public embed tag pages. Country is a hashtag-language guess (weak)."""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request

NAME = "tiktok_embed"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
TAGS = {
    "JP": ["クリスマス", "ショートドラマ", "ai動画", "猫", "バズった"],
    "KR": ["크리스마스", "숏폼", "ai영상", "고양이", "먹방"],
    "ID": ["indonesia", "fypindonesia", "lucu", "viral", "kucing"],
    "US": ["christmas", "viral", "aivideo", "funny", "storytime"],
}


def parse_embed_html(html: str, country: str, tag: str) -> list[dict]:
    match = re.search(r'<script id="__FRONTITY_CONNECT_STATE__"[^>]*>(.*?)</script>', html, re.S)
    if not match:
        return []
    payload = json.loads(match.group(1))
    video_list = []
    for value in (payload.get("source") or {}).get("data", {}).values():
        if isinstance(value, dict) and value.get("videoList"):
            video_list = value["videoList"]
    rows = []
    for item in video_list:
        vid = str(item.get("id") or "")
        if not vid:
            continue
        author = item.get("authorUniqueId") or ""
        url = (
            f"https://www.tiktok.com/@{author}/video/{vid}"
            if author
            else f"https://www.tiktok.com/video/{vid}"
        )
        rows.append(
            {
                "platform": "tiktok",
                "country": country,
                "id": vid,
                "url": url,
                "title": item.get("desc") or "",
                "creator": author,
                "views_approx": item.get("playCount"),
                "label": "top",
                "source_query": f"tiktok tag: {tag} [country_guess_weak]",
            }
        )
    return rows


def discover(markets: list[str], per_market: int = 20, pause: float = 2.0) -> list[dict]:
    rows = []
    seen = set()
    for country in markets:
        for tag in TAGS.get(country, []):
            url = "https://www.tiktok.com/embed/tag/" + urllib.parse.quote(tag)
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            try:
                html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
                found = parse_embed_html(html, country, tag)
            except Exception as exc:
                print(f"  tiktok_embed {country} {tag} failed: {exc}", flush=True)
                continue
            kept = 0
            for row in found:
                if row["id"] in seen:
                    continue
                seen.add(row["id"])
                rows.append(row)
                kept += 1
                if sum(1 for item in rows if item["country"] == country) >= per_market:
                    break
            print(f"  tiktok_embed {country} {tag} {kept}", flush=True)
            time.sleep(pause)
            if sum(1 for item in rows if item["country"] == country) >= per_market:
                break
    return rows
