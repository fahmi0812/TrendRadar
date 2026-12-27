"""Pick an opportunity and a short-video formula."""

from __future__ import annotations

import json
from pathlib import Path

from trendradar.produce.paths import FORMULAS_PATH, OPPORTUNITIES_PATH


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_formulas(path: Path | None = None) -> dict:
    return load_json(path or FORMULAS_PATH)


def load_opportunities(path: Path | None = None) -> list[dict]:
    payload = load_json(path or OPPORTUNITIES_PATH)
    if not isinstance(payload, list):
        raise ValueError("opportunities.json must be a list")
    return payload


def _latest_key(rows: list[dict], period_type: str) -> str | None:
    keys = [row.get("period_key") or "" for row in rows if row.get("period_type") == period_type]
    keys = [key for key in keys if key]
    return max(keys) if keys else None


def _rank_rows(rows: list[dict]) -> list[dict]:
    week_key = _latest_key(rows, "week")
    month_key = _latest_key(rows, "month")
    preferred: list[dict] = []
    if week_key:
        preferred = [row for row in rows if row.get("period_type") == "week" and row.get("period_key") == week_key]
    if not preferred and month_key:
        preferred = [row for row in rows if row.get("period_type") == "month" and row.get("period_key") == month_key]
    if not preferred:
        preferred = list(rows)
    return sorted(preferred, key=lambda row: float(row.get("score") or 0), reverse=True)


def select_opportunity(
    opportunities: list[dict],
    *,
    country: str = "ID",
    topic: str | None = None,
) -> dict:
    country = (country or "ID").upper()
    topic_query = (topic or "").strip()

    def matches_topic(row: dict) -> bool:
        if not topic_query:
            return True
        needle = topic_query.casefold()
        return needle in {
            str(row.get("topic") or "").casefold(),
            str(row.get("topic_key") or "").casefold(),
        } or needle in str(row.get("topic") or "").casefold()

    country_rows = [row for row in opportunities if str(row.get("country") or "").upper() == country]
    ranked = _rank_rows([row for row in country_rows if matches_topic(row)])
    used_country = country
    fallback = False

    if not ranked and country != "WW":
        ww_rows = [row for row in opportunities if str(row.get("country") or "").upper() == "WW"]
        ranked = _rank_rows([row for row in ww_rows if matches_topic(row)])
        used_country = "WW"
        fallback = True

    if topic_query and not ranked:
        return {
            "period_type": "custom",
            "period_key": "custom",
            "topic_key": topic_query.casefold(),
            "topic": topic_query,
            "country": used_country if ranked else country,
            "hot_platforms": [],
            "quiet_platforms": [],
            "score": 0,
            "fallback_country": fallback,
            "custom_topic": True,
        }

    if not ranked:
        raise ValueError(f"no opportunities for country {country} or WW")

    chosen = dict(ranked[0])
    chosen["fallback_country"] = fallback
    chosen["custom_topic"] = bool(topic_query) and chosen.get("topic") != topic_query and chosen.get("topic_key") != topic_query.casefold()
    if topic_query and not chosen.get("custom_topic"):
        chosen["custom_topic"] = False
    if topic_query:
        # Keep the user's wording when they overrode the topic.
        if chosen.get("topic_key") != topic_query.casefold() and chosen.get("topic", "").casefold() != topic_query.casefold():
            chosen["topic"] = topic_query
            chosen["topic_key"] = topic_query.casefold()
            chosen["custom_topic"] = True
    return chosen


def formula_by_id(formulas_payload: dict, formula_id: str) -> dict:
    wanted = formula_id.strip().upper()
    for row in formulas_payload.get("formulas") or []:
        if str(row.get("id") or "").upper() == wanted:
            return row
    raise ValueError(f"unknown formula {formula_id}")


def best_fit_formula(formulas_payload: dict, country: str) -> dict:
    country = (country or "ID").upper()
    scored: list[tuple[float, dict]] = []
    for row in formulas_payload.get("formulas") or []:
        score = 0.0
        if row.get("aspect") == "9:16":
            score += 3
        duration = (row.get("duration_s") or {}).get("target") or 0
        if 15 <= float(duration) <= 20:
            score += 3
        elif 12 <= float(duration) <= 22:
            score += 1
        markets = [str(item).upper() for item in (row.get("markets") or [])]
        if country in markets:
            score += 3
        elif "GLOBAL" in markets:
            score += 1
        if row.get("narration"):
            score += 1
        if row.get("motion_by_0_2s"):
            score += 1
        scored.append((score, row))
    if not scored:
        raise ValueError("formulas.json has no formulas")
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[0][1]


def select_formula(formulas_payload: dict, formula: str | None, country: str) -> dict:
    raw = (formula or "F04").strip()
    if raw.lower() in {"auto", "best", "best-fit", "best_fit"}:
        return best_fit_formula(formulas_payload, country)
    try:
        return formula_by_id(formulas_payload, raw)
    except ValueError:
        if raw.upper() == "F04":
            return best_fit_formula(formulas_payload, country)
        raise
