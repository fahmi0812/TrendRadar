"""Write the static dashboard files from SQLite."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from pathlib import Path

from trendradar.config import PUBLIC_DIR, countries
from trendradar.records import normalize_topic

TOPICS_PER_SLICE = 20
OPPORTUNITIES_PER_SLICE = 15


def export_dashboard(conn: sqlite3.Connection) -> None:
    data_dir = PUBLIC_DIR / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    periods = [
        dict(row)
        for row in conn.execute(
            """
            SELECT period_type, period_key, topic_key, topic, country, platform, format,
                   ROUND(score, 3) AS score, best_rank, phase, top_count, under_count
            FROM (
                SELECT *,
                       ROW_NUMBER() OVER (
                           PARTITION BY period_type, period_key, country, platform, format
                           ORDER BY score DESC
                       ) AS slice_rank
                FROM topic_periods
            )
            WHERE slice_rank <= ?
            """,
            (TOPICS_PER_SLICE,),
        )
    ]
    opportunities = []
    for row in conn.execute(
        """
        SELECT period_type, period_key, topic_key, topic, country,
               hot_platforms, quiet_platforms, ROUND(score, 3) AS score
        FROM (
            SELECT *,
                   ROW_NUMBER() OVER (
                       PARTITION BY period_type, period_key, country
                       ORDER BY score DESC
                   ) AS slice_rank
            FROM opportunities
        )
        WHERE slice_rank <= ?
        """,
        (OPPORTUNITIES_PER_SLICE,),
    ):
        item = dict(row)
        item["hot_platforms"] = json.loads(item["hot_platforms"])
        item["quiet_platforms"] = json.loads(item["quiet_platforms"])
        opportunities.append(item)

    samples = [
        dict(row)
        for row in conn.execute(
            """
            SELECT platform, format, topic, country, observed_on, rank,
                   is_top, ROUND(norm_score, 3) AS norm_score, source_url, metrics_json
            FROM observations
            WHERE observed_on >= date('now', '-21 day')
            ORDER BY observed_on DESC, is_top DESC, rank ASC
            LIMIT 1500
            """
        )
    ]
    if len(samples) < 200:
        samples = [
            dict(row)
            for row in conn.execute(
                """
                SELECT platform, format, topic, country, observed_on, rank,
                       is_top, ROUND(norm_score, 3) AS norm_score, source_url, metrics_json
                FROM observations
                ORDER BY observed_on DESC, is_top DESC, rank ASC
                LIMIT 1500
                """
            )
        ]
    for sample in samples:
        sample["metrics"] = json.loads(sample.pop("metrics_json") or "{}")
        sample["is_top"] = bool(sample["is_top"])

    coverage = [
        dict(row)
        for row in conn.execute(
            """
            SELECT platform, country, MIN(observed_on) AS first_day,
                   MAX(observed_on) AS last_day, COUNT(*) AS rows
            FROM observations
            GROUP BY platform, country
            ORDER BY platform, country
            """
        )
    ]
    counts = dict(
        conn.execute(
            """
            SELECT
              COUNT(*) AS observations,
              SUM(CASE WHEN is_top = 1 THEN 1 ELSE 0 END) AS tops,
              SUM(CASE WHEN is_top = 0 THEN 1 ELSE 0 END) AS unders
            FROM observations
            """
        ).fetchone()
    )

    payload_meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "countries": countries(),
        "platforms": ["tiktok", "instagram", "facebook", "threads", "x", "youtube", "google", "wikipedia", "douyin"],
        "formats": ["video", "text", "carousel", "photo", "short_video"],
        "counts": counts,
        "coverage": coverage,
        "period_keys": {
            kind: [
                row[0]
                for row in conn.execute(
                    "SELECT DISTINCT period_key FROM topic_periods WHERE period_type = ? ORDER BY period_key",
                    (kind,),
                )
            ]
            for kind in ("week", "month", "year")
        },
    }

    posts = []
    for row in conn.execute(
        """
        SELECT platform, format, topic, country, observed_on, rank,
               is_top, ROUND(norm_score, 3) AS norm_score, source_url, metrics_json
        FROM observations
        WHERE source_name = 'apify'
        ORDER BY topic, platform, is_top DESC, rank ASC
        """
    ):
        item = dict(row)
        metrics = json.loads(item.pop("metrics_json") or "{}")
        item["metrics"] = metrics
        item["is_top"] = bool(item["is_top"])
        item["hook"] = metrics.get("hook") or metrics.get("title") or ""
        item["caption"] = metrics.get("caption") or ""
        item["duration"] = metrics.get("duration")
        item["posted_at"] = metrics.get("posted_at") or ""
        item["author"] = metrics.get("author") or ""
        item["engagement"] = metrics.get("engagement") or 0
        item["baseline"] = metrics.get("baseline") or 0
        item["vs_baseline"] = metrics.get("vs_baseline") or 0
        item["likes"] = metrics.get("likes") or 0
        item["comments"] = metrics.get("comments") or 0
        item["shares"] = metrics.get("shares") or 0
        item["saves"] = metrics.get("saves") or 0
        item["hashtags"] = metrics.get("hashtags") or []
        item["views"] = metrics.get("views") or 0
        item["topic_key"] = normalize_topic(item["topic"])
        posts.append(item)

    payload_meta["post_samples"] = len(posts)
    seed = []
    seen = set()
    for row in conn.execute(
        """
        SELECT topic, MIN(rank) AS rank, platform
        FROM observations
        WHERE source_name != 'apify' AND observed_on >= date('now', '-21 day')
        GROUP BY topic
        ORDER BY CASE WHEN platform = 'douyin' THEN 0 ELSE 1 END, rank ASC, COUNT(*) DESC
        LIMIT 80
        """
    ):
        topic = (row["topic"] or "").strip()
        key = topic.lower().lstrip("#")
        compact = key.replace("_", "").replace(" ", "")
        has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in topic)
        if not key or key in seen:
            continue
        if " " in topic and not has_cjk:
            continue
        if not compact.isalnum() and not has_cjk:
            continue
        seen.add(key)
        seed.append(
            {
                "topic": topic.lstrip("#"),
                "rank": row["rank"] or 1,
                "platform": row["platform"] or "tiktok",
            }
        )
        if len(seed) >= 12:
            break
    if seed:
        _write(Path(__file__).with_name("apify_topics.json"), seed)
    _write(data_dir / "meta.json", payload_meta)
    _write(data_dir / "periods.json", periods)
    _write(data_dir / "opportunities.json", opportunities)
    _write(data_dir / "samples.json", samples)
    _write(data_dir / "posts.json", posts)
    print(
        f"exported periods={len(periods)} opportunities={len(opportunities)} "
        f"samples={len(samples)} posts={len(posts)}",
        flush=True,
    )


def _write(path, payload) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
