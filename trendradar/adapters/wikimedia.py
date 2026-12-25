"""Wikimedia top pageviews as a public-interest topic signal."""

from __future__ import annotations

from datetime import date, timedelta

from trendradar.config import countries
from trendradar.http import fetch_json
from trendradar.records import Record

NAME = "wikimedia"
SKIP = {
    "Main_Page",
    "Special:Search",
    "Wikipedia:Featured_pictures",
    "Special:RecentChanges",
    "Special:Watchlist",
    "위키백과:대문",
    "특수:검색",
    "メインページ",
}


def _top(project: str, day: date) -> list[dict]:
    url = (
        "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/"
        f"{project}/all-access/{day:%Y/%m/%d}"
    )
    payload = fetch_json(url)
    articles = payload["items"][0]["articles"]
    cleaned = []
    for article in articles:
        name = article.get("article") or ""
        if name in SKIP or name.startswith("Special:") or name.startswith("Wikipedia:"):
            continue
        if name.startswith("Portal:") or name.startswith("File:"):
            continue
        cleaned.append(article)
        if len(cleaned) >= 20:
            break
    return cleaned


def _month_starts(start: date, end: date) -> list[date]:
    days = []
    cursor = date(start.year, start.month, 15)
    if cursor < start:
        cursor = start
    while cursor <= end:
        days.append(cursor)
        month = cursor.month + 1
        year = cursor.year + (1 if month == 13 else 0)
        month = 1 if month == 13 else month
        cursor = date(year, month, 15)
    return days


def collect(mode: str, start: date, end: date) -> list[Record]:
    if mode == "daily":
        days = [end - timedelta(days=1)]
    else:
        days = _month_starts(start, end)
    records: list[Record] = []
    seen_projects = set()
    for country in countries():
        project = country.get("wiki") or ""
        if not project:
            continue
        # Worldwide and English-speaking countries share en.wikipedia; store once per country
        # code so the country filter still works, but fetch each project/day once.
        for day in days:
            cache_key = (project, day.isoformat())
            try:
                articles = _top(project, day)
            except Exception as exc:
                print(f"  wikimedia {project} {day} failed: {exc}", flush=True)
                continue
            seen_projects.add(cache_key)
            views = [float(row.get("views") or 0) for row in articles]
            median = sorted(views)[len(views) // 2] if views else 0
            for rank, article in enumerate(articles, start=1):
                topic = (article.get("article") or "").replace("_", " ")
                view_count = float(article.get("views") or 0)
                records.append(
                    Record(
                        platform="wikipedia",
                        format="text",
                        topic=topic,
                        country=country["code"],
                        date=day.isoformat(),
                        rank=rank,
                        metrics={"views": view_count, "project": project},
                        source_url=f"https://{project.replace('.wikipedia', '')}.wikipedia.org/wiki/{article.get('article')}",
                        source_name=NAME,
                        is_top=view_count >= median,
                    )
                )
    return records
