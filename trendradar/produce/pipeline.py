"""End-to-end produce: select, script, voice, b-roll, assemble."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from trendradar.produce.assemble import assemble_video, probe
from trendradar.produce.broll import fetch_scene_clip
from trendradar.produce.paths import DEFAULT_OUTPUT_ROOT
from trendradar.produce.script import build_script, validate_script
from trendradar.produce.select import load_formulas, load_opportunities, select_formula, select_opportunity
from trendradar.produce.voice import retime_scenes, synthesize_narration


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "topic").strip()).strip("-").lower()
    return slug[:40] or "topic"


def run_produce(
    *,
    country: str = "ID",
    topic: str | None = None,
    formula: str = "F04",
    lang: str = "id",
    broll_dir: str | None = None,
    output_dir: str | None = None,
    dry_run: bool = False,
) -> dict:
    formulas_payload = load_formulas()
    opportunities = load_opportunities()
    chosen = select_opportunity(opportunities, country=country, topic=topic)
    chosen_formula = select_formula(formulas_payload, formula, chosen.get("country") or country)
    script = build_script(chosen, chosen_formula, formulas_payload, lang=lang)
    validate_script(script)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = Path(output_dir) if output_dir else DEFAULT_OUTPUT_ROOT / f"{stamp}-{_slug(script['topic'])}"
    out.mkdir(parents=True, exist_ok=True)
    script_path = out / "script.json"
    script_path.write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")

    if dry_run:
        manifest = {
            "dry_run": True,
            "script": str(script_path),
            "topic": script["topic"],
            "country": script["country"],
            "formula_id": script["formula_id"],
            "scenes": len(script["scenes"]),
            "duration_target_s": script["duration_target_s"],
        }
        (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"dry-run script={script_path}", flush=True)
        return manifest

    voice = synthesize_narration(script["narration"], out, lang=lang)
    script = retime_scenes(script, voice)
    script_path.write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")

    used: set[str] = set()
    last_path = None
    scene_files: list[Path] = []
    broll_rows = []
    bank = Path(broll_dir) if broll_dir else None
    for index, scene in enumerate(script["scenes"]):
        dest = out / "work" / f"broll_{index:02d}.mp4"
        row = fetch_scene_clip(
            scene,
            dest,
            used=used,
            broll_dir=bank,
            last_path=last_path,
            index=index,
        )
        scene_files.append(Path(row["path"]))
        last_path = row["path"]
        broll_rows.append(row)

    video_path = assemble_video(script, scene_files, Path(voice["audio"]), out)
    info = probe(video_path)
    video_stream = next(stream for stream in info["streams"] if stream.get("codec_type") == "video")
    audio_stream = next((stream for stream in info["streams"] if stream.get("codec_type") == "audio"), None)
    duration = float(info.get("format", {}).get("duration") or 0)
    manifest = {
        "dry_run": False,
        "video": str(video_path),
        "script": str(script_path),
        "topic": script["topic"],
        "country": script["country"],
        "lang": script["lang"],
        "formula_id": script["formula_id"],
        "formula_name": script["formula_name"],
        "script_source": script.get("source"),
        "voice_engine": voice.get("engine"),
        "voice": voice.get("voice"),
        "width": int(video_stream.get("width") or 0),
        "height": int(video_stream.get("height") or 0),
        "duration_s": round(duration, 3),
        "has_audio": bool(audio_stream),
        "broll": broll_rows,
        "findings_encoded": ["K02", "K04"],
        "output_dir": str(out),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"produced {video_path} {manifest['width']}x{manifest['height']} "
        f"{manifest['duration_s']}s formula={manifest['formula_id']} topic={manifest['topic']}",
        flush=True,
    )
    return manifest
