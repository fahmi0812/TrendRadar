"""Public post samples via Apify. Off unless APIFY_TOKEN is set and APIFY_ENABLED=1."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import median

from trendradar.config import DB_PATH, PUBLIC_DIR, apify_config
from trendradar.http import USER_AGENT
from trendradar.records import Record, normalize_topic, parse_count

NAME = "apify"

ACTORS = {
    "tiktok": "clockworks~tiktok-scraper",
    "instagram": "apify~instagram-hashtag-scraper",
    "facebook": "apify~facebook-hashtag-scraper",
    "threads": "sourabhbgp~threads-scraper",
    "douyin": "logiover~douyin-scraper",
}

# Free-plan pay-per-event estimates used to cap a run before it starts.
COST = {
    "tiktok": {"start": 0.006, "item": 0.0037},
    "instagram": {"start": 0.0, "item": 0.0026},
    "facebook": {"start": 0.0, "item": 0.005},
    "threads": {"start": 0.0, "item": 0.002},
    "douyin": {"start": 0.0, "item": 0.0035},
}

HASHTAG = re.compile(r"^[A-Za-z][A-Za-z0-9_]{1,40}$")
TOKEN_OK = re.compile(r"[A-Za-z][A-Za-z0-9_]{2,40}")
CJK = re.compile(r"[\u4e00-\u9fff]")
PACKAGE_TOPICS = Path(__file__).with_name("apify_topics.json")
FALLBACK_TOPICS = [
    {"topic": "christmas", "rank": 1, "platform": "tiktok"},
    {"topic": "HolidayMagic", "rank": 2, "platform": "instagram"},
    {"topic": "whatsapp", "rank": 3, "platform": "threads"},
]


class QuotaStop(RuntimeError):
    """Apify credit or the local run budget is gone."""


class Budget:
    def __init__(self, max_usd: float):
        self.max_usd = max_usd
        self.spent = 0.0
        self.stopped = False
        self.reason = ""

    def can(self, estimate: float) -> bool:
        if self.stopped:
            return False
        return self.spent + estimate <= self.max_usd + 1e-9

    def charge(self, amount: float) -> None:
        self.spent += max(0.0, amount)

    def stop(self, reason: str) -> None:
        self.stopped = True
        self.reason = reason
        print(f"  apify stopping: {reason} (spent ~${self.spent:.3f})", flush=True)


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


def _run_settings() -> dict:
    cfg = apify_config()
    enable_other = cfg["enable_other_platforms"] or _env("APIFY_ENABLE_OTHER_PLATFORMS") == "1"
    if _env("APIFY_PLATFORMS"):
        platforms = [name.strip() for name in _env("APIFY_PLATFORMS").split(",") if name.strip()]
    elif enable_other:
        platforms = ["douyin", "tiktok", "instagram", "facebook", "threads"]
    else:
        platforms = list(cfg["platforms"] or ["douyin"])
    if not enable_other and not _env("APIFY_PLATFORMS"):
        platforms = [name for name in platforms if name == "douyin"] or ["douyin"]
    return {
        "platforms": platforms,
        "posts": max(3, _env_int("APIFY_POSTS", cfg["posts"])),
        "topics": max(1, _env_int("APIFY_TOPICS", cfg["topics"])),
        "weekly_max_usd": _env_float("APIFY_MAX_USD", cfg["weekly_max_usd"]),
        "budget_usd": _env_float("APIFY_BUDGET_USD", cfg["budget_usd"]),
        "enable_other": enable_other,
    }


def _num(*values) -> float:
    for value in values:
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) and value >= 0:
            return float(value)
        parsed = parse_count(value)
        if parsed and parsed >= 0:
            return parsed
    return 0.0


def _nested(row: dict, *path):
    current = row
    for key in path:
        if isinstance(current, dict):
            current = current.get(key)
        else:
            return None
    return current


def hashtag_from_topic(topic: str) -> str | None:
    text = (topic or "").strip().lstrip("#")
    if " " in text:
        return None
    compact = re.sub(r"[^A-Za-z0-9_]", "", text)
    if HASHTAG.fullmatch(compact):
        return compact
    return None


def keyword_from_topic(topic: str) -> str | None:
    text = re.sub(r"[#]+", " ", topic or "").strip()
    text = re.sub(r"\s+", " ", text)
    if 2 <= len(text) <= 80 and (TOKEN_OK.search(text) or CJK.search(text)):
        return text
    return None


def hook_from_caption(caption: str) -> str:
    lines = [line.strip() for line in (caption or "").splitlines() if line.strip()]
    for line in lines:
        cleaned = re.sub(r"\s+", " ", line)
        if cleaned.startswith("#") and " " not in cleaned:
            continue
        return cleaned[:140]
    return (caption or "").strip()[:140]


def _format_from_ig(row: dict) -> str:
    kind = str(row.get("type") or row.get("productType") or "").lower()
    if kind in {"sidecar", "carousel", "album"} or row.get("childPosts"):
        return "carousel"
    if kind in {"video", "clips", "reel", "reels"} or row.get("videoUrl") or row.get("videoDuration"):
        return "video"
    if kind in {"image", "photo", "graphimage"}:
        return "photo"
    return "photo"


def parse_douyin_item(row: dict, topic: str) -> dict | None:
    kind = str(row.get("type") or row.get("mediaType") or "video").lower()
    if kind in {"comment", "profile", "user", "trending", "summary"}:
        return None
    if row.get("outcome") and not (row.get("awemeId") or row.get("url")):
        return None
    caption = row.get("desc") or row.get("text") or row.get("title") or ""
    title = row.get("title") or ""
    author = row.get("authorNickname") or row.get("authorUniqueId") or row.get("author") or ""
    likes = _num(row.get("diggCount"), row.get("likes"), row.get("likeCount"))
    comments = _num(row.get("commentCount"), row.get("comments"))
    shares = _num(row.get("shareCount"), row.get("shares"))
    saves = _num(row.get("collectCount"), row.get("saves"), row.get("favoriteCount"))
    views = _num(row.get("playCount"), row.get("views"))
    duration = _num(row.get("durationSec"), row.get("duration"), row.get("videoDuration"))
    if duration > 180:
        return None
    posted = row.get("createTime") or row.get("createdAt") or ""
    url = row.get("url") or row.get("shareUrl") or ""
    hashtags = row.get("hashtags") or []
    if isinstance(hashtags, str):
        hashtags = [part for part in re.split(r"[#\s]+", hashtags) if part]
    elif isinstance(hashtags, list):
        hashtags = [str(item.get("name") if isinstance(item, dict) else item).lstrip("#") for item in hashtags if item]
    else:
        hashtags = []
    if not url and not caption:
        return None
    followers = _num(row.get("authorFollowers"), row.get("followers"))
    hearts = _num(row.get("authorTotalLikes"))
    videos = _num(row.get("authorVideoCount"), 1) or 1
    baseline = hearts / videos if hearts else max(followers * 0.02, 1.0) if followers else None
    engagement = likes + comments * 2 + shares + saves
    matched = row.get("keyword") or topic
    return {
        "platform": "douyin",
        "format": "short_video",
        "topic": matched or topic,
        "country": "CN",
        "caption": caption,
        "hook": hook_from_caption(title or caption),
        "duration": duration or None,
        "posted_at": posted,
        "author": str(author).lstrip("@"),
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "saves": saves,
        "hashtags": hashtags,
        "views": views,
        "engagement": engagement,
        "baseline": baseline,
        "url": url,
    }


def parse_tiktok_item(row: dict, topic: str) -> dict | None:
    if row.get("errorCode"):
        return None
    caption = row.get("text") or row.get("desc") or ""
    author = _nested(row, "authorMeta", "name") or row.get("authorMeta.name") or ""
    fans = _num(_nested(row, "authorMeta", "fans"), row.get("authorMeta.fans"))
    videos = _num(_nested(row, "authorMeta", "video"), row.get("authorMeta.video"), 1) or 1
    hearts = _num(_nested(row, "authorMeta", "heart"), row.get("authorMeta.heart"))
    likes = _num(row.get("diggCount"), row.get("likes"))
    comments = _num(row.get("commentCount"))
    shares = _num(row.get("shareCount"))
    views = _num(row.get("playCount"), _nested(row, "videoMeta", "playCount"))
    duration = _num(_nested(row, "videoMeta", "duration"), row.get("videoMeta.duration"))
    posted = row.get("createTimeISO") or ""
    url = row.get("webVideoUrl") or row.get("submittedVideoUrl") or ""
    if not url and not caption:
        return None
    baseline = hearts / videos if hearts else max(fans * 0.02, 1.0)
    engagement = likes + comments * 2 + shares
    fmt = "carousel" if row.get("isSlideshow") else "video"
    return {
        "platform": "tiktok",
        "format": fmt,
        "topic": topic,
        "caption": caption,
        "hook": hook_from_caption(caption),
        "duration": duration or None,
        "posted_at": posted,
        "author": author,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "views": views,
        "engagement": engagement,
        "baseline": baseline,
        "url": url,
    }


def parse_instagram_item(row: dict, topic: str) -> dict | None:
    caption = row.get("caption") or ""
    author = row.get("ownerUsername") or _nested(row, "owner", "username") or ""
    likes = _num(row.get("likesCount"), row.get("fbLikeCount"))
    if likes < 0:
        likes = 0.0
    comments = _num(row.get("commentsCount"))
    shares = _num(row.get("sharesCount"), row.get("reshareCount"))
    views = _num(row.get("videoPlayCount"), row.get("igPlayCount"), row.get("fbPlayCount"))
    duration = _num(row.get("videoDuration"))
    followers = _num(row.get("ownerFollowersCount"), _nested(row, "owner", "followersCount"))
    url = row.get("url") or row.get("inputUrl") or ""
    if not url and not caption:
        return None
    baseline = max(followers * 0.02, 1.0) if followers else None
    return {
        "platform": "instagram",
        "format": _format_from_ig(row),
        "topic": topic,
        "caption": caption,
        "hook": hook_from_caption(caption),
        "duration": duration or None,
        "posted_at": row.get("timestamp") or "",
        "author": author,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "views": views,
        "engagement": likes + comments * 2 + shares,
        "baseline": baseline,
        "url": url,
    }


def parse_facebook_item(row: dict, topic: str) -> dict | None:
    caption = row.get("text") or row.get("postText") or ""
    user = row.get("user") if isinstance(row.get("user"), dict) else {}
    author = user.get("name") or row.get("authorName") or ""
    likes = _num(row.get("likes"), row.get("likesCount"), _nested(row, "likes", "count"))
    comments = _num(row.get("comments"), row.get("commentsCount"), _nested(row, "comments", "count"))
    shares = _num(row.get("shares"), row.get("sharesCount"), _nested(row, "shares", "count"))
    views = _num(row.get("viewsCount"), row.get("videoViewCount"))
    url = row.get("url") or row.get("postUrl") or ""
    attachments = row.get("attachments") or []
    fmt = "text"
    duration = None
    if attachments:
        blob = json.dumps(attachments).lower()
        if "video" in blob:
            fmt = "video"
        elif "photo" in blob or "image" in blob:
            fmt = "photo"
    if not url and not caption:
        return None
    return {
        "platform": "facebook",
        "format": fmt,
        "topic": topic,
        "caption": caption,
        "hook": hook_from_caption(caption),
        "duration": duration,
        "posted_at": row.get("date") or row.get("time") or "",
        "author": author,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "views": views,
        "engagement": likes + comments * 2 + shares,
        "baseline": None,
        "url": url,
    }


def parse_threads_item(row: dict, topic: str) -> dict | None:
    if str(row.get("type") or "").lower() == "profile":
        return None
    caption = row.get("text") or row.get("caption") or row.get("body") or ""
    author = (
        row.get("username")
        or _nested(row, "author", "username")
        or row.get("user")
        or ""
    )
    likes = _num(row.get("likes"), row.get("likeCount"), row.get("likesCount"))
    comments = _num(row.get("replies"), row.get("replyCount"), row.get("repliesCount"))
    shares = _num(row.get("reposts"), row.get("repostCount"), row.get("shares"))
    views = _num(row.get("views"), row.get("viewCount"))
    followers = _num(
        row.get("followers"),
        row.get("followerCount"),
        _nested(row, "author", "followerCount"),
        _nested(row, "author", "followers"),
    )
    url = row.get("url") or row.get("postUrl") or row.get("link") or ""
    media = row.get("media") or row.get("images") or row.get("videoUrl")
    fmt = "text"
    duration = _num(row.get("duration"), row.get("videoDuration")) or None
    if row.get("videoUrl") or (isinstance(media, dict) and media.get("video")):
        fmt = "video"
    elif isinstance(media, list) and len(media) > 1:
        fmt = "carousel"
    elif media:
        fmt = "photo"
    if not url and not caption:
        return None
    baseline = max(followers * 0.02, 1.0) if followers else None
    return {
        "platform": "threads",
        "format": fmt,
        "topic": topic,
        "caption": caption,
        "hook": hook_from_caption(caption),
        "duration": duration,
        "posted_at": row.get("timestamp") or row.get("taken_at") or row.get("date") or "",
        "author": str(author).lstrip("@"),
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "views": views,
        "engagement": likes + comments * 2 + shares,
        "baseline": baseline,
        "url": url,
    }


def label_douyin_samples(items: list[dict], top_n: int = 14, under_n: int = 6) -> list[dict]:
    """14 most-liked = top, 6 latest/low-engagement = underperformer (~70/30)."""
    groups: dict[str, list[dict]] = {}
    for item in items:
        groups.setdefault(normalize_topic(item["topic"]), []).append(item)
    labeled = []
    for group in groups.values():
        liked = sorted(group, key=lambda item: (_num(item.get("likes")), item.get("engagement") or 0), reverse=True)
        tops = liked[: min(top_n, max(len(liked) - 1, 1))] if len(liked) > 1 else liked
        rest = [item for item in liked if item not in tops]
        rest.sort(
            key=lambda item: (
                str(item.get("posted_at") or ""),
                -(_num(item.get("engagement"))),
            ),
            reverse=True,
        )
        wanted_under = min(under_n, len(rest)) if rest else max(1, round(len(group) * 0.30)) if len(group) >= 3 else 0
        unders = rest[:wanted_under]
        under_ids = {id(item) for item in unders}
        top_ids = {id(item) for item in tops}
        if not under_ids and wanted_under and liked:
            for item in liked[-wanted_under:]:
                under_ids.add(id(item))
                top_ids.discard(id(item))
        for item in group:
            item["is_top"] = id(item) in top_ids and id(item) not in under_ids
            baseline = item.get("baseline") or 1.0
            item["baseline"] = round(baseline, 2) if baseline else 1.0
            item["vs_baseline"] = round(item["engagement"] / item["baseline"], 3) if item["baseline"] else 0.0
        labeled.extend(group)
    return labeled


def label_samples(items: list[dict], under_share: float = 0.30) -> list[dict]:
    """Mark ~70% leaders and ~30% posts below the account baseline."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for item in items:
        key = (item["platform"], normalize_topic(item["topic"]))
        groups.setdefault(key, []).append(item)
    labeled = []
    for group in groups.values():
        engagements = [item["engagement"] for item in group if item["engagement"] > 0]
        topic_median = median(engagements) if engagements else 1.0
        for item in group:
            baseline = item["baseline"] if item["baseline"] and item["baseline"] > 0 else topic_median
            item["baseline"] = round(baseline, 2)
            item["vs_baseline"] = round(item["engagement"] / baseline, 3) if baseline else 0.0
            item["is_top"] = item["vs_baseline"] >= 1.0
        unders = [item for item in group if not item["is_top"]]
        tops = [item for item in group if item["is_top"]]
        wanted_under = max(1, round(len(group) * under_share)) if len(group) >= 3 else min(1, len(unders) or 0)
        wanted_under = min(wanted_under, max(0, len(group) - 1)) if len(group) > 1 else 0
        ranked = sorted(group, key=lambda item: (item["vs_baseline"], item["engagement"]))
        if len(unders) < wanted_under:
            for item in ranked[:wanted_under]:
                item["is_top"] = False
            for item in ranked[wanted_under:]:
                item["is_top"] = True
        elif len(unders) > wanted_under and tops:
            keep_under = sorted(unders, key=lambda item: item["vs_baseline"])[:wanted_under]
            keep_ids = {id(item) for item in keep_under}
            for item in unders:
                if id(item) not in keep_ids:
                    item["is_top"] = True
        labeled.extend(group)
    return labeled


def estimate_cost(platform: str, items: int) -> float:
    prices = COST[platform]
    return prices["start"] + prices["item"] * max(items, 1)


def _api_json(url: str, token: str, *, body=None, timeout: int = 60):
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
    }
    data = None
    method = "GET"
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
        method = "POST"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        if exc.code in {402, 403} and any(
            word in detail.lower() for word in ("credit", "quota", "usage", "payment", "limit", "billing")
        ):
            raise QuotaStop(f"Apify HTTP {exc.code}: {detail}") from exc
        if exc.code == 402:
            raise QuotaStop(f"Apify HTTP 402: {detail}") from exc
        raise RuntimeError(f"Apify HTTP {exc.code}: {detail}") from exc
    if not raw:
        return {}
    return json.loads(raw.decode("utf-8"))


def remaining_credits(token: str, budget_usd: float | None = None) -> float | None:
    cap = budget_usd if budget_usd is not None else 10.0
    try:
        payload = _api_json("https://api.apify.com/v2/users/me/limits", token, timeout=20)
    except Exception as exc:
        print(f"  apify limits lookup skipped: {exc}", flush=True)
        return cap
    data = payload.get("data") or payload
    limits = data.get("limits") if isinstance(data.get("limits"), dict) else data
    current = data.get("current") if isinstance(data.get("current"), dict) else {}
    monthly = current.get("monthlyUsageUsd") if isinstance(current.get("monthlyUsageUsd"), dict) else current
    limit = _num(
        data.get("monthlyUsageCreditsUsd"),
        limits.get("monthlyUsageUsd") if isinstance(limits, dict) else None,
        limits.get("monthlyUsageCreditsUsd") if isinstance(limits, dict) else None,
        cap,
    )
    used = _num(
        monthly.get("afterTaxes") if isinstance(monthly, dict) else None,
        current.get("monthlyUsageUsd") if not isinstance(current.get("monthlyUsageUsd"), dict) else None,
        current.get("monthlyUsageCreditsUsd"),
        data.get("currentMonthlyUsageUsd"),
        0,
    )
    remaining = max(0.0, float(limit) - float(used)) if limit else cap
    return min(remaining, cap)


def run_actor(actor_id: str, token: str, payload: dict, budget: Budget, estimate: float, timeout: int = 180) -> list:
    if budget.stopped:
        return []
    if not budget.can(estimate):
        budget.stop("run budget reached")
        return []
    charge = min(max(estimate * 1.25, 0.02), max(budget.max_usd - budget.spent, 0.01))
    query = urllib.parse.urlencode({"timeout": timeout, "maxTotalChargeUsd": f"{charge:.4f}"})
    url = f"https://api.apify.com/v2/acts/{actor_id}/runs?{query}"
    try:
        started = _api_json(url, token, body=payload, timeout=30)
    except QuotaStop:
        budget.stop("Apify quota")
        return []
    data = started.get("data") or started
    run_id = data.get("id")
    if not run_id:
        raise RuntimeError(f"Apify run did not start for {actor_id}")
    deadline = time.time() + timeout
    status = data.get("status") or "RUNNING"
    while status in {"READY", "RUNNING", "ABORTING"} and time.time() < deadline:
        time.sleep(4)
        info = _api_json(f"https://api.apify.com/v2/actor-runs/{run_id}", token, timeout=20)
        data = info.get("data") or info
        status = data.get("status") or status
    usage = _num(_nested(data, "usageTotalUsd"), _nested(data, "stats", "costUsd"))
    if usage:
        budget.charge(usage)
    else:
        budget.charge(min(estimate, charge))
    if status in {"FAILED", "ABORTED", "TIMED-OUT"}:
        message = str(data.get("statusMessage") or status)
        lower = message.lower()
        if any(word in lower for word in ("credit", "quota", "payment", "limit", "billing")):
            budget.stop(message)
            return []
        print(f"  apify {actor_id} {status}: {message}", flush=True)
        return []
    dataset_id = _nested(data, "defaultDatasetId")
    if not dataset_id:
        return []
    return _dataset_items({"defaultDatasetId": dataset_id}, token)


def pick_topics(rows: list[dict], limit: int, platform: str | None = None) -> list[dict]:
    if platform:
        preferred = [row for row in rows if (row.get("platform") or "") == platform]
        if len(preferred) >= 3:
            rows = preferred
    scored: dict[str, dict] = {}
    for row in rows:
        topic = (row.get("topic") or "").strip()
        key = normalize_topic(topic)
        if not key or topic.startswith(".") or not keyword_from_topic(topic):
            continue
        current = scored.get(key) or {
            "topic": topic,
            "hashtag": hashtag_from_topic(topic),
            "keyword": keyword_from_topic(topic),
            "score": 0.0,
        }
        rank = row.get("rank") or 50
        current["score"] += 1.0 / max(int(rank), 1)
        if topic.startswith("#"):
            current["topic"] = topic
        scored[key] = current
    ranked = sorted(scored.values(), key=lambda item: (-1 if item["hashtag"] else 0, -item["score"], item["topic"]))
    picked = []
    seen = set()
    for item in ranked:
        tag = (item["hashtag"] or item["keyword"] or "").lower()
        if tag in seen:
            continue
        seen.add(tag)
        picked.append(item)
        if len(picked) >= limit:
            break
    return picked


def _rows_from_payload(payload) -> list[dict]:
    rows = []
    if not isinstance(payload, list):
        return rows
    for item in payload:
        if not isinstance(item, dict):
            continue
        topic = (item.get("topic") or "").strip()
        if not topic:
            continue
        rank = item.get("rank") or item.get("best_rank") or 20
        try:
            rank = int(rank)
        except (TypeError, ValueError):
            rank = 20
        rows.append({"topic": topic, "rank": rank, "platform": item.get("platform") or ""})
    return rows


def _read_json_list(path: Path) -> list[dict]:
    if not path.exists() or not path.is_file():
        return []
    try:
        return _rows_from_payload(json.loads(path.read_text(encoding="utf-8")))
    except Exception as exc:
        print(f"  apify topic file skipped {path}: {exc}", flush=True)
        return []


def _load_topic_rows() -> list[dict]:
    """Prefer deployed dashboard JSON; SQLite is local-only and missing on the host."""
    rows = []
    if DB_PATH.exists():
        try:
            from trendradar.db import connect

            conn = connect()
            rows = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT topic, rank, platform
                    FROM observations
                    WHERE observed_on >= date('now', '-21 day')
                      AND source_name != 'apify'
                    ORDER BY observed_on DESC, rank ASC
                    LIMIT 4000
                    """
                )
            ]
            conn.close()
        except Exception as exc:
            print(f"  apify topic query skipped: {exc}", flush=True)
            rows = []
    if len(rows) >= 20:
        return rows
    search_paths = [
        PUBLIC_DIR / "data" / "samples.json",
        PUBLIC_DIR / "data" / "periods.json",
        Path.cwd() / "public" / "data" / "samples.json",
        Path.cwd() / "public" / "data" / "periods.json",
        Path("/var/task/public/data/samples.json"),
        Path("/var/task/public/data/periods.json"),
        PACKAGE_TOPICS,
    ]
    try:
        from importlib.resources import files

        packaged = files("trendradar").joinpath("apify_topics.json")
        search_paths.append(Path(str(packaged)))
    except Exception:
        pass
    for path in search_paths:
        extra = _read_json_list(Path(path))
        if extra:
            rows.extend(extra)
            break
    return rows or list(FALLBACK_TOPICS)


def _topic_due() -> bool:
    if _env("APIFY_FORCE") == "1":
        return True
    interval = _env_int("APIFY_INTERVAL_DAYS", 7)
    from trendradar.db import connect

    conn = connect()
    row = conn.execute(
        "SELECT MAX(observed_on) FROM observations WHERE source_name = 'apify'"
    ).fetchone()
    conn.close()
    last = row[0] if row else None
    if not last:
        return True
    last_day = date.fromisoformat(str(last)[:10])
    return (date.today() - last_day).days >= interval


def _row_hint(row: dict) -> str:
    parts = []
    for key in (
        "keyword",
        "desc",
        "title",
        "inputUrl",
        "searchQuery",
        "hashtag",
        "hashtags",
        "searchHashtag",
        "text",
        "caption",
        "url",
    ):
        value = row.get(key)
        if isinstance(value, list):
            for item in value[:8]:
                if isinstance(item, dict):
                    parts.append(str(item.get("name") or item.get("title") or item))
                else:
                    parts.append(str(item))
        elif value:
            parts.append(str(value))
    return " ".join(parts)


def _match_topic(raw: str, topics: list[dict]) -> str:
    blob = normalize_topic(raw or "")
    for item in topics:
        tag = normalize_topic(item.get("hashtag") or item["topic"])
        key = normalize_topic(item["keyword"] or item["topic"])
        if tag and (tag == blob or tag in blob):
            return item["topic"]
        if key and (key == blob or key in blob):
            return item["topic"]
    return topics[0]["topic"] if topics else raw


def _to_records(items: list[dict], observed: str) -> list[Record]:
    records = []
    douyin_items = [item for item in items if item.get("platform") == "douyin"]
    other_items = [item for item in items if item.get("platform") != "douyin"]
    labeled = label_samples(other_items) + label_douyin_samples(douyin_items)
    labeled.sort(key=lambda item: (item["platform"], item["topic"], 0 if item["is_top"] else 1, -item["engagement"]))
    ranks: dict[tuple[str, str], int] = {}
    for item in labeled:
        key = (item["platform"], normalize_topic(item["topic"]))
        ranks[key] = ranks.get(key, 0) + 1
        posted = str(item.get("posted_at") or "")[:19]
        records.append(
            Record(
                platform=item["platform"],
                format=item["format"],
                topic=item["topic"],
                country=item.get("country") or ("CN" if item["platform"] == "douyin" else "WW"),
                date=observed,
                rank=ranks[key],
                metrics={
                    "kind": "post_sample",
                    "caption": (item.get("caption") or "")[:400],
                    "hook": item.get("hook") or "",
                    "duration": item.get("duration"),
                    "posted_at": posted,
                    "author": item.get("author") or "",
                    "likes": item.get("likes") or 0,
                    "comments": item.get("comments") or 0,
                    "shares": item.get("shares") or 0,
                    "saves": item.get("saves") or 0,
                    "hashtags": item.get("hashtags") or [],
                    "views": item.get("views") or 0,
                    "engagement": item.get("engagement") or 0,
                    "baseline": item.get("baseline") or 0,
                    "vs_baseline": item.get("vs_baseline") or 0,
                    "title": item.get("hook") or item["topic"],
                },
                source_url=item.get("url") or "",
                source_name=NAME,
                is_top=bool(item["is_top"]),
            )
        )
    return records


def record_to_post(record: Record) -> dict:
    metrics = record.metrics or {}
    return {
        "platform": record.platform,
        "format": record.format,
        "topic": record.topic,
        "topic_key": record.topic_key(),
        "country": record.country,
        "observed_on": record.date,
        "rank": record.rank,
        "is_top": bool(record.is_top),
        "source_url": record.source_url,
        "hook": metrics.get("hook") or "",
        "caption": metrics.get("caption") or "",
        "duration": metrics.get("duration"),
        "posted_at": metrics.get("posted_at") or "",
        "author": metrics.get("author") or "",
        "engagement": metrics.get("engagement") or 0,
        "baseline": metrics.get("baseline") or 0,
        "vs_baseline": metrics.get("vs_baseline") or 0,
        "likes": metrics.get("likes") or 0,
        "comments": metrics.get("comments") or 0,
        "shares": metrics.get("shares") or 0,
        "saves": metrics.get("saves") or 0,
        "hashtags": metrics.get("hashtags") or [],
        "views": metrics.get("views") or 0,
        "metrics": metrics,
    }


def build_jobs(topics: list[dict], posts: int, platforms: list[str]) -> list[dict]:
    hashtags = [item["hashtag"] for item in topics if item["hashtag"]]
    keywords = [item["keyword"] for item in topics if item["keyword"]]
    jobs = []
    if "tiktok" in platforms and (hashtags or keywords):
        payload = {
            "resultsPerPage": posts,
            "shouldDownloadVideos": False,
            "shouldDownloadCovers": False,
            "shouldDownloadSubtitles": False,
            "excludePinnedPosts": True,
        }
        if hashtags:
            payload["hashtags"] = hashtags
        else:
            payload["searchQueries"] = keywords
        jobs.append(
            {
                "platform": "tiktok",
                "actor": ACTORS["tiktok"],
                "payload": payload,
                "estimate": estimate_cost("tiktok", posts * max(len(hashtags or keywords), 1)),
                "parser": parse_tiktok_item,
            }
        )
    if "instagram" in platforms and (hashtags or keywords):
        tags = hashtags or keywords
        for results_type in ("posts", "reels"):
            jobs.append(
                {
                    "platform": "instagram",
                    "actor": ACTORS["instagram"],
                    "payload": {
                        "hashtags": tags,
                        "resultsType": results_type,
                        "resultsLimit": posts,
                        "keywordSearch": not bool(hashtags),
                    },
                    "estimate": estimate_cost("instagram", posts * len(tags)),
                    "parser": parse_instagram_item,
                }
            )
    if "facebook" in platforms and (hashtags or keywords):
        jobs.append(
            {
                "platform": "facebook",
                "actor": ACTORS["facebook"],
                "payload": {"keywordList": hashtags or keywords, "resultsLimit": posts},
                "estimate": estimate_cost("facebook", posts * max(len(hashtags or keywords), 1)),
                "parser": parse_facebook_item,
            }
        )
    if "threads" in platforms and keywords:
        jobs.append(
            {
                "platform": "threads",
                "actor": ACTORS["threads"],
                "payload": {
                    "urls": [f"#{item['hashtag']}" if item["hashtag"] else item["keyword"] for item in topics],
                    "maxResults": posts,
                },
                "estimate": estimate_cost("threads", posts * len(keywords)),
                "parser": parse_threads_item,
            }
        )
    if "douyin" in platforms:
        dy_keywords = []
        for item in topics:
            word = str(item.get("keyword") or item.get("topic") or "").strip()
            if word and word not in dy_keywords:
                dy_keywords.append(word)
        if dy_keywords:
            jobs.append(
                {
                    "platform": "douyin",
                    "actor": ACTORS["douyin"],
                    "payload": {
                        "mode": "search",
                        "keywords": dy_keywords,
                        "maxItems": posts * len(dy_keywords),
                        "maxItemsPerKeyword": posts,
                        "searchTabs": "all",
                        "includeAuthorProfiles": False,
                        "expandRelatedKeywords": False,
                    },
                    "estimate": estimate_cost("douyin", posts * len(dy_keywords)),
                    "parser": parse_douyin_item,
                }
            )
    return jobs


def _ingest(rows: list, parser, topics: list[dict]) -> list[dict]:
    parsed = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        item = parser(row, _match_topic(_row_hint(row), topics))
        if item:
            parsed.append(item)
    return parsed


def _static_posts() -> list[dict]:
    path = PUBLIC_DIR / "data" / "posts.json"
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    return payload if isinstance(payload, list) else payload.get("posts") or []


def _run_age_hours(run: dict) -> float:
    stamp = str(run.get("startedAt") or run.get("finishedAt") or "")
    if not stamp:
        return 9999.0
    try:
        started = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return 9999.0
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - started).total_seconds() / 3600


def _as_keyword_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in re.split(r"[\n,]+", value) if part.strip()]
    if isinstance(value, list):
        words = []
        for item in value:
            if isinstance(item, str) and item.strip():
                words.append(item.strip())
            elif isinstance(item, dict):
                word = item.get("keyword") or item.get("search") or item.get("value") or item.get("title")
                if word and str(word).strip():
                    words.append(str(word).strip())
        return words
    return []


def _lists_equal(left, right) -> bool:
    def norm(values):
        return sorted(str(item).lstrip("#").lower() for item in _as_keyword_list(values))

    return norm(left) == norm(right)


def _inputs_match(actual: dict, expected: dict) -> bool:
    if not actual:
        return False
    for key in ("resultsType", "keywordSearch"):
        if key in expected and actual.get(key) != expected.get(key):
            return False
    for key in ("hashtags", "keywordList", "searchQueries", "urls", "keywords"):
        if key in expected and not _lists_equal(actual.get(key), expected.get(key)):
            return False
    return True


def _recent_runs(actor_id: str, token: str, limit: int = 8) -> list[dict]:
    payload = _api_json(
        f"https://api.apify.com/v2/acts/{actor_id}/runs?limit={max(1, int(limit))}&desc=1",
        token,
        timeout=20,
    )
    data = payload.get("data") or payload
    items = data.get("items") if isinstance(data, dict) else data
    return items if isinstance(items, list) else []


def _unwrap_items(payload) -> list:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        nested = payload.get("items") or payload.get("data")
        if isinstance(nested, list):
            return nested
        if isinstance(nested, dict) and isinstance(nested.get("items"), list):
            return nested["items"]
    return []


def _coerce_run_input(payload) -> dict:
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode("utf-8", "replace")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return {}
    if not isinstance(payload, dict):
        return {}
    nested = payload.get("data") if "data" in payload else payload.get("input")
    if isinstance(nested, str):
        try:
            nested = json.loads(nested)
        except json.JSONDecodeError:
            nested = None
    if isinstance(nested, dict) and any(key in nested for key in ("mode", "keywords", "keyword")):
        payload = nested
    keywords = payload.get("keywords")
    if keywords is None:
        keywords = payload.get("keyword") or payload.get("searchQueries")
    coerced = dict(payload)
    coerced["keywords"] = _as_keyword_list(keywords)
    return coerced


def _run_input(run_id: str, token: str, run: dict | None = None) -> dict:
    payload = {}
    if run_id:
        try:
            payload = _coerce_run_input(
                _api_json(f"https://api.apify.com/v2/actor-runs/{run_id}/input", token, timeout=20)
            )
        except Exception:
            payload = {}
    if payload.get("keywords"):
        return payload
    store_id = (run or {}).get("defaultKeyValueStoreId")
    if not store_id and run_id:
        try:
            info = _api_json(f"https://api.apify.com/v2/actor-runs/{run_id}", token, timeout=20)
            data = info.get("data") if isinstance(info, dict) else {}
            store_id = (data or {}).get("defaultKeyValueStoreId")
        except Exception:
            store_id = None
    if store_id:
        try:
            record = _coerce_run_input(
                _api_json(
                    f"https://api.apify.com/v2/key-value-stores/{store_id}/records/INPUT",
                    token,
                    timeout=20,
                )
            )
            if record.get("keywords") or not payload:
                return record
        except Exception:
            pass
    return payload


def _dataset_count(run: dict, token: str) -> int:
    cached = run.get("_itemCount")
    if isinstance(cached, int):
        return cached
    dataset_id = run.get("defaultDatasetId")
    if not dataset_id:
        run["_itemCount"] = 0
        return 0
    try:
        payload = _api_json(f"https://api.apify.com/v2/datasets/{dataset_id}", token, timeout=20)
    except Exception:
        run["_itemCount"] = 0
        return 0
    data = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(data, dict):
        data = payload if isinstance(payload, dict) else {}
    count = int(_num(data.get("itemCount"), data.get("cleanItemCount")))
    run["_itemCount"] = count
    return count


def _dataset_items(run: dict, token: str) -> list:
    dataset_id = run.get("defaultDatasetId")
    if not dataset_id:
        return []
    items = _unwrap_items(
        _api_json(
            f"https://api.apify.com/v2/datasets/{dataset_id}/items?limit=250",
            token,
            timeout=30,
        )
    )
    run["_itemCount"] = len(items)
    return items


def _is_running(run: dict) -> bool:
    return str(run.get("status") or "") in {"READY", "RUNNING", "ABORTING"}


def _is_productive(run: dict, token: str) -> bool:
    if str(run.get("status") or "") != "SUCCEEDED":
        return False
    return _dataset_count(run, token) > 0


def _period_spent(actor_id: str, token: str, hours: float) -> float:
    return sum(
        _run_usage(run)
        for run in _recent_runs(actor_id, token, limit=50)
        if _run_age_hours(run) <= hours
    )


def _run_summaries(actor_id: str, token: str) -> list[dict]:
    rows = []
    for run in _recent_runs(actor_id, token, limit=12):
        payload = _run_input(run.get("id"), token, run)
        keywords = payload.get("keywords") if isinstance(payload, dict) else []
        rows.append(
            {
                "id": run.get("id"),
                "status": run.get("status"),
                "startedAt": run.get("startedAt"),
                "finishedAt": run.get("finishedAt"),
                "usageTotalUsd": round(_run_usage(run), 4),
                "itemCount": _dataset_count(run, token),
                "statusMessage": str(run.get("statusMessage") or "")[:240],
                "keywords": [str(item) for item in _as_keyword_list(keywords)[:12]],
            }
        )
    return rows


def _reuse_recent_run(job: dict, token: str, hours: float = 1) -> dict | None:
    recent = [run for run in _recent_runs(job["actor"], token) if _run_age_hours(run) <= hours]
    if not recent:
        return None
    running = [run for run in recent if _is_running(run)]
    if running:
        return running[0]
    expected = job.get("payload") or {}
    matched = [
        run
        for run in recent
        if _inputs_match(_run_input(run.get("id"), token, run), expected)
    ]
    if matched:
        return matched[0]
    return recent[0]


def _find_job_run(job: dict, token: str) -> dict | None:
    reused = _reuse_recent_run(job, token, hours=1)
    if reused:
        return reused
    recent = [run for run in _recent_runs(job["actor"], token) if _run_age_hours(run) <= 48]
    for run in recent:
        if _inputs_match(_run_input(run.get("id"), token, run), job.get("payload") or {}):
            return run
    for run in recent:
        if _is_productive(run, token):
            return run
    return None


def _start_job(job: dict, token: str, budget: Budget) -> dict | None:
    reused = _reuse_recent_run(job, token, hours=1)
    if reused:
        return reused
    weekly_spent = _period_spent(job["actor"], token, 7 * 24)
    leftover = min(budget.max_usd - budget.spent, budget.max_usd - weekly_spent)
    if leftover < job["estimate"] or not budget.can(job["estimate"]):
        budget.stop("weekly budget remaining below next-run cost")
        return None
    if budget.stopped:
        return None
    charge = min(max(job["estimate"] * 1.25, 0.02), max(leftover, 0.01))
    query = urllib.parse.urlencode({"timeout": 180, "maxTotalChargeUsd": f"{charge:.4f}"})
    started = _api_json(
        f"https://api.apify.com/v2/acts/{job['actor']}/runs?{query}",
        token,
        body=job["payload"],
        timeout=30,
    )
    return started.get("data") or started


def collect(mode: str, start: date, end: date) -> list[Record]:
    token = _env("APIFY_TOKEN")
    enabled = _env("APIFY_ENABLED") == "1" or mode == "apify"
    if not token or not enabled:
        print("  apify skipped: set APIFY_TOKEN and APIFY_ENABLED=1", flush=True)
        return []
    if mode == "backfill":
        return []
    if mode == "daily" and not _topic_due():
        print("  apify skipped: last sample is still within APIFY_INTERVAL_DAYS", flush=True)
        return []

    settings = _run_settings()
    posts = settings["posts"]
    topic_limit = settings["topics"]
    max_usd = settings["weekly_max_usd"]
    platforms = settings["platforms"]
    budget = Budget(max_usd)
    remaining = remaining_credits(token, settings["budget_usd"])
    if remaining is not None:
        print(f"  apify remaining credits ~${remaining:.2f}", flush=True)
        if remaining < 0.05:
            budget.stop("monthly Apify credit is gone")
            return []
        budget.max_usd = min(budget.max_usd, remaining)
    weekly_spent = _period_spent(ACTORS.get(platforms[0], ACTORS["douyin"]), token, 7 * 24) if platforms else 0.0
    budget.charge(weekly_spent)

    focus = "douyin" if "douyin" in platforms else None
    topics = pick_topics(_load_topic_rows(), topic_limit, platform=focus)
    if not topics:
        print("  apify skipped: no usable topics in the database", flush=True)
        return []
    print(
        f"  apify topics={[item['hashtag'] or item['keyword'] for item in topics]} "
        f"posts={posts} budget=${budget.max_usd:.2f}",
        flush=True,
    )
    parsed: list[dict] = []
    try:
        for job in build_jobs(topics, posts, platforms):
            leftover = budget.max_usd - budget.spent
            if leftover < job["estimate"]:
                budget.stop("weekly budget remaining below next-run cost")
                break
            parsed.extend(_ingest(run_actor(job["actor"], token, job["payload"], budget, job["estimate"]), job["parser"], topics))
    except QuotaStop as exc:
        budget.stop(str(exc))

    records = _to_records(parsed, end.isoformat())
    print(
        f"  apify records={len(records)} spent~${budget.spent:.3f} stopped={budget.reason or 'no'}",
        flush=True,
    )
    return records


def _run_usage(run: dict) -> float:
    return _num(_nested(run, "usageTotalUsd"), _nested(run, "stats", "costUsd"))


def _poll_run(run_id: str, token: str, timeout: int = 45) -> dict:
    deadline = time.time() + timeout
    data: dict = {"id": run_id, "status": "RUNNING"}
    while time.time() < deadline:
        info = _api_json(f"https://api.apify.com/v2/actor-runs/{run_id}", token, timeout=20)
        data = info.get("data") or info
        status = data.get("status")
        if status not in {"READY", "RUNNING", "ABORTING"}:
            return data
        time.sleep(3)
    return data


def hosted_sample(start: bool = False) -> dict:
    """Harvest the weekly Apify sample from last run ids. start=True POSTs actors if the week is due."""
    token = _env("APIFY_TOKEN")
    enabled = _env("APIFY_ENABLED") != "0"
    static = _static_posts()
    if not token or not enabled:
        return {"status": "skipped", "posts": static, "detail": "Apify is off", "failures": [], "spent": 0}
    settings = _run_settings()
    posts_n = settings["posts"]
    topic_limit = settings["topics"]
    max_usd = settings["weekly_max_usd"]
    platforms = settings["platforms"]
    focus = "douyin" if "douyin" in platforms else None
    topics = pick_topics(_load_topic_rows(), topic_limit, platform=focus) or pick_topics(
        list(FALLBACK_TOPICS), topic_limit, platform=focus
    )
    if not topics:
        return {"status": "skipped", "posts": static, "detail": "no topics", "failures": [], "spent": 0}
    budget = Budget(max_usd)
    remaining = remaining_credits(token, settings["budget_usd"])
    if remaining is not None and remaining < 0.05:
        return {"status": "quota", "posts": static, "detail": "monthly Apify credit is gone", "failures": [], "spent": 0}
    if remaining is not None:
        budget.max_usd = min(budget.max_usd, remaining)
    weekly_spent = _period_spent(ACTORS.get(platforms[0], ACTORS["douyin"]), token, 7 * 24) if platforms else 0.0
    budget.charge(weekly_spent)
    interval_hours = _env_int("APIFY_INTERVAL_DAYS", 7) * 24
    jobs = [
        job
        for job in build_jobs(topics, posts_n, platforms)
        if job["payload"].get("resultsType") != "reels"
    ]
    parsed: list[dict] = []
    running = False
    failures: list[dict] = []
    pending: list[tuple[dict, dict]] = []
    spent = 0.0

    def harvest(job: dict, run: dict) -> None:
        nonlocal spent, running
        status = run.get("status")
        spent += _run_usage(run)
        if status in {"READY", "RUNNING", "ABORTING"}:
            running = True
            return
        if status == "SUCCEEDED" and _run_age_hours(run) <= interval_hours:
            parsed.extend(_ingest(_dataset_items(run, token), job["parser"], topics))
            return
        if status in {"FAILED", "ABORTED", "TIMED-OUT"}:
            failures.append({"platform": job["platform"], "reason": str(run.get("statusMessage") or status)})

    try:
        for job in jobs:
            try:
                run = _find_job_run(job, token)
                if run:
                    harvest(job, run)
                    continue
                if not start:
                    continue
                leftover = budget.max_usd - max(budget.spent, spent)
                if leftover < job["estimate"]:
                    budget.stop("weekly budget remaining below next-run cost")
                    failures.append({"platform": job["platform"], "reason": "weekly budget remaining below next-run cost"})
                    break
                started = _start_job(job, token, budget)
                if started and started.get("id"):
                    pending.append((job, started))
                    running = True
            except QuotaStop:
                raise
            except Exception as exc:
                failures.append({"platform": job["platform"], "reason": str(exc)[:240]})
        if start and pending:
            deadline = time.time() + 120
            left = list(pending)
            while left and time.time() < deadline:
                still = []
                for job, started in left:
                    try:
                        info = _api_json(
                            f"https://api.apify.com/v2/actor-runs/{started['id']}",
                            token,
                            timeout=20,
                        )
                        data = info.get("data") or info
                        if data.get("status") in {"READY", "RUNNING", "ABORTING"}:
                            still.append((job, started))
                        else:
                            harvest(job, data)
                    except Exception as exc:
                        failures.append({"platform": job["platform"], "reason": str(exc)[:240]})
                left = still
                if left:
                    time.sleep(3)
    except QuotaStop as exc:
        budget.stop(str(exc))
        failures.append({"platform": "*", "reason": str(exc)[:240]})

    records = _to_records(parsed, date.today().isoformat())
    posts = [record_to_post(record) for record in records] or static
    platforms_found = sorted({item["platform"] for item in posts}) if parsed else []
    runs = []
    try:
        runs = _run_summaries(ACTORS.get(platforms[0], ACTORS["douyin"]), token) if platforms else []
    except Exception as exc:
        failures.append({"platform": "*", "reason": f"run history: {str(exc)[:180]}"})
    run_spent = round(sum(row.get("usageTotalUsd") or 0 for row in runs), 4)
    if parsed:
        status = "ready"
    elif running:
        status = "running"
    elif budget.stopped:
        status = "quota"
    else:
        status = "empty"
    return {
        "status": status,
        "posts": posts,
        "detail": (
            f"topics={[item['hashtag'] or item['keyword'] for item in topics]} "
            f"spent~${max(spent, budget.spent, run_spent):.3f} start={start} platforms={platforms_found} {budget.reason or ''}"
        ).strip(),
        "count": len(posts) if parsed else 0,
        "failures": failures,
        "spent": round(max(spent, budget.spent, run_spent), 4),
        "credits": {
            "remaining": round(remaining, 4) if remaining is not None else None,
            "budget": settings["budget_usd"],
            "weekly_max": settings["weekly_max_usd"],
            "weekly_spent": round(weekly_spent, 4),
            "weekly_remaining": round(max(0.0, settings["weekly_max_usd"] - weekly_spent), 4),
        },
        "runs": runs,
    }
