import csv
import json
from datetime import date
from pathlib import Path

import jsonschema
import pytest

from trendradar.adapters.yt_shorts import parse_shorts_search_html, select_top_under
from trendradar.bedah import MANIFEST_COLUMNS, METRICS_COLUMNS
from trendradar.bedah.collect import write_manifest
from trendradar.bedah.formulas import validate_formulas
from trendradar.bedah.links import load_links_csv
from trendradar.bedah.parse import parse_view_count, too_long, under_age_ok
from trendradar.bedah.report import build_report

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 25)


def test_parse_view_count_lakh_crore_and_cjk():
    assert parse_view_count("1.2L views") == 120_000
    assert parse_view_count("12 lakh") == 1_200_000
    assert parse_view_count("2 crore") == 20_000_000
    assert parse_view_count("1.5 Cr") == 15_000_000
    assert parse_view_count("48.4M") == 48_400_000
    assert parse_view_count("1.2万") == 12_000
    assert parse_view_count("1,23,456") == 123_456


def test_under_must_be_three_days_old_by_real_upload_date():
    assert under_age_ok(upload_date="2026-12-20", today=TODAY) is True
    assert under_age_ok(upload_date="2026-12-24", today=TODAY) is False
    assert under_age_ok(upload_date="20261224", today=TODAY) is False
    assert under_age_ok(age_days=2, today=TODAY) is False
    assert under_age_ok(age_days=3, today=TODAY) is True
    # Real upload date wins over overlay age text.
    assert under_age_ok(upload_date="2026-12-24", age_days=10, today=TODAY) is False


def test_drop_videos_over_180s():
    assert too_long(180) is False
    assert too_long(180.1) is True
    assert too_long("240") is True
    assert too_long("") is False


def test_select_under_skips_young_candidates():
    candidates = [
        {"country": "US", "query": "viral shorts", "id": "top1", "views_approx": 9_000_000, "age_days": 1, "upload_date": "2026-01-01"},
        {"country": "US", "query": "viral shorts", "id": "young", "views_approx": 10, "age_days": 1, "upload_date": "2026-12-24"},
        {"country": "US", "query": "viral shorts", "id": "old_under", "views_approx": 50, "age_days": 9, "upload_date": "2026-11-01"},
    ]
    selected = select_top_under(candidates, ["US"], top_n=1, under_n=1, today=TODAY)
    ids = {row["id"]: row["label"] for row in selected}
    assert ids["top1"] == "top"
    assert ids["old_under"] == "under"
    assert "young" not in ids


def test_manifest_schema_roundtrip(tmp_path):
    row = {col: "x" for col in MANIFEST_COLUMNS}
    row.update({"platform": "youtube", "country": "JP", "id": "abc", "download_status": "ok", "duration": 12})
    path = tmp_path / "manifest.csv"
    write_manifest(path, [row])
    with path.open(encoding="utf-8") as handle:
        loaded = list(csv.DictReader(handle))
    assert list(loaded[0].keys()) == MANIFEST_COLUMNS
    assert loaded[0]["id"] == "abc"


def test_report_aggregation_on_tiny_fixture():
    metrics = [
        {
            "platform": "youtube",
            "country": "JP",
            "label": "top",
            "id": "a",
            "duration_s": 10,
            "shot_count": 4,
            "first_cut_s": 1.0,
            "cuts_first_3s": 1,
            "mean_vol_db": -16,
            "audio_type": "music_or_sfx",
            "has_text_first_3s": False,
            "upload_date": "2023-01-01",
            "era": "old_<=2024",
        },
        {
            "platform": "youtube",
            "country": "JP",
            "label": "under",
            "id": "b",
            "duration_s": 40,
            "shot_count": 2,
            "first_cut_s": 8.0,
            "cuts_first_3s": 0,
            "mean_vol_db": -20,
            "audio_type": "voice_only",
            "has_text_first_3s": True,
            "upload_date": "2026-06-01",
            "era": "new_2025_2026",
        },
    ]
    tags = [
        {"platform": "youtube", "id": "a", "motion_at_0s": "yes"},
        {"platform": "youtube", "id": "b", "motion_at_0s": "no"},
    ]
    report = build_report(metrics, tags)
    by_slice = {(g["platform"], g["country"], g["slice"]): g for g in report["groups"]}
    top = by_slice[("youtube", "JP", "top")]
    under = by_slice[("youtube", "JP", "under")]
    old = by_slice[("youtube", "JP", "old_<=2024")]
    new = by_slice[("youtube", "JP", "new_2025_2026")]
    assert top["n"] == 1 and top["duration_s"] == 10
    assert under["duration_s"] == 40
    assert top["music_sfx_only_share"] == 1.0
    assert under["music_sfx_only_share"] == 0.0
    assert top["cut_le_3s_share"] == 1.0
    assert under["ocr_in_3s_share"] == 1.0
    assert top["motion_by_0_2s_share"] == 1.0
    assert under["motion_by_0_2s_share"] == 0.0
    assert old["n"] == 1 and new["n"] == 1
    assert METRICS_COLUMNS[0] == "platform"


def test_formulas_validate_pass_and_fail(tmp_path):
    good = ROOT / "public" / "data" / "formulas.json"
    payload = validate_formulas(good)
    assert len(payload["formulas"]) == 12
    broken = tmp_path / "bad.json"
    broken.write_text("{\"schema_version\": 1}", encoding="utf-8")
    with pytest.raises((jsonschema.ValidationError, ValueError, json.JSONDecodeError)):
        validate_formulas(broken)


def test_links_csv_infers_platform(tmp_path):
    path = tmp_path / "links.csv"
    path.write_text(
        "url,country\nhttps://www.instagram.com/p/AbC/\nhttps://x.com/user/status/123,US\n",
        encoding="utf-8",
    )
    rows = load_links_csv(path)
    assert rows[0]["platform"] == "instagram"
    assert rows[0]["id"] == "AbC"
    assert rows[1]["platform"] == "x"
    assert rows[1]["country"] == "US"


def test_parse_shorts_search_html_reads_lockup():
    html = (
        'var ytInitialData = {"x":{"shortsLockupViewModel":{'
        '"onTap":{"innertubeCommand":{"reelWatchEndpoint":{"videoId":"abc123"}}},'
        '"overlayMetadata":{"primaryText":{"content":"hello"},'
        '"secondRow":{"metadataParts":[{"text":{"content":"1.2L views · 5 days ago"}}]}}'
        "}}};</script>"
    )
    rows = parse_shorts_search_html(html, "IN", "indian meme shorts")
    assert rows[0]["id"] == "abc123"
    assert rows[0]["views_approx"] == 120_000
    assert rows[0]["age_days"] == 5
