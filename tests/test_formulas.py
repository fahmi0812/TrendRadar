import csv
import json
from pathlib import Path

import jsonschema
from app import app

ROOT = Path(__file__).resolve().parents[1]
FORMULAS = ROOT / "public" / "data" / "formulas.json"
SCHEMA = ROOT / "schemas" / "formulas.schema.json"
METRICS = ROOT / "public" / "data" / "bedah-metrics.csv"
DOUYIN = ROOT / "public" / "data" / "douyin-hot.csv"


def test_formulas_json_matches_schema_and_contract():
    payload = json.loads(FORMULAS.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    jsonschema.validate(payload, schema)

    assert payload["schema_version"] == 1
    assert payload["sample"] == {"videos": 569, "visual_tagged": 110}
    assert len(payload["findings"]) == 5
    assert len(payload["formulas"]) == 12

    finding_ids = [row["id"] for row in payload["findings"]]
    formula_ids = [row["id"] for row in payload["formulas"]]
    assert finding_ids == ["K01", "K02", "K03", "K04", "K05"]
    assert formula_ids == [f"F{index:02d}" for index in range(1, 13)]
    assert len(set(finding_ids)) == 5
    assert len(set(formula_ids)) == 12

    types = {row["type"] for row in payload["formulas"]}
    assert types == {"evergreen_upgrade", "current", "out_of_box"}
    assert all(row["aspect"] in {"9:16", "16:9"} for row in payload["formulas"])
    assert all(row["audio"] in {"music_sfx", "voiceover", "mixed"} for row in payload["formulas"])
    assert {row["type"] for row in payload["formulas"][:4]} == {"evergreen_upgrade"}
    assert {row["type"] for row in payload["formulas"][4:8]} == {"current"}
    assert {row["type"] for row in payload["formulas"][8:]} == {"out_of_box"}


def test_formula_example_urls_exist_in_metrics_csv():
    payload = json.loads(FORMULAS.read_text(encoding="utf-8"))
    with METRICS.open(encoding="utf-8") as handle:
        by_url = {row["url"]: row for row in csv.DictReader(handle)}
    assert len(by_url) == 569
    for formula in payload["formulas"]:
        for example in formula["examples"]:
            row = by_url[example["url"]]
            views = int(float(row["views"])) if row.get("views") else None
            likes = int(float(row["likes"])) if row.get("likes") else None
            assert example["views"] == views
            assert example["likes"] == likes


def test_flask_serves_bedah_files():
    client = app.test_client()
    formulas = client.get("/data/formulas.json")
    assert formulas.status_code == 200
    assert formulas.json["schema_version"] == 1
    assert len(formulas.json["formulas"]) == 12

    metrics = client.get("/data/bedah-metrics.csv")
    assert metrics.status_code == 200
    assert metrics.data.splitlines()[0].startswith(b"platform,country,label")
    assert len(metrics.data.splitlines()) == 570

    hot = client.get("/data/douyin-hot.csv")
    assert hot.status_code == 200
    assert b"douyin,CN,1," in hot.data
    assert len(hot.data.splitlines()) == 49

    home = client.get("/")
    assert b"formulas.json" not in home.data
    assert b"Bedah Formula" not in home.data


def test_douyin_hot_csv_has_48_topics():
    with DOUYIN.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 48
    assert all(row["platform"] == "douyin" and row["country"] == "CN" for row in rows)
