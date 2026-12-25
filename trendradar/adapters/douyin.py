"""Douyin (抖音) hot list for China. Daily from the free 60s API; Apify is separate."""

from __future__ import annotations

import gzip
import json
import re
import urllib.request
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import quote

from trendradar.http import USER_AGENT, fetch_json, fetch_text
from trendradar.records import Record, parse_count

NAME = "douyin"
HOT_URL = "https://60s.viki.moe/v2/douyin"
# Same public list the 60s API wraps, used only if 60s returns a Cloudflare page.
UPSTREAM_URL = "https://aweme-lq.snssdk.com/aweme/v1/hot/search/list/?aid=1128&version_code=880"
HOT_PAGE = "www.douyin.com/hot"
CDX = (
    "https://web.archive.org/cdx/search/cdx?url={url}&from={start}&to={end}"
    "&output=json&fl=timestamp,statuscode&filter=statuscode:200&collapse=timestamp:8&limit=5"
)


def parse_hot_items(payload) -> list[dict]:
    """Accept the 60s JSON shape or Douyin's word_list and return title/hot_value/cover/link."""
    rows = []
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict) and isinstance(data.get("word_list"), list):
            rows = [
                {
                    "title": item.get("word") or item.get("title") or "",
                    "hot_value": item.get("hot_value"),
                    "cover": ((item.get("word_cover") or {}).get("url_list") or [None])[0],
                    "link": (
                        f"https://www.douyin.com/search/{quote(str(item.get('word') or ''))}"
                        if item.get("word")
                        else item.get("link") or ""
                    ),
                }
                for item in data["word_list"]
                if isinstance(item, dict)
            ]
        elif isinstance(payload.get("word_list"), list):
            return parse_hot_items({"data": payload})
    elif isinstance(payload, list):
        rows = payload
    items = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or row.get("word") or "").strip()
        if not title:
            continue
        hot = parse_count(row.get("hot_value")) or 0
        link = str(row.get("link") or "").strip()
        if not link:
            link = f"https://www.douyin.com/search/{quote(title)}"
        items.append(
            {
                "title": title,
                "hot_value": hot,
                "cover": row.get("cover") or "",
                "link": link,
            }
        )
    return items


def rows_to_records(items: list[dict], observed: str, source_url: str) -> list[Record]:
    total = len(items) or 1
    top_cut = max(1, round(total * 0.70))
    records = []
    for rank, item in enumerate(items, start=1):
        records.append(
            Record(
                platform="douyin",
                format="short_video",
                topic=item["title"],
                country="CN",
                date=observed,
                rank=rank,
                metrics={
                    "hot_value": item.get("hot_value") or 0,
                    "cover": item.get("cover") or "",
                    "title": item["title"],
                },
                source_url=item.get("link") or source_url,
                source_name=NAME,
                is_top=rank <= top_cut,
            )
        )
    return records


def _decode(raw: bytes) -> str:
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", "replace")


def _get(url: str, *, browser: bool = False, timeout: int = 25) -> bytes:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
            if browser
            else USER_AGENT
        ),
        "Accept": "application/json,text/plain,*/*",
        "Accept-Encoding": "gzip",
    }
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_hot_list() -> tuple[list[dict], str]:
    """Prefer 60s.viki.moe; one fallback to the public list it wraps if Cloudflare blocks."""
    try:
        raw = _get(HOT_URL, browser=True)
        text = _decode(raw)
        if text.lstrip().startswith("{") or text.lstrip().startswith("["):
            items = parse_hot_items(json.loads(text))
            if items:
                return items, HOT_URL
        print("  douyin 60s response was not JSON, trying official hot list once", flush=True)
    except Exception as exc:
        print(f"  douyin 60s fetch failed: {exc}", flush=True)
    raw = _get(UPSTREAM_URL, browser=True)
    payload = json.loads(_decode(raw))
    items = parse_hot_items(payload)
    if not items:
        raise RuntimeError("Douyin hot list was empty")
    return items, HOT_URL


class _HotParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.titles: list[str] = []
        self._take = False
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        cls = attrs.get("class", "")
        if tag in {"a", "p", "span", "div"} and any(
            token in cls for token in ("hot", "trend", "word", "title", "sentence")
        ):
            self._take = True
            self._buf = []

    def handle_data(self, data):
        if self._take:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if self._take and tag in {"a", "p", "span", "div"}:
            text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if 2 <= len(text) <= 80 and text not in self.titles:
                self.titles.append(text)
            self._take = False


def parse_hot_html(html: str) -> list[dict]:
    if not html or html[:2] == "\x1f\x8b" or "<html" not in html.lower()[:500] and "word_list" not in html:
        match = re.search(r'"word_list"\s*:\s*(\[.*?\])\s*,\s*"active_time"', html, flags=re.S)
        if match:
            try:
                words = json.loads(match.group(1))
                return parse_hot_items({"data": {"word_list": words}})
            except json.JSONDecodeError:
                pass
    parser = _HotParser()
    try:
        parser.feed(html)
    except Exception:
        return []
    return [{"title": title, "hot_value": 0, "cover": "", "link": ""} for title in parser.titles[:50]]


def collect(mode: str, start: date, end: date) -> list[Record]:
    if mode == "daily":
        items, source = fetch_hot_list()
        print(f"  douyin hot list {len(items)} topics", flush=True)
        return rows_to_records(items, end.isoformat(), source)
    if mode != "backfill":
        return []
    url = CDX.format(url=HOT_PAGE, start=start.strftime("%Y"), end=end.strftime("%Y"))
    try:
        rows = fetch_json(url, cache=False)
    except Exception as exc:
        print(f"  douyin wayback CDX failed: {exc}; skipping history", flush=True)
        return []
    stamps = [row[0] for row in rows[1:] if isinstance(row, list) and row]
    if not stamps:
        print("  douyin backfill: no Wayback snapshots of douyin.com/hot; skipping", flush=True)
        return []
    stamp = stamps[-1]
    snap = f"https://web.archive.org/web/{stamp}id_/https://{HOT_PAGE}"
    try:
        html = fetch_text(snap, cache=False)
    except Exception as exc:
        print(f"  douyin backfill snapshot {stamp} failed: {exc}; skipping", flush=True)
        return []
    items = parse_hot_html(html)
    junk = {"搜索", "登录", "首页", "Douyin", "抖音"}
    items = [item for item in items if item["title"] not in junk]
    if len(items) < 5:
        print(
            f"  douyin backfill: snapshot {stamp} had no usable hot-list rows; skipping history",
            flush=True,
        )
        return []
    observed = datetime.strptime(stamp[:8], "%Y%m%d").date().isoformat()
    print(f"  douyin backfill used snapshot {stamp}: {len(items)} topics", flush=True)
    return rows_to_records(items, observed, snap)
