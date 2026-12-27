"""Build a 15–20s shotlist from an opportunity plus formula rules."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

TARGET_MIN_S = 15.0
TARGET_MAX_S = 20.0
SCENE_MIN_S = 1.5
SCENE_MAX_S = 2.5


def _clip_caption(text: str, max_words: int = 6) -> str:
    words = [part for part in re.split(r"\s+", (text or "").strip()) if part]
    return " ".join(words[:max_words])


def _english_query(topic: str, extra: str) -> str:
    cleaned = re.sub(r"[#]+", " ", topic or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip() or "lifestyle"
    return f"{cleaned} {extra}".strip()


def _scene_durations(count: int, first_cut: float) -> list[float]:
    first = min(SCENE_MAX_S, max(SCENE_MIN_S, float(first_cut or 2.2)))
    remaining = count - 1
    target = 17.2
    leftover = max(remaining * SCENE_MIN_S, target - first)
    each = leftover / remaining if remaining else 0
    each = min(SCENE_MAX_S, max(SCENE_MIN_S, each))
    durations = [round(first, 2)] + [round(each, 2)] * remaining
    total = sum(durations)
    if total < TARGET_MIN_S and durations:
        durations[-1] = round(min(SCENE_MAX_S, durations[-1] + (TARGET_MIN_S - total)), 2)
    if sum(durations) > TARGET_MAX_S:
        scale = TARGET_MAX_S / sum(durations)
        durations = [round(min(SCENE_MAX_S, max(SCENE_MIN_S, value * scale)), 2) for value in durations]
    return durations


def _stamp_timeline(scenes: list[dict]) -> list[dict]:
    cursor = 0.0
    stamped = []
    for index, scene in enumerate(scenes, start=1):
        duration = float(scene.get("duration_s") or 2.0)
        duration = min(SCENE_MAX_S, max(SCENE_MIN_S, duration))
        item = dict(scene)
        item["id"] = index
        item["start_s"] = round(cursor, 2)
        item["duration_s"] = round(duration, 2)
        item["caption"] = _clip_caption(str(item.get("caption") or item.get("narration") or ""), 6 if cursor < 3 else 8)
        stamped.append(item)
        cursor += duration
    return stamped


def template_script(
    opportunity: dict,
    formula: dict,
    formulas_payload: dict,
    *,
    lang: str = "id",
) -> dict:
    topic = str(opportunity.get("topic") or "tren hari ini").strip()
    lang = "en" if str(lang).lower().startswith("en") else "id"
    # 1.5–2.5s cuts need 8 scenes to land inside the 15–20s window.
    shots = 8
    first_cut = float(formula.get("first_cut_s") or 2.2)
    durations = _scene_durations(shots, first_cut)

    if lang == "id":
        hook = f"99% belum tahu trik {topic}."
        lines = [
            (hook, "99% gak tau", "close up hands surprising reveal"),
            (f"{topic} ramai, celahnya sepi.", "celah masih sepi", "crowd phone scrolling night"),
            ("Langsung tunjukkan hasilnya.", "tunjukkan hasil", "finished result close up"),
            ("Demo cepat, tanpa basa-basi.", "demo cepat", "hands demo tutorial fast"),
            ("Before-after dalam sekejap.", "before after", "before after transformation"),
            ("Ini hasil akhirnya.", "hasil akhir", "satisfying final result"),
            ("Coba hari ini juga.", "coba hari ini", "person smiling success outdoor"),
            ("Simpan biar nggak lupa.", "simpan dulu", "bookmark save phone screen"),
        ]
    else:
        hook = f"99 percent miss this {topic} trick."
        lines = [
            (hook, "99% miss this", "close up hands surprising reveal"),
            (f"{topic} is hot. The gap is quiet.", "still quiet", "crowd phone scrolling night"),
            ("Show the result immediately.", "show result", "finished result close up"),
            ("Skip the intro. Demo fast.", "demo fast", "hands demo tutorial fast"),
            ("Before and after, one beat.", "before after", "before after transformation"),
            ("The payoff lands here.", "the payoff", "satisfying final result"),
            ("Try it today.", "try today", "person smiling success outdoor"),
            ("Save this for later.", "save this", "bookmark save phone screen"),
        ]

    scenes = []
    for index in range(shots):
        narration, caption, query_tail = lines[index]
        scene = {
            "narration": narration,
            "caption": caption,
            "broll_query": _english_query(topic, query_tail),
            "duration_s": durations[index],
            "motion": "push_in" if index == 0 else "cut",
        }
        if index == 0 or index == shots - 2:
            scene["sfx"] = "bell_chime"
        scenes.append(scene)

    scenes = _stamp_timeline(scenes)
    narration = " ".join(scene["narration"] for scene in scenes)
    return {
        "topic": topic,
        "topic_key": opportunity.get("topic_key"),
        "country": opportunity.get("country"),
        "lang": lang,
        "formula_id": formula.get("id"),
        "formula_name": formula.get("name"),
        "hook_0_3s": hook,
        "narration": narration,
        "duration_target_s": round(sum(scene["duration_s"] for scene in scenes), 2),
        "scenes": scenes,
        "formula_rules": {
            "hook_0_3s": formula.get("hook_0_3s"),
            "structure": formula.get("structure"),
            "on_screen_text": formula.get("on_screen_text"),
            "first_cut_s": formula.get("first_cut_s"),
            "motion_by_0_2s": formula.get("motion_by_0_2s"),
        },
        "avoided_anti_patterns": list(formulas_payload.get("anti_patterns") or []),
        "findings_applied": ["K02", "K04"],
        "source": "template",
        "opportunity": {
            "period_type": opportunity.get("period_type"),
            "period_key": opportunity.get("period_key"),
            "score": opportunity.get("score"),
            "hot_platforms": opportunity.get("hot_platforms"),
            "quiet_platforms": opportunity.get("quiet_platforms"),
            "fallback_country": opportunity.get("fallback_country", False),
        },
    }


def _extract_json(text: str) -> dict:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?", "", raw).strip()
        raw = re.sub(r"```$", "", raw).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("LLM response did not contain JSON")
    payload = json.loads(raw[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("LLM JSON must be an object")
    return payload


def _normalize_llm_script(payload: dict, fallback: dict) -> dict:
    scenes_in = payload.get("scenes") or []
    if not isinstance(scenes_in, list) or len(scenes_in) < 4:
        raise ValueError("LLM shotlist needs at least 4 scenes")
    scenes = []
    for row in scenes_in[:8]:
        if not isinstance(row, dict):
            continue
        scenes.append(
            {
                "narration": str(row.get("narration") or row.get("caption") or "").strip(),
                "caption": str(row.get("caption") or row.get("narration") or "").strip(),
                "broll_query": str(row.get("broll_query") or fallback["topic"]).strip(),
                "duration_s": float(row.get("duration_s") or 2.0),
                "motion": str(row.get("motion") or "cut"),
                "sfx": row.get("sfx"),
            }
        )
    scenes = [scene for scene in scenes if scene["narration"]]
    if len(scenes) < 4:
        raise ValueError("LLM scenes missing narration")
    scenes = _stamp_timeline(scenes)
    if scenes:
        scenes[0]["motion"] = "push_in"
        scenes[0]["sfx"] = scenes[0].get("sfx") or "bell_chime"
    script = dict(fallback)
    script.update(
        {
            "hook_0_3s": str(payload.get("hook_0_3s") or scenes[0]["narration"]),
            "narration": " ".join(scene["narration"] for scene in scenes),
            "duration_target_s": round(sum(scene["duration_s"] for scene in scenes), 2),
            "scenes": scenes,
            "source": "llm",
        }
    )
    return script


def llm_script(
    opportunity: dict,
    formula: dict,
    formulas_payload: dict,
    *,
    lang: str = "id",
) -> dict | None:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        return None
    fallback = template_script(opportunity, formula, formulas_payload, lang=lang)
    base = (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("OPENAI_MODEL") or "gpt-4o-mini"
    language = "Indonesian" if fallback["lang"] == "id" else "English"
    prompt = {
        "topic": fallback["topic"],
        "country": fallback["country"],
        "language": language,
        "formula": {
            "id": formula.get("id"),
            "name": formula.get("name"),
            "hook_0_3s": formula.get("hook_0_3s"),
            "structure": formula.get("structure"),
            "on_screen_text": formula.get("on_screen_text"),
            "duration_s": formula.get("duration_s"),
            "first_cut_s": formula.get("first_cut_s"),
            "shots": formula.get("shots"),
        },
        "anti_patterns": formulas_payload.get("anti_patterns"),
        "findings": [
            {"id": row.get("id"), "text": row.get("text")}
            for row in (formulas_payload.get("findings") or [])
            if row.get("id") in {"K02", "K04"}
        ],
        "requirements": {
            "duration_s": "15-20",
            "scene_duration_s": "1.5-2.5",
            "captions": "short, no wall of text in first 3 seconds",
            "broll_query": "English stock-search keywords",
            "sfx": "optional sparse bell_chime on hook or reveal",
        },
    }
    body = {
        "model": model,
        "temperature": 0.4,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You write vertical short-form shotlists. Return JSON only with keys "
                    "hook_0_3s, scenes[{narration, caption, broll_query, duration_s, sfx}]. "
                    "Keep narration concise for 15-20 seconds total."
                ),
            },
            {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
        ],
    }
    request = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            payload = json.loads(response.read().decode("utf-8"))
        content = payload["choices"][0]["message"]["content"]
        return _normalize_llm_script(_extract_json(content), fallback)
    except (urllib.error.URLError, urllib.error.HTTPError, KeyError, IndexError, ValueError, TimeoutError, json.JSONDecodeError):
        return None


def build_script(
    opportunity: dict,
    formula: dict,
    formulas_payload: dict,
    *,
    lang: str = "id",
) -> dict:
    generated = llm_script(opportunity, formula, formulas_payload, lang=lang)
    if generated:
        return generated
    return template_script(opportunity, formula, formulas_payload, lang=lang)


def validate_script(script: dict[str, Any]) -> None:
    scenes = script.get("scenes") or []
    if len(scenes) < 4:
        raise ValueError("shotlist needs at least 4 scenes")
    if not script.get("hook_0_3s"):
        raise ValueError("shotlist missing hook_0_3s")
    total = 0.0
    for scene in scenes:
        duration = float(scene.get("duration_s") or 0)
        if duration < 1.2 or duration > 3.0:
            raise ValueError(f"scene duration out of range: {duration}")
        if not scene.get("broll_query"):
            raise ValueError("scene missing broll_query")
        total += duration
    if total < 10 or total > 25:
        raise ValueError(f"shotlist duration {total} outside 10-25s")
