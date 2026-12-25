"""Stage C: audio separation, SFX tags, beat-sync, heuristic VFX, optional AudD."""

from __future__ import annotations

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import jsonschema

from trendradar.bedah.analyze import SCENE_DEBOUNCE_S, SCENE_FPS, SCENE_THR, resolve_mp4, run_cmd
from trendradar.bedah.beats import analyze_beat_sync
from trendradar.bedah.separate import separate_video, stem_dir
from trendradar.bedah.sfx import summarize_sfx, tag_sfx
from trendradar.bedah.song import recognize_song, skipped_payload
from trendradar.bedah.vfx import detect_vfx, summarize_vfx

SCHEMA_VERSION = 1
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "audio_vfx.schema.json"


def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def validate_audio_vfx(payload: dict) -> dict:
    jsonschema.validate(payload, load_schema())
    return payload


def result_path(out_dir: Path, key: str) -> Path:
    return Path(out_dir) / "audio_vfx" / f"{key}.json"


def load_cached_result(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        return None
    if payload.get("status") not in {"ok", "error", "missing_file", "skipped"}:
        return None
    return payload


def detect_cut_times(mp4: Path) -> list[float]:
    """Fine cuts for beat-sync. Layer-1 still uses the original fps=5 detector."""
    try:
        import cv2
        import numpy as np

        cap = cv2.VideoCapture(str(mp4))
        if cap.isOpened():
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0) or 25.0
            step = max(1, int(round(fps / 12.0)))
            prev = None
            idx = 0
            cuts = []
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if idx % step == 0:
                    small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
                    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                    if prev is not None:
                        mae = float(np.mean(np.abs(gray.astype(np.float32) - prev.astype(np.float32))))
                        t = idx / fps
                        lum = float(np.mean(gray) / 255.0)
                        prev_lum = float(np.mean(prev) / 255.0)
                        flash = lum >= 0.90 or prev_lum >= 0.90
                        if (not flash) and mae >= 22.0 and (not cuts or (t - cuts[-1]) >= SCENE_DEBOUNCE_S):
                            cuts.append(round(t, 3))
                    prev = gray
                idx += 1
            cap.release()
            if cuts or idx > 0:
                return cuts
    except Exception:
        pass
    try:
        scene = run_cmd(
            [
                "ffmpeg",
                "-hide_banner",
                "-threads",
                "1",
                "-i",
                str(mp4),
                "-an",
                "-vf",
                f"fps={SCENE_FPS},scale=240:-2,select='gt(scene,{SCENE_THR})',showinfo",
                "-f",
                "null",
                "-",
            ],
            timeout=90,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    cuts = []
    for line in scene.stderr.splitlines():
        if "pts_time:" not in line:
            continue
        match = re.search(r"pts_time:([0-9.]+)", line)
        if not match:
            continue
        t = float(match.group(1))
        if not cuts or (t - cuts[-1]) >= SCENE_DEBOUNCE_S:
            cuts.append(round(t, 2))
    return cuts


def empty_result(key: str, status: str = "ok", error: str = "") -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "key": key,
        "status": status,
        "error": error,
        "audio_separation": {
            "enabled": False,
            "model": "htdemucs",
            "strategy": "",
            "cached": False,
            "device": "cpu",
            "stems": {},
            "skipped_reason": None,
            "error": "",
        },
        "sfx_events": [],
        "sfx_summary": summarize_sfx([], 0.0),
        "beat_sync": {
            "bpm": None,
            "beat_times_sec": [],
            "cut_times_sec": [],
            "beat_sync_cut_count": 0,
            "total_cuts": 0,
            "beat_sync_pct": 0.0,
            "tolerance_sec": 0.08,
            "error": "",
        },
        "vfx_events": [],
        "vfx_summary": summarize_vfx([], 0.0),
        "song_recognition": skipped_payload(),
    }


def flatten_metrics(payload: dict) -> dict:
    sfx = payload.get("sfx_summary") or {}
    beat = payload.get("beat_sync") or {}
    vfx = payload.get("vfx_summary") or {}
    song = payload.get("song_recognition") or {}
    top_sfx = ""
    cats = sfx.get("top_categories") or []
    if cats:
        top_sfx = cats[0].get("category") or ""
    counts = vfx.get("counts") or {}
    top_vfx = ""
    if counts:
        top_vfx = max(counts, key=lambda name: counts.get(name) or 0)
        if not counts.get(top_vfx):
            top_vfx = ""
    return {
        "audio_vfx_status": payload.get("status") or "",
        "sfx_count": sfx.get("total_sfx"),
        "sfx_density_per_sec": sfx.get("sfx_density_per_sec"),
        "hook_sfx_hits": sfx.get("hook_window_sfx_hits"),
        "top_sfx_category": top_sfx,
        "bpm": beat.get("bpm"),
        "beat_sync_pct": beat.get("beat_sync_pct"),
        "beat_sync_cut_count": beat.get("beat_sync_cut_count"),
        "vfx_count": vfx.get("total"),
        "vfx_density_per_min": vfx.get("density_per_min"),
        "top_vfx_type": top_vfx,
        "song_title": song.get("title") or "",
        "song_artist": song.get("artist") or "",
    }


def process_one(
    row: dict,
    library: Path,
    out_dir: Path,
    stage_a: dict,
    *,
    force: bool = False,
    skip_separation: bool = False,
    skip_sfx: bool = False,
    skip_vfx: bool = False,
    skip_song: bool = False,
) -> dict:
    from trendradar.bedah.analyze import _key

    key = _key(row)
    dest = result_path(out_dir, key)
    if not force:
        cached = load_cached_result(dest)
        if cached:
            return cached
    mp4 = resolve_mp4(library, row)
    payload = empty_result(key)
    if not mp4.exists():
        payload["status"] = "missing_file"
        payload["error"] = "mp4 not found"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return payload
    try:
        a = stage_a or {}
        duration = a.get("duration_s")
        has_audio = bool(a.get("has_audio"))
        if a.get("status") == "error" or not duration:
            payload["status"] = "error"
            payload["error"] = a.get("error") or "unreadable_video"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return payload
        cut_times = detect_cut_times(mp4)
        if not cut_times and isinstance(a.get("cut_times_sec"), list):
            cut_times = a.get("cut_times_sec")
        payload["beat_sync"]["cut_times_sec"] = cut_times
        payload["beat_sync"]["total_cuts"] = len(cut_times)

        mix_wav = Path(out_dir) / "tmp" / "mix" / f"{key}.wav"
        stems = stem_dir(out_dir, key)
        sep = {
            "enabled": False,
            "model": "htdemucs",
            "strategy": "",
            "cached": False,
            "device": "cpu",
            "stems": {},
            "skipped_reason": "no_audio" if not has_audio else "skipped",
            "error": "",
        }
        if has_audio and not skip_separation:
            sep = separate_video(mp4, mix_wav, stems, force=force)
        elif has_audio and skip_separation:
            sep["skipped_reason"] = "skip_separation"
            if mix_wav.exists() or extract_mix_fallback(mp4, mix_wav):
                sep["stems"] = {"mix": str(mix_wav)}
        payload["audio_separation"] = sep

        sfx_wav = None
        music_wav = None
        stem_map = sep.get("stems") or {}
        if stem_map.get("sfx"):
            sfx_wav = Path(stem_map["sfx"])
        if stem_map.get("music"):
            music_wav = Path(stem_map["music"])
        if sfx_wav is None and mix_wav.exists():
            sfx_wav = mix_wav
        if music_wav is None and mix_wav.exists():
            music_wav = mix_wav
        if music_wav is None and has_audio:
            if extract_mix_fallback(mp4, mix_wav):
                music_wav = mix_wav
                sfx_wav = sfx_wav or mix_wav

        if skip_sfx or not has_audio:
            payload["sfx_events"] = []
            payload["sfx_summary"] = summarize_sfx([], float(duration or 0.0))
        else:
            tagged = tag_sfx(sfx_wav, duration_s=duration)
            payload["sfx_events"] = tagged.get("events") or []
            payload["sfx_summary"] = tagged.get("summary") or summarize_sfx([], float(duration or 0.0))

        beat_src = music_wav if music_wav and Path(music_wav).exists() else (mix_wav if mix_wav.exists() else None)
        payload["beat_sync"] = analyze_beat_sync(beat_src, cut_times)

        if skip_vfx:
            payload["vfx_events"] = []
            payload["vfx_summary"] = summarize_vfx([], float(duration or 0.0))
        else:
            vfx = detect_vfx(mp4, cut_times, duration_s=duration)
            payload["vfx_events"] = vfx.get("events") or []
            payload["vfx_summary"] = vfx.get("summary") or summarize_vfx([], float(duration or 0.0))

        song_src = music_wav if music_wav and Path(music_wav).exists() else mix_wav
        if skip_song:
            payload["song_recognition"] = {"enabled": False, "skipped_reason": "skip_song"}
        else:
            payload["song_recognition"] = recognize_song(song_src, clip_dir=Path(out_dir) / "tmp" / "audd")

        payload["status"] = "ok"
        validate_audio_vfx(payload)
    except Exception as exc:
        payload["status"] = "error"
        payload["error"] = str(exc)[:200]
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def extract_mix_fallback(mp4: Path, mix_wav: Path) -> bool:
    from trendradar.bedah.separate import extract_mix_wav

    return extract_mix_wav(mp4, mix_wav)


def run_audio_vfx(
    rows: list[dict],
    library: Path,
    out_dir: Path,
    stage_a: dict,
    *,
    workers: int = 1,
    force: bool = False,
    skip_separation: bool = False,
    skip_sfx: bool = False,
    skip_vfx: bool = False,
    skip_song: bool = False,
) -> dict:
    from trendradar.bedah.analyze import _key

    out_dir = Path(out_dir)
    (out_dir / "audio_vfx").mkdir(parents=True, exist_ok=True)
    done = {}
    todo = []
    for row in rows:
        key = _key(row)
        cached = None if force else load_cached_result(result_path(out_dir, key))
        if cached:
            done[key] = cached
        else:
            todo.append(row)
    if not todo:
        print(f"[Stage C] all {len(rows)} already done", flush=True)
        return done
    print(f"[Stage C] {len(todo)} videos (audio/VFX)", flush=True)
    workers = max(1, int(workers or 1))

    def _run(row):
        return process_one(
            row,
            library,
            out_dir,
            stage_a.get(_key(row), {}),
            force=force,
            skip_separation=skip_separation,
            skip_sfx=skip_sfx,
            skip_vfx=skip_vfx,
            skip_song=skip_song,
        )

    if workers == 1:
        for row in todo:
            res = _run(row)
            done[res["key"]] = res
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(_run, row): row for row in todo}
            for fut in as_completed(futs):
                try:
                    res = fut.result()
                except Exception as exc:
                    row = futs[fut]
                    key = _key(row)
                    res = empty_result(key, status="error", error=str(exc)[:200])
                    dest = result_path(out_dir, key)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                done[res["key"]] = res
    ok = sum(1 for item in done.values() if item.get("status") == "ok")
    print(f"[Stage C] done ok={ok}/{len(rows)}", flush=True)
    return done
