"""Daily Google Trends RSS. History is not available from this feed."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date

from trendradar.config import countries
from trendradar.http import fetch_text
from trendradar.records import Record, parse_count

NAME = "google_trends"
NS = {"ht": "https://trends.google.com/trending/rss"}


def collect(mode: str, start: date, end: date) -> list[Record]:
    if mode != "daily":
        return []
    records: list[Record] = []
    today = end.isoformat()
    for country in countries():
        geo = country.get("google") or ""
        if country["code"] != "WW" and not geo:
            continue
        url = "https://trends.google.com/trending/rss"
        if geo:
            url += f"?geo={geo}"
        try:
            xml_text = fetch_text(url, cache=False)
        except Exception as exc:
            print(f"  google_trends {country['code']} failed: {exc}", flush=True)
            continue
        root = ET.fromstring(xml_text)
        items = root.findall("./channel/item")
        for rank, item in enumerate(items, start=1):
            title = (item.findtext("title") or "").strip()
            traffic = item.findtext("ht:approx_traffic", default="", namespaces=NS)
            records.append(
                Record(
                    platform="google",
                    format="text",
                    topic=title,
                    country=country["code"],
                    date=today,
                    rank=rank,
                    metrics={"approx_traffic": parse_count(traffic), "traffic_label": traffic},
                    source_url=url,
                    source_name=NAME,
                    is_top=rank <= 10,
                )
            )
    return records
