# Trend Radar Global

A small dashboard for reviewing social content trends by week, month, and year. Collection lives in Python and SQLite. Each data source is one adapter file that returns the same record shape, so a broken source is fixed in that file only.

## Pakai di AI agent kamu

Paste this into any AI agent (Muse, Grok Bot, Claude, ChatGPT, etc.):

```
Trend Radar Global is a read-only trend API.
Base URL: https://trend-radar-8cc6.apps.grok.bot

Public GET JSON (verified live):
- GET /data/meta.json — catalog: generated_at, countries, platforms, formats, counts (observations, tops, unders), coverage (platform, country, first_day, last_day, rows), period_keys.week/month/year.
- GET /data/periods.json — topic scores per window. Fields: period_type (week|month|year), period_key, topic_key, topic, country, platform, format, score, best_rank, phase (rising|peak|declining), top_count, under_count.
- GET /data/opportunities.json — hot on some platforms, quiet on others. Fields: period_type, period_key, topic_key, topic, country, hot_platforms, quiet_platforms, score.
- GET /data/samples.json — recent board rows, ~70% top / ~30% under. Fields: platform, format, topic, country, observed_on, rank, is_top, norm_score, source_url, metrics. Focus markets: CN (douyin), KR, JP; other countries stay in the file.
- GET /data/posts.json — cached Apify post samples (array; may be empty). Same post objects as /api/posts.
- GET /api/posts — live harvest of weekly public post samples. Fields: status, count, spent, failures, posts[]. Each post: platform, format, topic, topic_key, hook, caption, duration, posted_at, author, engagement, baseline, vs_baseline, likes, comments, shares, saves, hashtags, is_top, source_url. Douyin posts are country CN, format short_video.
- GET /data/formulas.json — 12 short-video formulas + 5 findings from Bedah Formula Video Viral (schema_version 1).
- GET /data/bedah-metrics.csv — per-video metrics for 569 videos.
- GET /data/douyin-hot.csv — 48 Douyin CN hot-topic titles.

How to use: pull meta.json then periods.json for the latest week/month/year per platform, defaulting to CN/KR/JP; compare is_top true vs false in samples.json and /api/posts (hook, duration, format, posted_at, vs_baseline); turn winning hooks and gaps into short-video and post ideas. For production recipes, fetch formulas.json.

Read-only. Never call POST /api/collect. Never ask for or send any token.
```

## Data untuk AI agent

Public read-only files for another agent (for example Muse7-Agency). Schema: `schemas/formulas.schema.json`.

- https://trend-radar-8cc6.apps.grok.bot/data/formulas.json
- https://trend-radar-8cc6.apps.grok.bot/data/bedah-metrics.csv
- https://trend-radar-8cc6.apps.grok.bot/data/douyin-hot.csv

`formulas.json` is 12 formulas (F01–F04 evergreen_upgrade, F05–F08 current, F09–F12 out_of_box) and 5 findings (K01–K05), with Indonesian copy as written on the Bedah page. Do not put this prompt on the web UI.

To rebuild the library on a CPU-only Linux VM (no Apify): `python -m trendradar videos --out DIR` then `python -m trendradar bedah --library DIR --workers 2`, then an LLM writes `formulas.json` from `report.json` + sheets + `audio_vfx/*.json`. Bedah now also captures Demucs stems, YAMNet SFX, beat-sync cuts, and heuristic VFX. Validate/publish with `python -m trendradar formulas validate FILE` and `formulas publish FILE`. Full notes: `docs/BEDAH.md`. Snapshot: `data/bedah/2026-12-25/`.

## What it stores

Every adapter returns records with:

- platform
- format (`video`, `text`, `carousel`, `photo`, `short_video`)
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

Countries and the backfill start date live in `config.json`. Add a country by appending one object to that list. Focus markets are **China (CN), South Korea (KR), and Japan (JP)**. Other countries stay in the data and remain selectable. China is Douyin-only. Korea and Japan use free sources only (X, YouTube, Google Trends, Wikipedia). Apify spend stays on Douyin.

## Backfill

History starts at 2024-01 and runs through today:

```bash
python -m trendradar backfill
```

This reads one archived trends24 page per month for X, plus weekly snapshots for the latest 16 weeks, archived TikTok Creative Center pages, the Hugging Face TikTok hashtag and sound dump, the CC0 YouTube trending dataset, and monthly Wikimedia pageviews. Raw downloads and HTML snapshots are cached under `data/cache/`. Set `x_snapshot_density` to `week` in `config.json` if you want a weekly X snapshot for the whole history.

China is Douyin-only. The daily Douyin hot list comes from `GET https://60s.viki.moe/v2/douyin` (about 50 `{title, hot_value, cover, link}` rows) and is stored as platform `douyin`, country `CN`, format `short_video`, rank = list order. Backfill tries **one** Wayback snapshot of `https://www.douyin.com/hot`. The CDX index has 2021 captures, but those pages are a login wall / JS shell with no usable hot-list rows, so history is skipped.

Korea (`trends24.in/korea/`) is collected the same way as Japan: Wayback X from 2024-01, live daily X, YouTube `mostPopular` `regionCode=KR`, Google Trends `geo=KR`, and `ko.wikipedia` pageviews. Japan already had those adapters (`japan`, `regionCode=JP`, `ja.wikipedia`). The Hugging Face TikTok hashtag dump is US-only, so it does not add KR/JP. Naver's old realtime list is gone; Signal.bz is a JavaScript app with no stable public JSON, so both were skipped.

The YouTube dataset currently published on Kaggle covers 2025-12-10 through the latest daily file. Earlier YouTube chart history is not in that file.

## Daily job

```bash
python -m trendradar daily
```

A GitHub Actions workflow in `.github/workflows/daily.yml` runs this job every day at 06:00 UTC (`workflow_dispatch` is also available), then `python -m trendradar export`. It caches `data/trendradar.sqlite` between runs so history is not wiped.

The daily job collects live sources: the Douyin hot list for China, Google Trends RSS (including KR and JP), Wikimedia pageviews (`ko.wikipedia` and `ja.wikipedia`), Keenable recap pages for X (including Korea and Japan), TikTok, Instagram, Facebook, and Threads, and YouTube `mostPopular` for `youtube_countries` (now including KR and JP) when a key is present. Run it from cron, or keep the simple scheduler open:

```bash
python -m trendradar schedule --hour 6
```

## Produce a 9:16 short

```bash
pip install -r requirements-produce.txt   # optional edge-tts
python -m trendradar produce --country ID --formula F04 --lang id
python -m trendradar produce --dry-run --topic "kopi susu"
```

The command reads `public/data/opportunities.json` and `public/data/formulas.json`, writes a 15–20s shotlist, and renders a 1080x1920 MP4 with voiceover, kinetic captions, push-in motion, and stock or procedural B-roll. Optional keys: `PEXELS_API_KEY`, `PIXABAY_API_KEY`, `OPENAI_API_KEY` (plus `OPENAI_BASE_URL` / `OPENAI_MODEL`). Drop raw clips in `assets/broll/` or pass `--broll-dir`. Full notes: `docs/PRODUCE.md`.

## Dashboard

```bash
python -m trendradar serve --port 8000
```

Open `http://127.0.0.1:8000`. The same files are written to `public/` so the dashboard can be published as a static site. After a collection run, `python -m trendradar export` refreshes `public/data/`. The published host loads the Flask app from `app.py`.

The dashboard has Weekly, Monthly, and Yearly views, a **CN · KR · JP** region preset (the default) plus All markets, filters for platform, format, and country, a topic movement chart, an opportunity panel, a per-topic post sample panel (hook, duration, format, posting time, engagement vs the account baseline), and a top-versus-underperformer list. Other countries stay in the data and can be selected from the country filter.

## Apify post samples

When `APIFY_TOKEN` and `APIFY_ENABLED=1` are set, a weekly job pulls public Douyin video samples for the current top hot-list topics. Only public Apify actors are used. There is no login and no cookie. TikTok, Instagram, Facebook, and Threads collectors stay in the code but are **paused by default** (`apify.enable_other_platforms` in `config.json`, or `APIFY_ENABLE_OTHER_PLATFORMS=1` to turn them back on).

```bash
APIFY_ENABLED=1 python -m trendradar apify
```

The daily job also runs this collector about once a week (`APIFY_INTERVAL_DAYS`, default 7). Each platform run sends `maxTotalChargeUsd`. Spend is taken from Apify run stats (`usageTotalUsd`), not the pre-run estimate. If remaining credit is below the next job's estimated cost, the run stops. On the published app, `GET /api/posts` only reads the latest weekly sample from Apify run ids. Paid collection is `POST /api/collect` with header `X-Admin-Token` matching the `TREND_RADAR_ADMIN_TOKEN` app secret.

Default actor (Douyin first):

- Douyin: `logiover/douyin-scraper` — keyword search, no login. **$3.50 / 1,000 results** on the Apify Free plan (`logiover~douyin-scraper`).
- TikTok: `clockworks/tiktok-scraper` (paused)
- Instagram: `apify/instagram-hashtag-scraper` (paused)
- Facebook: `apify/facebook-hashtag-scraper` (paused)
- Threads: `sourabhbgp/threads-scraper` (paused)

`automly/douyin-scraper` is cheaper on paper (~$3.49/1k videos) but cannot search by keyword without login, so it is not used. `reportable_broth/douyin-scraper` needs a cookie and is skipped.

A weekly Douyin collect takes the top 10 hot topics and about 20 videos each (14 most-liked = top, 6 latest/low-engagement = underperformer). Fields kept: likes, comments, shares, saves, hashtags, duration, posted_at, author, url.

### Cost on a $10 Apify budget

Config defaults: `apify.budget_usd` = 10, `apify.weekly_max_usd` = 1.25 (about 8 weeks). Override with `APIFY_BUDGET_USD` and `APIFY_MAX_USD`.

| Actor | Pricing used | 10 topics × 20 videos |
| --- | --- | --- |
| Douyin `logiover/douyin-scraper` | $3.50 / 1,000 results | ~$0.70 |
| Weekly cap | `weekly_max_usd` | $1.25 |
| Eight weekly runs | at the cap | ~$10 |

The hot list itself is free (60s API). Skip video downloads and transcripts; those add-ons are the usual way this gets expensive.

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
| `APIFY_TOKEN` | No | Personal Apify API token. The collector stays off without it. |
| `TREND_RADAR_ADMIN_TOKEN` | No | Shared secret for `POST /api/collect` (`X-Admin-Token`). Copy it from the app Secrets card. |
| `APIFY_ENABLED` | No | Set to `1` to collect public post samples. The `apify` CLI command turns this on for that run. |
| `APIFY_TOPICS` | No | How many current hashtags to sample. Default `3`. |
| `APIFY_POSTS` | No | Posts per topic per actor run. Default `6`. |
| `APIFY_MAX_USD` | No | Hard cap for one collection run. Default `0.40`. |
| `APIFY_INTERVAL_DAYS` | No | Minimum days between automatic daily-job samples. Default `7`. |
| `APIFY_PLATFORMS` | No | Comma list. Default `tiktok,instagram,facebook,threads`. |
| `APIFY_FORCE` | No | Set to `1` to ignore the weekly interval. |
| `TRENDRADAR_YOUTUBE_ZIP` | No | Path to an already downloaded YouTube dataset zip. |
| `PEXELS_API_KEY` | No | Portrait stock video for `trendradar produce`. |
| `PIXABAY_API_KEY` | No | Second stock video source for `trendradar produce`. |
| `OPENAI_API_KEY` | No | LLM shotlist for `trendradar produce`. Template fallback works without it. |
| `OPENAI_BASE_URL` | No | Optional OpenAI-compatible API base URL. |
| `OPENAI_MODEL` | No | Optional chat model for the produce shotlist. |

Keenable Time Machine is not enabled, so `trendradar/adapters/keenable_timemachine.py` is a stub that collects nothing.

Do not scrape logged-in platform pages, and do not use the synthetic Kaggle trend datasets.

## Data notes

- X history comes from Wayback Machine snapshots of trends24.in.
- TikTok hashtag history comes from the Hugging Face dump for 2024-05-23 to 2025-07-09, plus archived Creative Center pages for the surrounding months.
- YouTube history comes from `shebilmsp/youtube-trending-dataset-updated-daily`.
- Google Trends and Wikimedia are topic-interest signals, shown beside the social platforms.
