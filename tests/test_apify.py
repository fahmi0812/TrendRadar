from trendradar.adapters.apify import (
    Budget,
    collect,
    estimate_cost,
    hashtag_from_topic,
    hook_from_caption,
    keyword_from_topic,
    label_samples,
    parse_douyin_item,
    parse_facebook_item,
    parse_instagram_item,
    parse_threads_item,
    parse_tiktok_item,
    pick_topics,
)


def test_hashtag_and_keyword():
    assert hashtag_from_topic("#HolidayMagic") == "HolidayMagic"
    assert hashtag_from_topic("Feliz Navidad") is None
    assert keyword_from_topic("Feliz Navidad") == "Feliz Navidad"
    assert hook_from_caption("#tag\nWait for it\nmore") == "Wait for it"


def test_parse_platform_rows():
    tiktok = parse_tiktok_item(
        {
            "text": "wait for the drop #christmas",
            "webVideoUrl": "https://www.tiktok.com/@a/video/1",
            "diggCount": 800,
            "commentCount": 10,
            "shareCount": 5,
            "createTimeISO": "2025-12-20T18:04:00.000Z",
            "authorMeta": {"name": "a", "fans": 1000, "heart": 5000, "video": 10},
            "videoMeta": {"duration": 12, "playCount": 9000},
        },
        "christmas",
    )
    assert tiktok["platform"] == "tiktok"
    assert tiktok["format"] == "video"
    assert tiktok["duration"] == 12
    assert tiktok["engagement"] == 825
    assert tiktok["baseline"] == 500.0

    instagram = parse_instagram_item(
        {
            "caption": "All I want for Christmas",
            "url": "https://www.instagram.com/p/abc/",
            "type": "Video",
            "videoDuration": 18,
            "likesCount": 40,
            "commentsCount": 2,
            "timestamp": "2025-12-21T09:00:00.000Z",
            "ownerUsername": "shop",
            "ownerFollowersCount": 2000,
        },
        "christmas",
    )
    assert instagram["format"] == "video"
    assert instagram["baseline"] == 40.0

    facebook = parse_facebook_item(
        {
            "text": "holiday recap",
            "url": "https://www.facebook.com/reel/1",
            "likes": 12,
            "comments": 1,
            "shares": 0,
            "date": "2025-12-22 08:00:00",
            "user": {"name": "Page"},
            "attachments": [{"type": "video"}],
        },
        "christmas",
    )
    assert facebook["format"] == "video"
    assert facebook["author"] == "Page"

    threads = parse_threads_item(
        {
            "text": "slow news day",
            "url": "https://www.threads.net/@u/post/1",
            "username": "u",
            "likes": 3,
            "replies": 1,
            "timestamp": "2025-12-22T11:00:00.000Z",
            "author": {"followerCount": 500},
        },
        "christmas",
    )
    assert threads["platform"] == "threads"
    assert threads["format"] == "text"

    douyin = parse_douyin_item(
        {
            "desc": "短视频",
            "url": "https://www.douyin.com/video/2",
            "diggCount": 12,
            "commentCount": 1,
            "shareCount": 0,
            "collectCount": 3,
            "durationSec": 9,
            "authorNickname": "a",
        },
        "短视频",
    )
    assert douyin["format"] == "short_video"
    assert douyin["saves"] == 3


def test_label_samples_keeps_about_thirty_percent_under():
    items = []
    for index in range(10):
        items.append(
            {
                "platform": "tiktok",
                "topic": "christmas",
                "engagement": 1000 - index * 80,
                "baseline": 500 if index < 7 else 2000,
                "format": "video",
            }
        )
    labeled = label_samples(items)
    unders = [item for item in labeled if not item["is_top"]]
    assert 2 <= len(unders) <= 4
    assert all(item["vs_baseline"] >= 0 for item in labeled)


def test_pick_topics_prefers_hashtags():
    picked = pick_topics(
        [
            {"topic": "#HolidayMagic", "rank": 1},
            {"topic": "Feliz Navidad", "rank": 1},
            {"topic": "christmas", "rank": 2},
        ],
        2,
    )
    assert picked[0]["hashtag"] == "HolidayMagic"
    assert any(item["hashtag"] == "christmas" for item in picked)


def test_budget_stops_before_overrun():
    budget = Budget(0.10)
    assert budget.can(0.08)
    budget.charge(0.08)
    assert not budget.can(0.05)
    budget.stop("run budget reached")
    assert budget.stopped
    assert estimate_cost("tiktok", 6) > 0.02


def test_collect_skips_without_token(monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    monkeypatch.setenv("APIFY_ENABLED", "1")
    assert collect("apify", __import__("datetime").date.today(), __import__("datetime").date.today()) == []


def test_load_topics_uses_deployed_samples_without_db(monkeypatch, tmp_path):
    from trendradar.adapters import apify as apify_mod

    data = tmp_path / "data"
    data.mkdir()
    (data / "samples.json").write_text(
        '[{"topic":"#HolidayMagic","rank":1,"platform":"instagram"},{"topic":"christmas","rank":2,"platform":"tiktok"}]',
        encoding="utf-8",
    )
    monkeypatch.setattr(apify_mod, "DB_PATH", tmp_path / "missing.sqlite")
    monkeypatch.setattr(apify_mod, "PUBLIC_DIR", tmp_path)
    rows = apify_mod._load_topic_rows()
    topics = {row["topic"] for row in rows}
    assert "#HolidayMagic" in topics
    assert "christmas" in topics


def test_load_topics_uses_package_seed_without_db(monkeypatch, tmp_path):
    from trendradar.adapters import apify as apify_mod

    monkeypatch.setattr(apify_mod, "DB_PATH", tmp_path / "missing.sqlite")
    monkeypatch.setattr(apify_mod, "PUBLIC_DIR", tmp_path)
    rows = apify_mod._load_topic_rows()
    assert any("christmas" in (row.get("topic") or "").lower() for row in rows)


def test_hosted_sample_skips_without_token(monkeypatch):
    from trendradar.adapters.apify import hosted_sample

    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    result = hosted_sample()
    assert result["status"] == "skipped"
    assert isinstance(result["posts"], list)


def test_parse_real_douyin_actor_row():
    douyin = parse_douyin_item(
        {
            "awemeId": "7672709256164634612",
            "url": "https://www.douyin.com/video/7672709256164634612",
            "mediaType": "video",
            "desc": "百吃不厌的红烧肉 #红烧肉",
            "title": None,
            "diggCount": 6988,
            "commentCount": 383,
            "shareCount": 2547,
            "collectCount": 9820,
            "durationSec": 68.9,
            "authorNickname": "阿伟的厨房",
            "keyword": "红烧肉",
            "createTime": "2026-08-11T09:50:35.000Z",
        },
        "红烧肉",
    )
    assert douyin["url"].endswith("7672709256164634612")
    assert douyin["likes"] == 6988
    assert douyin["saves"] == 9820


def test_empty_and_failed_runs_do_not_block_hourly(monkeypatch):
    from trendradar.adapters import apify as apify_mod

    empty = {"id": "1", "status": "SUCCEEDED", "startedAt": "2026-12-25T08:00:00+00:00", "defaultDatasetId": "d1"}
    failed = {"id": "2", "status": "FAILED", "startedAt": "2026-12-25T08:01:00+00:00", "statusMessage": "Douyin refused"}
    timed = {"id": "3", "status": "TIMED-OUT", "startedAt": "2026-12-25T08:02:00+00:00"}
    aborted = {"id": "4", "status": "ABORTED", "startedAt": "2026-12-25T08:03:00+00:00"}
    monkeypatch.setattr(apify_mod, "_recent_runs", lambda *args, **kwargs: [empty, failed, timed, aborted])
    monkeypatch.setattr(apify_mod, "_dataset_count", lambda run, token: 0)
    monkeypatch.setattr(
        apify_mod,
        "_api_json",
        lambda *args, **kwargs: {"data": {"id": "new", "status": "READY"}},
    )
    budget = Budget(1.25)
    job = {"actor": "logiover~douyin-scraper", "platform": "douyin", "payload": {"keywords": ["美食"]}, "estimate": 0.07}
    started = apify_mod._start_job(job, "token", budget)
    assert started["id"] == "new"
    assert not budget.stopped


def test_find_job_run_reuses_productive_unmatched_run(monkeypatch):
    from trendradar.adapters import apify as apify_mod

    productive = {
        "id": "ok",
        "status": "SUCCEEDED",
        "startedAt": "2026-12-25T07:00:00+00:00",
        "defaultDatasetId": "ds",
    }
    monkeypatch.setattr(apify_mod, "_recent_runs", lambda *args, **kwargs: [productive])
    monkeypatch.setattr(apify_mod, "_run_input", lambda *args, **kwargs: {"keywords": ["old"]})
    monkeypatch.setattr(apify_mod, "_dataset_count", lambda run, token: 20)
    job = {"actor": "logiover~douyin-scraper", "payload": {"keywords": ["new"]}}
    assert apify_mod._find_job_run(job, "token")["id"] == "ok"
