from datetime import date

from trendradar.adapters.apify import (
    build_jobs,
    keyword_from_topic,
    label_douyin_samples,
    parse_douyin_item,
    pick_topics,
)
from trendradar.adapters.douyin import parse_hot_items, rows_to_records
from trendradar.config import apify_config


SAMPLE_60S = {
    "code": 200,
    "data": [
        {
            "title": "台风桦加沙",
            "hot_value": 11677638,
            "cover": "https://example.com/cover.jpg",
            "link": "https://www.douyin.com/search/%E5%8F%B0%E9%A3%8E",
        },
        {"title": "我们新疆好地方", "hot_value": 11048471, "cover": "", "link": ""},
    ],
}


def test_parse_60s_hot_list():
    items = parse_hot_items(SAMPLE_60S)
    assert [row["title"] for row in items] == ["台风桦加沙", "我们新疆好地方"]
    assert items[0]["hot_value"] == 11677638
    records = rows_to_records(items, "2026-12-25", "https://60s.viki.moe/v2/douyin")
    assert records[0].platform == "douyin"
    assert records[0].country == "CN"
    assert records[0].format == "short_video"
    assert records[0].rank == 1
    assert records[0].is_top is True


def test_parse_snssdk_word_list():
    items = parse_hot_items(
        {
            "data": {
                "word_list": [
                    {"word": "全网都在找豆包做年度总结", "hot_value": 12112290, "word_cover": {"url_list": ["https://c"]}}
                ]
            }
        }
    )
    assert items[0]["title"] == "全网都在找豆包做年度总结"
    assert "search" in items[0]["link"]


def test_keyword_accepts_chinese():
    assert keyword_from_topic("全网都在找豆包做年度总结") == "全网都在找豆包做年度总结"


def test_parse_douyin_actor_row():
    item = parse_douyin_item(
        {
            "desc": "年度总结 #豆包",
            "title": "全网都在找豆包做年度总结",
            "url": "https://www.douyin.com/video/1",
            "diggCount": 800,
            "commentCount": 10,
            "shareCount": 5,
            "collectCount": 20,
            "durationSec": 18,
            "createTime": "2026-12-20T18:04:00.000Z",
            "authorNickname": "罗盘",
            "authorFollowers": 1000,
            "hashtags": ["豆包"],
            "keyword": "全网都在找豆包做年度总结",
        },
        "全网都在找豆包做年度总结",
    )
    assert item["platform"] == "douyin"
    assert item["format"] == "short_video"
    assert item["likes"] == 800
    assert item["saves"] == 20
    assert item["hashtags"] == ["豆包"]
    assert item["engagement"] == 800 + 20 + 5 + 20


def test_label_douyin_fourteen_six():
    items = []
    for index in range(20):
        items.append(
            {
                "platform": "douyin",
                "topic": "豆包",
                "likes": 1000 - index,
                "engagement": 1000 - index,
                "posted_at": f"2026-12-{24 - (index % 10):02d}T10:00:00Z",
                "baseline": 1,
            }
        )
    labeled = label_douyin_samples(items)
    tops = [item for item in labeled if item["is_top"]]
    unders = [item for item in labeled if not item["is_top"]]
    assert len(tops) == 14
    assert len(unders) == 6


def test_build_jobs_defaults_to_douyin_only():
    cfg = apify_config()
    assert cfg["enable_other_platforms"] is False
    assert cfg["platforms"] == ["douyin"]
    topics = pick_topics(
        [{"topic": "全网都在找豆包做年度总结", "rank": 1, "platform": "douyin"}],
        10,
        platform="douyin",
    )
    jobs = build_jobs(topics, 20, ["douyin"])
    assert len(jobs) == 1
    assert jobs[0]["platform"] == "douyin"
    assert jobs[0]["actor"] == "logiover~douyin-scraper"
    assert jobs[0]["payload"]["mode"] == "search"
    assert jobs[0]["payload"]["searchTabs"] == "all"
    assert jobs[0]["payload"]["keywords"] == ["全网都在找豆包做年度总结"]
    assert jobs[0]["payload"]["maxItemsPerKeyword"] == 20
    other = build_jobs(topics, 20, ["douyin"])
    assert all(job["platform"] != "tiktok" for job in other)


def test_backfill_skips_when_wayback_empty(monkeypatch):
    from trendradar.adapters import douyin as douyin_mod

    monkeypatch.setattr(douyin_mod, "fetch_json", lambda *args, **kwargs: [["timestamp", "statuscode"]])
    assert douyin_mod.collect("backfill", date(2024, 1, 1), date(2024, 1, 31)) == []
