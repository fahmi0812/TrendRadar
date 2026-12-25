"""Beat tracking and scene-cut alignment. CPU-only via librosa."""

from __future__ import annotations

from pathlib import Path

BEAT_SYNC_TOLERANCE_S = 0.08


def beat_sync_stats(
    cut_times_sec: list[float],
    beat_times_sec: list[float],
    tolerance_s: float = BEAT_SYNC_TOLERANCE_S,
) -> dict:
    """Count scene cuts that land within ±tolerance of a detected beat."""
    cuts = [float(t) for t in cut_times_sec or []]
    beats = [float(t) for t in beat_times_sec or []]
    synced = 0
    for cut in cuts:
        if beats and min(abs(cut - beat) for beat in beats) <= tolerance_s + 1e-9:
            synced += 1
    total = len(cuts)
    pct = round(100.0 * synced / total, 2) if total else 0.0
    return {
        "beat_sync_cut_count": synced,
        "total_cuts": total,
        "beat_sync_pct": pct,
        "tolerance_sec": tolerance_s,
    }


def _as_float(value) -> float:
    try:
        if hasattr(value, "__len__") and not isinstance(value, (str, bytes)):
            return float(value[0]) if len(value) else 0.0
        return float(value)
    except (TypeError, ValueError, IndexError):
        return 0.0


def track_beats(wav_path: str | Path) -> dict:
    """Return bpm and beat timestamps from a wav/mp3 path. Empty on failure."""
    path = Path(wav_path)
    empty = {"bpm": None, "beat_times_sec": [], "error": ""}
    if not path.exists() or path.stat().st_size < 100:
        empty["error"] = "missing_audio"
        return empty
    try:
        import librosa
        import numpy as np

        y, sr = librosa.load(str(path), sr=22050, mono=True)
        if y is None or len(y) < sr * 0.4:
            empty["error"] = "audio_too_short"
            return empty
        if float(np.max(np.abs(y))) < 1e-4:
            return {"bpm": None, "beat_times_sec": [], "error": "silent"}
        tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr, units="frames")
        beat_times = librosa.frames_to_time(beat_frames, sr=sr)
        times = [round(float(t), 3) for t in np.atleast_1d(beat_times)]
        bpm = round(_as_float(tempo), 2) if _as_float(tempo) > 0 else None
        return {"bpm": bpm, "beat_times_sec": times, "error": ""}
    except Exception as exc:
        empty["error"] = str(exc)[:200]
        return empty


def analyze_beat_sync(wav_path: str | Path | None, cut_times_sec: list[float]) -> dict:
    tracked = track_beats(wav_path) if wav_path else {"bpm": None, "beat_times_sec": [], "error": "missing_audio"}
    stats = beat_sync_stats(cut_times_sec, tracked.get("beat_times_sec") or [])
    return {
        "bpm": tracked.get("bpm"),
        "beat_times_sec": tracked.get("beat_times_sec") or [],
        "cut_times_sec": [round(float(t), 3) for t in cut_times_sec or []],
        "error": tracked.get("error") or "",
        **stats,
    }
