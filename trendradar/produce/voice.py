"""Narration via edge-tts, with a silent timed fallback."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from pathlib import Path

VOICES = {
    ("id", "male"): "id-ID-ArdiNeural",
    ("id", "female"): "id-ID-GadisNeural",
    ("en", "male"): "en-US-AndrewNeural",
    ("en", "female"): "en-US-JennyNeural",
}


def pick_voice(lang: str, gender: str = "male") -> str:
    key_lang = "en" if str(lang).lower().startswith("en") else "id"
    key_gender = "female" if str(gender).lower().startswith("f") else "male"
    return VOICES[(key_lang, key_gender)]


def _ffprobe_duration(path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(result.stdout.strip() or 0)


def _estimate_words(text: str, duration: float) -> list[dict]:
    words = [part for part in text.split() if part]
    if not words:
        return []
    slot = duration / len(words)
    timings = []
    cursor = 0.0
    for word in words:
        timings.append({"text": word, "start_s": round(cursor, 3), "end_s": round(cursor + slot, 3)})
        cursor += slot
    return timings


def _write_silence(path: Path, duration: float) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=24000:cl=mono",
            "-t",
            f"{duration:.2f}",
            "-q:a",
            "9",
            "-acodec",
            "libmp3lame",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


async def _edge_tts_save(text: str, voice: str, audio_path: Path) -> list[dict]:
    import edge_tts

    communicate = edge_tts.Communicate(text, voice)
    words: list[dict] = []
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    with audio_path.open("wb") as fh:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                fh.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = float(chunk.get("offset") or 0) / 10_000_000
                dur = float(chunk.get("duration") or 0) / 10_000_000
                words.append(
                    {
                        "text": chunk.get("text") or "",
                        "start_s": round(start, 3),
                        "end_s": round(start + dur, 3),
                    }
                )
    return words


def _fit_duration(audio_path: Path, duration: float) -> float:
    """Keep narration inside the 15–20s short-form window."""
    target = duration
    tempo = 1.0
    if duration > 20.0:
        tempo = min(1.5, duration / 18.6)
        target = min(20.0, duration / tempo)
    elif duration < 15.0:
        target = 16.0
    if abs(tempo - 1.0) < 0.02 and duration >= 15.0:
        return duration
    fitted = audio_path.with_name("voice_fit.mp3")
    filters = []
    if tempo > 1.02:
        filters.append(f"atempo={tempo:.3f}")
    filters.append("apad")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(audio_path),
            "-filter:a",
            ",".join(filters),
            "-t",
            f"{target:.2f}",
            str(fitted),
        ],
        check=True,
        capture_output=True,
    )
    fitted.replace(audio_path)
    return _ffprobe_duration(audio_path)


def synthesize_narration(
    text: str,
    out_dir: Path,
    *,
    lang: str = "id",
    gender: str = "male",
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    audio_path = out_dir / "voice.mp3"
    voice = pick_voice(lang, gender)
    words: list[dict] = []
    engine = "fallback"
    error = None

    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg is required to produce audio")

    try:
        import edge_tts  # noqa: F401

        last_error = None
        for attempt in range(3):
            try:
                if audio_path.exists():
                    audio_path.unlink()
                words = asyncio.run(_edge_tts_save(text, voice, audio_path))
                if not audio_path.exists() or audio_path.stat().st_size < 200:
                    raise RuntimeError("edge-tts wrote an empty file")
                engine = "edge-tts"
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                if attempt < 2:
                    import time

                    time.sleep(1.2 * (attempt + 1))
        if last_error is not None:
            raise last_error
    except Exception as exc:  # offline, missing package, or service error
        error = str(exc)
        duration = max(15.0, min(20.0, 0.38 * max(1, len(text.split()))))
        _write_silence(audio_path, duration)
        words = _estimate_words(text, duration)
        engine = "fallback"
        voice = "silence"

    duration = _ffprobe_duration(audio_path)
    fitted = _fit_duration(audio_path, duration)
    if duration > 0 and abs(fitted - duration) > 0.05:
        scale = fitted / duration
        words = [
            {
                "text": row["text"],
                "start_s": round(float(row["start_s"]) * scale, 3),
                "end_s": round(float(row["end_s"]) * scale, 3),
            }
            for row in words
        ]
    duration = fitted
    if not words:
        words = _estimate_words(text, duration)
    payload = {
        "engine": engine,
        "voice": voice,
        "audio": str(audio_path),
        "duration_s": round(duration, 3),
        "words": words,
        "error": error,
    }
    (out_dir / "voice_timing.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def retime_scenes(script: dict, voice: dict) -> dict:
    """Stretch or shrink scene windows so they cover the narration length."""
    scenes = [dict(scene) for scene in script.get("scenes") or []]
    if not scenes:
        return script
    target = float(voice.get("duration_s") or 0) or float(script.get("duration_target_s") or 17)
    target = max(15.0, min(20.0, target if target >= 10 else 16.0))
    each = target / len(scenes)
    # Keep the fast-cut rhythm even after voice fitting.
    each = min(2.5, max(1.5, each))
    cursor = 0.0
    for scene in scenes:
        scene["duration_s"] = round(each, 2)
        scene["start_s"] = round(cursor, 2)
        cursor += each
    drift = round(target - cursor, 2)
    scenes[-1]["duration_s"] = round(min(2.5, max(1.5, scenes[-1]["duration_s"] + drift)), 2)
    updated = dict(script)
    updated["scenes"] = scenes
    updated["duration_target_s"] = round(sum(scene["duration_s"] for scene in scenes), 2)
    return updated
