"""YouTube Shorts search (public HTML). Not part of the daily adapter registry."""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request

from trendradar.bedah.parse import parse_age_days, parse_view_count, under_age_ok

NAME = "yt_shorts"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
LANG = {"JP": "ja-JP", "KR": "ko-KR", "ID": "id-ID", "US": "en-US", "IN": "en-IN"}
QUERIES = {
    "JP": [
        "ショート クリスマス",
        "ショート バズ",
        "AI動画 ショート",
        "猫 ショート",
        "料理 ショート",
        "コント ショート",
        "マイクラ ショート",
        "にじさんじ ショート",
        "アニメ ショート",
        "年末 ショート",
        "ドッキリ ショート",
        "雑学 ショート",
    ],
    "KR": [
        "쇼츠 크리스마스",
        "쇼츠 인기",
        "AI 쇼츠",
        "고양이 쇼츠",
        "먹방 쇼츠",
        "웃긴 쇼츠",
        "마인크래프트 쇼츠",
        "연말 쇼츠",
        "브이로그 쇼츠",
        "챌린지 쇼츠",
        "꿀팁 쇼츠",
    ],
    "ID": [
        "shorts viral indonesia",
        "shorts lucu",
        "shorts natal",
        "shorts masak",
        "shorts kucing",
        "shorts roblox",
        "shorts ai",
        "shorts prank indonesia",
        "shorts drama",
        "shorts tips",
        "shorts horor",
    ],
    "US": [
        "viral shorts",
        "christmas shorts",
        "funny shorts",
        "ai video shorts",
        "cooking shorts",
        "cat shorts",
        "roblox shorts",
        "storytime shorts",
        "life hack shorts",
        "satisfying shorts",
        "minecraft shorts",
    ],
    "IN": ["indian meme shorts", "troll shorts india", "funny meme shorts"],
}


def _walk(obj, out: list) -> None:
    if isinstance(obj, dict):
        if "shortsLockupViewModel" in obj:
            out.append(obj["shortsLockupViewModel"])
        for value in obj.values():
            _walk(value, out)
    elif isinstance(obj, list):
        for value in obj:
            _walk(value, out)


def parse_shorts_search_html(html: str, country: str, query: str) -> list[dict]:
    match = re.search(r"var ytInitialData = (\{.*?\});</script>", html, re.S)
    if not match:
        return []
    items = []
    _walk(json.loads(match.group(1)), items)
    rows = []
    seen = set()
    for item in items:
        vid = (
            item.get("onTap", {})
            .get("innertubeCommand", {})
            .get("reelWatchEndpoint", {})
            .get("videoId")
        )
        if not vid or vid in seen:
            continue
        seen.add(vid)
        overlay = item.get("overlayMetadata", {})
        title = overlay.get("primaryText", {}).get("content") or item.get("accessibilityText") or ""
        parts = overlay.get("secondRow", {}).get("metadataParts") or []
        meta = parts[0].get("text", {}).get("content", "") if parts else ""
        views_part, _, age_part = meta.partition("·")
        rows.append(
            {
                "platform": "youtube",
                "country": country,
                "query": query,
                "id": vid,
                "url": f"https://www.youtube.com/shorts/{vid}",
                "title": title,
                "views_approx": parse_view_count(views_part) if views_part else None,
                "age_text": age_part.strip(),
                "age_days": parse_age_days(age_part),
            }
        )
    return rows


def discover(markets: list[str], pause: float = 1.5) -> list[dict]:
    rows = []
    for country in markets:
        for query in QUERIES.get(country, []):
            url = (
                "https://www.youtube.com/results?search_query="
                + urllib.parse.quote(query)
                + "&sp=EgIQCQ%253D%253D"
            )
            req = urllib.request.Request(
                url,
                headers={"User-Agent": UA, "Accept-Language": LANG.get(country, "en-US")},
            )
            try:
                html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
            except Exception as exc:
                print(f"  yt_shorts {country} {query} failed: {exc}", flush=True)
                continue
            found = parse_shorts_search_html(html, country, query)
            print(f"  yt_shorts {country} {query} {len(found)}", flush=True)
            rows.extend(found)
            time.sleep(pause)
    return rows


def select_top_under(
    candidates: list[dict],
    markets: list[str],
    top_n: int,
    under_n: int,
    today=None,
) -> list[dict]:
    by_country_query: dict[str, dict[str, dict[str, dict]]] = {}
    for row in candidates:
        country = row["country"]
        query = row.get("query") or ""
        by_country_query.setdefault(country, {}).setdefault(query, {})[row["id"]] = row
    selected = []
    used = set()
    for country in markets:
        queries = list(by_country_query.get(country, {}))
        tops: list[dict] = []
        unders: list[dict] = []
        rank = 0
        while len(tops) < top_n and rank < 12:
            for query in queries:
                items = sorted(
                    by_country_query[country][query].values(),
                    key=lambda row: -(row.get("views_approx") or 0),
                )
                if rank < len(items):
                    row = items[rank]
                    if row["id"] not in used and len(tops) < top_n:
                        used.add(row["id"])
                        tops.append({**row, "label": "top", "source_query": query})
            rank += 1
        rank = 0
        while len(unders) < under_n and rank < 20:
            for query in queries:
                pool = [
                    row
                    for row in by_country_query[country][query].values()
                    if under_age_ok(
                        upload_date=row.get("upload_date"),
                        age_days=row.get("age_days"),
                        today=today,
                    )
                ]
                items = sorted(pool, key=lambda row: (row.get("views_approx") or 0))
                if rank < len(items):
                    row = items[rank]
                    if row["id"] not in used and len(unders) < under_n:
                        used.add(row["id"])
                        unders.append({**row, "label": "under", "source_query": query})
            rank += 1
        selected.extend(tops + unders)
        print(f"  yt_shorts select {country} top={len(tops)} under={len(unders)}", flush=True)
    return selected
