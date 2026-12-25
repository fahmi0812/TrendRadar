"""X/Twitter trends from archived trends24.in pages."""

from __future__ import annotations

import re
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import unquote

from trendradar.config import countries, load_config
from trendradar.http import fetch_json, fetch_text
from trendradar.records import Record, parse_count

NAME = "wayback_x"
CDX = (
    "https://web.archive.org/cdx/search/cdx?url={url}&from={start}&to={end}"
    "&output=json&fl=timestamp&collapse=timestamp:6"
)


class _TrendParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cards: list[dict] = []
        self._card = None
        self._in_time = False
        self._in_link = False
        self._in_count = False
        self._href = ""
        self._text = []
        self._count = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "")
        if tag == "div" and "trend-card" in classes.split():
            self._card = {"time": "", "items": []}
        elif self._card is not None and tag == "h5" and "trend-card__time" in classes:
            self._in_time = True
            self._text = []
        elif self._card is not None and tag == "a" and "twitter.com/search" in attrs.get("href", ""):
            self._in_link = True
            self._href = attrs.get("href", "")
            self._text = []
        elif self._card is not None and tag == "span" and "tweet-count" in classes:
            self._in_count = True
            self._count = []

    def handle_endtag(self, tag):
        if self._in_time and tag == "h5":
            self._card["time"] = "".join(self._text).strip()
            self._in_time = False
        elif self._in_link and tag == "a":
            topic = "".join(self._text).strip()
            if topic:
                self._card["items"].append({"topic": topic, "href": self._href, "tweets": None})
            self._in_link = False
        elif self._in_count and tag == "span":
            if self._card and self._card["items"]:
                self._card["items"][-1]["tweets"] = parse_count("".join(self._count))
            self._in_count = False
        elif tag == "div" and self._card is not None and not self._in_link:
            # Cards close on the outer div; nested divs are rare on this page.
            if self._card["items"]:
                self.cards.append(self._card)
            self._card = None

    def handle_data(self, data):
        if self._in_time or self._in_link:
            self._text.append(data)
        elif self._in_count:
            self._count.append(data)


def parse_trends24(html: str) -> list[dict]:
    """Read the newest trend card. Fall back to unique search links."""
    card = re.search(r'<ol class=trend-card__list>(.*?)</ol>', html, flags=re.S)
    block = card.group(1) if card else html
    items = []
    seen = set()
    pattern = re.compile(
        r'<a href="(https?://(?:www\.)?(?:twitter|x)\.com/search\?q=[^"]+)"[^>]*>([^<]+)</a>'
        r'(?:<br>)?(?:<span class=tweet-count([^>]*)>([^<]*)</span>)?',
        flags=re.I,
    )
    for href, label, count_attrs, count_text in pattern.findall(block):
        topic = label.strip()
        key = topic.lower()
        if not topic or key in seen:
            continue
        seen.add(key)
        data_count = re.search(r'data-count="?([0-9]+)"?', count_attrs or "")
        tweets = float(data_count.group(1)) if data_count else parse_count(count_text)
        items.append({"topic": topic, "href": href, "tweets": tweets})
        if card and len(items) >= 50:
            break
    return items


def _page_url(trends24_path: str) -> str:
    if trends24_path:
        return f"trends24.in/{trends24_path}/"
    return "trends24.in/"


def _pick_timestamps(stamps: list[str], density: str) -> list[str]:
    if density == "month":
        return stamps
    chosen = []
    seen = set()
    for stamp in stamps:
        day = datetime.strptime(stamp[:8], "%Y%m%d").date()
        key = day.isocalendar()[:2]
        if key not in seen:
            seen.add(key)
            chosen.append(stamp)
    return chosen


def _cdx_timestamps(page: str, start: date, end: date) -> list[str]:
    url = CDX.format(url=page, start=start.strftime("%Y"), end=end.strftime("%Y"))
    rows = fetch_json(url)
    stamps = [row[0] for row in rows[1:]]
    return [stamp for stamp in stamps if start.strftime("%Y%m%d") <= stamp[:8] <= end.strftime("%Y%m%d")]


def collect(mode: str, start: date, end: date) -> list[Record]:
    if mode != "backfill":
        return []
    density = load_config().get("x_snapshot_density", "week")
    # Monthly CDX is enough to discover snapshots; weekly picks one stamp per week
    # from a denser listing when density is week.
    records: list[Record] = []
    for country in countries():
        if not country.get("trends24"):
            continue
        page = _page_url(country["trends24"])
        stamps = _cdx_timestamps(page, start, end)
        recent_weeks = int(load_config().get("x_recent_weekly_weeks") or 0)
        if density == "week" or recent_weeks:
            recent_start = end.fromordinal(max(start.toordinal(), end.toordinal() - recent_weeks * 7))
            cdx = (
                "https://web.archive.org/cdx/search/cdx?url={url}&from={start}&to={end}"
                "&output=json&fl=timestamp&collapse=timestamp:8"
            ).format(url=page, start=recent_start.strftime("%Y%m%d"), end=end.strftime("%Y%m%d"))
            rows = fetch_json(cdx)
            weekly = _pick_timestamps([row[0] for row in rows[1:]], "week")
            stamps = sorted(set(stamps) | set(weekly))
        print(f"  wayback_x {country['code']}: {len(stamps)} snapshots", flush=True)
        for stamp in stamps:
            snap = f"https://web.archive.org/web/{stamp}id_/https://{page}"
            try:
                html = fetch_text(snap)
            except Exception:
                snap = f"https://web.archive.org/web/{stamp}/https://{page}"
                try:
                    html = fetch_text(snap)
                except Exception as exc:
                    print(f"  skip {snap}: {exc}", flush=True)
                    continue
            items = parse_trends24(html)[:25]
            observed = datetime.strptime(stamp[:8], "%Y%m%d").date().isoformat()
            counts = [item["tweets"] for item in items if item.get("tweets")]
            median = sorted(counts)[len(counts) // 2] if counts else None
            for rank, item in enumerate(items, start=1):
                tweets = item.get("tweets")
                is_top = rank <= 15 and (median is None or tweets is None or tweets >= median)
                query = unquote(item["href"].split("q=", 1)[-1])
                records.append(
                    Record(
                        platform="x",
                        format="text",
                        topic=item["topic"],
                        country=country["code"],
                        date=observed,
                        rank=rank,
                        metrics={"tweets": tweets, "query": query},
                        source_url=snap,
                        source_name=NAME,
                        is_top=is_top,
                    )
                )
    return records
