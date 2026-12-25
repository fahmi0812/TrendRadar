# Trend Radar Global

A small dashboard for reviewing social content trends by week, month, and year. Collection lives in Python and SQLite. Each data source is one adapter file that returns the same record shape, so a broken source is fixed in that file only.

## What it stores

Every adapter returns records with:

- platform
- format (`video`, `text`, `carousel`, `photo`)
- topic, hashtag, or sound
- country
- date
- rank
- metrics
- source URL
- `is_top` versus underperformer

Scores are normalized inside each platform, country, and day, relative to that group's median. A topic is labeled `rising`, `peak`, or `declining` from its recent score path. An opportunity is a topic that is strong on one or two platforms and still quiet on the others.

Boards keep about 70% leaders and 30% weaker items from the same list or day, so a review can compare hits with misses.

## Setup

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

Countries and the backfill start date live in `config.json`. Add a country by appending one object to that list.

## Backfill

History starts at 2024-01 and runs through today:

```bash
python -m trendradar backfill
```

This reads one archived trends24 page per month for X, plus weekly snapshots for the latest 16 weeks, archived TikTok Creative Center pages, the Hugging Face TikTok hashtag and sound dump, the CC0 YouTube trending dataset, and monthly Wikimedia pageviews. Raw downloads and HTML snapshots are cached under `data/cache/`. Set `x_snapshot_density` to `week` in `config.json` if you want a weekly X snapshot for the whole history.

The YouTube dataset currently published on Kaggle covers 2025-12-10 through the latest daily file. Earlier YouTube chart history is not in that file.

## Daily job

```bash
python -m trendradar daily
```

The daily job collects live sources: Google Trends RSS, Wikimedia pageviews, Keenable recap pages for X, TikTok, Instagram, Facebook, and Threads, and YouTube `mostPopular` when a key is present. Run it from cron, or keep the simple scheduler open:

```bash
python -m trendradar schedule --hour 6
```

## Dashboard

```bash
python -m trendradar serve --port 8000
```

Open `http://127.0.0.1:8000`. The same files are written to `public/` so the dashboard can be published as a static site. After a collection run, `python -m trendradar export` refreshes `public/data/`. The published host loads the Flask app from `app.py`.

The dashboard has Weekly, Monthly, and Yearly views, filters for platform, format, and country, a topic movement chart, an opportunity panel, and a top-versus-underperformer list.

## Add a source adapter

1. Create `trendradar/adapters/my_source.py`.
2. Set `NAME` and implement `collect(mode, start, end)`.
3. Return a list of `trendradar.records.Record`.
4. Import the module in `trendradar/adapters/__init__.py` and append it to `ADAPTERS`.

`mode` is `backfill` or `daily`. Return an empty list for the mode your source does not cover. If the adapter raises, the pipeline logs the error and continues with the other sources.

```python
from datetime import date
from trendradar.records import Record

NAME = "my_source"

def collect(mode: str, start: date, end: date) -> list[Record]:
    if mode != "daily":
        return []
    return [
        Record(
            platform="threads",
            format="text",
            topic="example",
            country="US",
            date=end.isoformat(),
            rank=1,
            metrics={"note": "replace with real fields"},
            source_url="https://example.com",
            source_name=NAME,
            is_top=True,
        )
    ]
```

## Environment variables

| Name | Required | Purpose |
| --- | --- | --- |
| `KEENABLE_API_KEY` | No | Keenable search and fetch for live recap pages. Without it, the adapter uses Keenable's public endpoints. |
| `YOUTUBE_API_KEY` | No | YouTube Data API `videos.list` with `chart=mostPopular`. The daily job skips YouTube when this is unset. |
| `APIFY_TOKEN` | No | Optional Apify samples. The adapter stays off unless `APIFY_ENABLED=1` as well. |
| `APIFY_ENABLED` | No | Set to `1` to turn the Apify stub on after you add actor ids. |
| `TRENDRADAR_YOUTUBE_ZIP` | No | Path to an already downloaded YouTube dataset zip. |

Keenable Time Machine is not enabled, so `trendradar/adapters/keenable_timemachine.py` is a stub that collects nothing.

Do not scrape logged-in platform pages, and do not use the synthetic Kaggle trend datasets.

## Data notes

- X history comes from Wayback Machine snapshots of trends24.in.
- TikTok hashtag history comes from the Hugging Face dump for 2024-05-23 to 2025-07-09, plus archived Creative Center pages for the surrounding months.
- YouTube history comes from `shebilmsp/youtube-trending-dataset-updated-daily`.
- Google Trends and Wikimedia are topic-interest signals, shown beside the social platforms.
