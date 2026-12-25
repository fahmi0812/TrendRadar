"""Normalize scores, label trend phases, and find cross-platform gaps."""

from __future__ import annotations

import json
import math
import sqlite3
from collections import defaultdict
from datetime import date
from statistics import median

SOCIAL = ("tiktok", "instagram", "facebook", "threads", "x", "youtube", "douyin")


def raw_score(rank, metrics: dict) -> float:
    rank_part = 1.0 / max(int(rank or 50), 1)
    metric = 0.0
    for key in ("views", "video_views", "tweets", "approx_traffic", "publish_count", "likes", "engagement", "hot_value"):
        value = metrics.get(key)
        if isinstance(value, (int, float)) and value > 0:
            metric = float(value)
            break
    return rank_part * 10 + math.log1p(metric)


def rescore(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        "SELECT id, platform, country, observed_on, rank, metrics_json FROM observations"
    ).fetchall()
    groups: dict[tuple, list] = defaultdict(list)
    parsed = []
    for row in rows:
        metrics = json.loads(row["metrics_json"] or "{}")
        score = raw_score(row["rank"], metrics)
        parsed.append((row["id"], score))
        groups[(row["platform"], row["country"], row["observed_on"])].append(score)

    medians = {key: median(values) for key, values in groups.items() if values}
    updates = []
    id_to_group = {
        row["id"]: (row["platform"], row["country"], row["observed_on"]) for row in rows
    }
    for obs_id, score in parsed:
        mid = medians.get(id_to_group[obs_id]) or 0
        norm = (score / mid) if mid else score
        updates.append((score, norm, obs_id))
    conn.executemany(
        "UPDATE observations SET raw_score = ?, norm_score = ? WHERE id = ?",
        updates,
    )
    conn.commit()


def period_key(day: str, period_type: str) -> str:
    value = date.fromisoformat(day)
    if period_type == "week":
        year, week, _ = value.isocalendar()
        return f"{year}-W{week:02d}"
    if period_type == "month":
        return value.strftime("%Y-%m")
    return value.strftime("%Y")


def phase_for(series: list[float]) -> str:
    if len(series) == 1:
        return "rising"
    current = series[-1]
    previous = series[-2]
    peak = max(series)
    if current >= peak * 0.95 and current >= previous:
        return "peak"
    if current >= previous * 1.08:
        return "rising"
    if current <= previous * 0.92:
        return "declining"
    if current >= peak * 0.9:
        return "peak"
    return "declining" if current < previous else "rising"


def rebuild_periods(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM topic_periods")
    conn.execute("DELETE FROM opportunities")
    rows = conn.execute(
        """
        SELECT platform, format, topic, topic_key, country, observed_on,
               rank, norm_score, is_top
        FROM observations
        """
    ).fetchall()

    buckets: dict[tuple, list] = defaultdict(list)
    for row in rows:
        for period_type in ("week", "month", "year"):
            key = (
                period_type,
                period_key(row["observed_on"], period_type),
                row["topic_key"],
                row["country"],
                row["platform"],
                row["format"],
            )
            buckets[key].append(row)

    # Score history per topic/platform/country/format, oldest period first.
    history: dict[tuple, list] = defaultdict(list)
    prepared = []
    for key, items in buckets.items():
        scores = [float(item["norm_score"] or 0) for item in items]
        top_count = sum(1 for item in items if item["is_top"])
        under_count = len(items) - top_count
        ranks = [item["rank"] for item in items if item["rank"] is not None]
        topic = items[-1]["topic"]
        score = sum(scores) / len(scores)
        prepared.append((key, topic, score, min(ranks) if ranks else None, top_count, under_count))
        history[key[2:]].append((key[0], key[1], score))

    inserts = []
    for key, topic, score, best_rank, top_count, under_count in prepared:
        period_type, pkey = key[0], key[1]
        series = [
            value
            for kind, stamp, value in sorted(history[key[2:]], key=lambda item: item[1])
            if kind == period_type and stamp <= pkey
        ]
        inserts.append(
            (
                period_type,
                pkey,
                key[2],
                topic,
                key[3],
                key[4],
                key[5],
                score,
                best_rank,
                phase_for(series),
                top_count,
                under_count,
            )
        )
    conn.executemany(
        """
        INSERT INTO topic_periods (
            period_type, period_key, topic_key, topic, country, platform, format,
            score, best_rank, phase, top_count, under_count
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        inserts,
    )
    _rebuild_opportunities(conn)
    conn.commit()


def _rebuild_opportunities(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        """
        SELECT period_type, period_key, topic_key, topic, country, platform, score
        FROM topic_periods
        WHERE platform IN ('tiktok', 'instagram', 'facebook', 'threads', 'x', 'youtube', 'douyin')
        """
    ).fetchall()
    grouped: dict[tuple, dict] = defaultdict(lambda: {"topic": "", "scores": {}})
    for row in rows:
        key = (row["period_type"], row["period_key"], row["topic_key"], row["country"])
        grouped[key]["topic"] = row["topic"]
        prev = grouped[key]["scores"].get(row["platform"], 0)
        grouped[key]["scores"][row["platform"]] = max(prev, float(row["score"] or 0))

    inserts = []
    for (period_type, pkey, topic_key, country), payload in grouped.items():
        scores = payload["scores"]
        hot = sorted(platform for platform, score in scores.items() if score >= 1.15)
        quiet = [platform for platform in SOCIAL if scores.get(platform, 0) < 0.85]
        if 1 <= len(hot) <= 2 and len(quiet) >= 2:
            inserts.append(
                (
                    period_type,
                    pkey,
                    topic_key,
                    payload["topic"],
                    country,
                    json.dumps(hot),
                    json.dumps(quiet),
                    max(scores[platform] for platform in hot),
                )
            )
    conn.executemany(
        """
        INSERT INTO opportunities (
            period_type, period_key, topic_key, topic, country,
            hot_platforms, quiet_platforms, score
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        inserts,
    )


def rebalance_sample(conn: sqlite3.Connection, under_share: float = 0.30) -> None:
    """Keep about 70% leaders and 30% underperformers inside each platform, country, and month."""
    groups = conn.execute(
        """
        SELECT platform, country, substr(observed_on, 1, 7) AS month
        FROM observations
        GROUP BY platform, country, month
        """
    ).fetchall()
    for group in groups:
        rows = conn.execute(
            """
            SELECT id, is_top, norm_score
            FROM observations
            WHERE platform = ? AND country = ? AND substr(observed_on, 1, 7) = ?
              AND source_name != 'apify'
            """,
            (group["platform"], group["country"], group["month"]),
        ).fetchall()
        tops = [row for row in rows if row["is_top"]]
        unders = [row for row in rows if not row["is_top"]]
        if not tops or not unders:
            continue
        allowed = max(1, round(len(tops) * under_share / (1 - under_share)))
        if len(unders) <= allowed:
            continue
        unders.sort(key=lambda row: float(row["norm_score"] or 0))
        drop_ids = [row["id"] for row in unders[allowed:]]
        conn.executemany("DELETE FROM observations WHERE id = ?", [(obs_id,) for obs_id in drop_ids])
    conn.commit()


def sample_balance(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        """
        SELECT
          SUM(CASE WHEN is_top = 1 THEN 1 ELSE 0 END) AS tops,
          SUM(CASE WHEN is_top = 0 THEN 1 ELSE 0 END) AS unders,
          COUNT(*) AS total
        FROM observations
        """
    ).fetchone()
    total = row["total"] or 0
    return {
        "top": row["tops"] or 0,
        "under": row["unders"] or 0,
        "total": total,
        "under_share": round((row["unders"] or 0) / total, 3) if total else 0,
    }
