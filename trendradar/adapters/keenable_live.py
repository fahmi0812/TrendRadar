"""Live trend recap pages through the Keenable search and fetch API."""

from __future__ import annotations

import os
import re
from datetime import date

from trendradar.config import countries
from trendradar.http import post_json
from trendradar.records import Record

NAME = "keenable_live"

PAGES = [
    ("x", "text", "https://trends24.in/{path}"),
    ("tiktok", "video", "https://trendrole.com/tiktok-trending-sounds"),
]

SEARCHES = [
    ("instagram", "video", "this week's trending Instagram Reels topics and audio"),
    ("instagram", "carousel", "this week's trending Instagram carousel post topics"),
    ("facebook", "video", "this week's trending Facebook Reels topics"),
    ("facebook", "text", "this week's trending Facebook post topics"),
    ("threads", "text", "this week's trending Threads topics"),
]


def _headers() -> tuple[str, dict]:
    key = os.environ.get("KEENABLE_API_KEY", "").strip()
    if key:
        return "https://api.keenable.ai/v1", {"X-API-Key": key}
    return "https://api.keenable.ai/v1", {"X-Keenable-Title": "TrendRadarGlobal"}


def _endpoint(base_headers: dict, kind: str) -> str:
    if "X-API-Key" in base_headers:
        return f"https://api.keenable.ai/v1/{kind}"
    return f"https://api.keenable.ai/v1/{kind}/public"


SKIP_TOPIC = re.compile(
    r"statistic|insight|longest trending|maximum tweet|new trends|popular active|"
    r"fastest growing|sounds,|use on tiktok|use this sound|opens in a new tab|"
    r"videos this week|virality score|weekly pacing|optimal format|est\. reach|"
    r"original audio|post count|best for|updated weekly",
    re.I,
)


def _topics_from_markdown(text: str, platform: str = "") -> list[str]:
    table_topics = []
    seen_table = set()
    for label in re.findall(r"\|\s*\d+\s*\|\s*\[([^\]]+)\]\([^)]+\)", text):
        topic = re.sub(r"[*_`]", "", label).strip()
        key = topic.lower()
        if topic and key not in seen_table and not SKIP_TOPIC.search(topic):
            seen_table.add(key)
            table_topics.append(topic)
        if len(table_topics) >= 20:
            break
    if table_topics and platform in {"threads", "instagram", "facebook", ""}:
        return table_topics

    trend_heads = []
    for label in re.findall(r"Trend:\s*\**\s*([^*\n]+)", text):
        topic = label.split("—")[0].strip(" *")
        if topic and topic.lower() not in {t.lower() for t in trend_heads}:
            trend_heads.append(topic)
    if trend_heads and platform == "instagram":
        return trend_heads[:20]

    hashtags = []
    for tag in re.findall(r"(?<!\w)#([A-Za-z][A-Za-z0-9_]{2,40})", text):
        if tag.lower() not in {h.lower() for h in hashtags}:
            hashtags.append("#" + tag)
    if len(hashtags) >= 5 and platform == "facebook":
        return hashtags[:20]

    if platform == "x" or "twitter.com/search" in text or "x.com/search" in text:
        linked = []
        seen = set()
        for label in re.findall(r"\[([^\]]+)\]\(https?://(?:www\.)?(?:twitter|x)\.com/search\?q=[^)]+\)", text):
            topic = label.strip()
            key = topic.lower()
            if topic and key not in seen and not SKIP_TOPIC.search(topic):
                seen.add(key)
                linked.append(topic)
            if len(linked) >= 20:
                break
        if linked:
            return linked

    topics = []
    seen = set()
    for raw in text.splitlines():
        line = raw.strip()
        heading = re.match(r"^#{2,3}\s*\d+\.\s*(.+)$", line)
        numbered = re.match(r"^\d+\.\s+(.+)$", line)
        if heading:
            line = heading.group(1)
        elif numbered and platform in {"tiktok", "instagram", "facebook", "threads"}:
            line = numbered.group(1)
        elif platform == "tiktok":
            continue
        else:
            continue
        link = re.search(r"\[([^\]]+)\]\([^)]+\)", line)
        if link:
            line = link.group(1)
        line = re.sub(r"^#+\s*", "", line)
        line = re.sub(r"^\d+\.\s*", "", line)
        line = re.sub(r"[*_`]", "", line).strip(" .")
        if len(line) < 2 or len(line) > 80 or SKIP_TOPIC.search(line):
            continue
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        topics.append(line)
        if len(topics) >= 20:
            break
    return topics


def _fetch_pages(urls: list[str]) -> list[dict]:
    _, headers = _headers()
    payload = post_json(
        _endpoint(headers, "fetch"),
        {"urls": urls, "content": {"max_chars": 12000}, "retrieval": {"max_age_hours": 24}},
        headers=headers,
    )
    return payload.get("results") or []


def _search(query: str) -> list[dict]:
    _, headers = _headers()
    payload = post_json(
        _endpoint(headers, "search"),
        {"query": query, "max_results": 3, "snippet_max_length": 500},
        headers=headers,
    )
    return payload.get("results") or []


def collect(mode: str, start: date, end: date) -> list[Record]:
    if mode != "daily":
        return []
    today = end.isoformat()
    records: list[Record] = []
    urls = []
    url_meta = []
    for country in countries():
        if not country.get("trends24"):
            continue
        path = country["trends24"] + "/" if country["trends24"] else ""
        url = f"https://trends24.in/{path}"
        urls.append(url)
        url_meta.append(("x", "text", country["code"], url))
    urls.append("https://trendrole.com/tiktok-trending-sounds")
    url_meta.append(("tiktok", "video", "WW", "https://trendrole.com/tiktok-trending-sounds"))
    extra_pages = [
        ("threads", "text", "https://okdata.online/tools/hot-search/threads"),
        ("instagram", "video", "https://later.com/blog/instagram-reels-trends"),
        ("instagram", "video", "https://virlo.ai/instagram-trends"),
        ("facebook", "text", "https://vidai.help/content_creator/trending/facebook"),
    ]
    for platform, fmt, url in extra_pages:
        urls.append(url)
        url_meta.append((platform, fmt, "WW", url))

    try:
        # Fetch in batches of 10 so the public endpoint stays within its limit.
        fetched = []
        for i in range(0, len(urls), 8):
            fetched.extend(_fetch_pages(urls[i : i + 8]))
    except Exception as exc:
        print(f"  keenable fetch failed: {exc}", flush=True)
        fetched = []

    by_url = {(row.get("url") or "").rstrip("/"): row for row in fetched}
    for platform, fmt, country, url in url_meta:
        content = (by_url.get(url.rstrip("/")) or {}).get("content") or ""
        if not content:
            for fetched_url, row in by_url.items():
                if fetched_url.startswith(url.rstrip("/")) or url.rstrip("/").startswith(fetched_url):
                    content = row.get("content") or ""
                    break
        for rank, topic in enumerate(_topics_from_markdown(content, platform), start=1):
            records.append(
                Record(
                    platform=platform,
                    format=fmt,
                    topic=topic,
                    country=country,
                    date=today,
                    rank=rank,
                    metrics={"via": "keenable_fetch"},
                    source_url=url,
                    source_name=NAME,
                    is_top=rank <= 12,
                )
            )

    for platform, fmt, query in SEARCHES:
        try:
            hits = _search(query)
        except Exception as exc:
            print(f"  keenable search failed for {platform}: {exc}", flush=True)
            continue
        rank = 1
        urls = [hit.get("url") for hit in hits if hit.get("url")]
        pages = {}
        if urls:
            try:
                for row in _fetch_pages(urls[:3]):
                    pages[row.get("url")] = row.get("content") or ""
            except Exception as exc:
                print(f"  keenable page fetch failed for {platform}: {exc}", flush=True)
        for hit in hits:
            source = hit.get("url") or ""
            text = pages.get(source) or hit.get("snippet") or ""
            for topic in _topics_from_markdown(text, platform)[:8]:
                records.append(
                    Record(
                        platform=platform,
                        format=fmt,
                        topic=topic,
                        country="WW",
                        date=today,
                        rank=rank,
                        metrics={"via": "keenable_search", "title": hit.get("title")},
                        source_url=source,
                        source_name=NAME,
                        is_top=rank <= 8,
                    )
                )
                rank += 1
    print(f"  keenable_live records={len(records)}", flush=True)
    return records
