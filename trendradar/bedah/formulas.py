"""Validate and publish formulas.json. No extra bedah deps."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import jsonschema

from trendradar.config import PUBLIC_DIR

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "schemas" / "formulas.schema.json"


def load_schema() -> dict:
    return json.loads(SCHEMA.read_text(encoding="utf-8"))


def validate_formulas(path: str | Path) -> dict:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    jsonschema.validate(payload, load_schema())
    ids = [row["id"] for row in payload.get("formulas") or []]
    if len(ids) != 12 or len(set(ids)) != 12:
        raise ValueError("formulas.json must contain 12 unique formula ids")
    findings = [row["id"] for row in payload.get("findings") or []]
    if len(findings) != 5 or len(set(findings)) != 5:
        raise ValueError("formulas.json must contain 5 unique finding ids")
    return payload


def publish_formulas(path: str | Path) -> Path:
    payload = validate_formulas(path)
    dest = PUBLIC_DIR / "data" / "formulas.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, dest)
    from trendradar.db import connect
    from trendradar.export import export_dashboard

    conn = connect()
    try:
        export_dashboard(conn)
    finally:
        conn.close()
    print(f"published {dest} formulas={len(payload['formulas'])}", flush=True)
    return dest
