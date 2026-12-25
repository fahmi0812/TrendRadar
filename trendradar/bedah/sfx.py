"""YAMNet SFX tagging on the residual/SFX stem. CPU ONNX, no paid API."""

from __future__ import annotations

import csv
import hashlib
import os
import threading
from collections import Counter
from pathlib import Path
from urllib.request import urlretrieve

YAMNET_URL = "https://huggingface.co/mydubber-org/yamnet-onnx/resolve/main/yamnet.onnx"
YAMNET_SHA256 = "844ee869ca5426d12c6aa1876280c40099487bda74827da1ccbeeaffbe7143dd"
YAMNET_SR = 16000
FRAME_HOP_S = 0.48
SFX_MIN_CONF = 0.12
HOOK_WINDOW_S = 3.0
CLASS_MAP_PATH = Path(__file__).resolve().parent / "data" / "yamnet_class_map.csv"

# AudioSet display-name keywords -> cinematic / edit categories.
CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("whoosh", ("whoosh", "swoosh", "swish")),
    ("impact", ("thump", "thud", "bang", "smash", "crash", "slam", "knock", "whip", "explosion", "gunshot", "punch")),
    ("riser", ("riser", "sweep")),
    ("bass_drop", ("boom",)),
    ("glitch", ("static", "white noise", "scratch", "distortion", "glitch")),
    ("click_pop", ("click", "burst, pop", "pop", "tick", "tap", "plop")),
    ("applause", ("applause", "cheering", "clapping")),
    ("laughter", ("laughter", "laugh", "giggle", "chuckle")),
    ("bell_chime", ("bell", "chime", "ding")),
]

IGNORE_RAW = {
    "speech",
    "child speech, kid speaking",
    "conversation",
    "narration, monologue",
    "music",
    "silence",
    "inside, small room",
    "sound effect",
}

_SESSION = None
_LABELS: list[str] | None = None
_LOCK = threading.Lock()


def cache_dir() -> Path:
    raw = os.environ.get("TRENDRADAR_CACHE") or ""
    root = Path(raw) if raw else Path.home() / ".cache" / "trendradar"
    root.mkdir(parents=True, exist_ok=True)
    return root


def load_labels(path: Path = CLASS_MAP_PATH) -> list[str]:
    labels = []
    with path.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            labels.append(row["display_name"])
    return labels


def map_category(raw_class: str) -> str | None:
    name = (raw_class or "").strip().lower()
    if not name:
        return None
    for category, keys in CATEGORY_RULES:
        if any(key in name for key in keys):
            if category == "click_pop" and "pop music" in name:
                continue
            return category
    return None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_yamnet_model() -> Path:
    dest = cache_dir() / "yamnet.onnx"
    if dest.exists() and dest.stat().st_size > 1_000_000 and _sha256(dest) == YAMNET_SHA256:
        return dest
    tmp = dest.with_suffix(".onnx.part")
    urlretrieve(YAMNET_URL, tmp)
    if _sha256(tmp) != YAMNET_SHA256:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("YAMNet ONNX checksum mismatch")
    tmp.replace(dest)
    return dest


def _session_and_labels():
    global _SESSION, _LABELS
    with _LOCK:
        if _LABELS is None:
            _LABELS = load_labels()
        if _SESSION is None:
            import onnxruntime as ort

            model = ensure_yamnet_model()
            _SESSION = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
        return _SESSION, _LABELS


def _load_mono_16k(wav_path: Path):
    import numpy as np

    try:
        import soundfile as sf

        audio, sr = sf.read(str(wav_path), always_2d=True)
        mono = audio.mean(axis=1).astype(np.float32)
    except Exception:
        import librosa

        mono, sr = librosa.load(str(wav_path), sr=None, mono=True)
        mono = mono.astype(np.float32)
    if sr != YAMNET_SR:
        import librosa

        mono = librosa.resample(mono, orig_sr=sr, target_sr=YAMNET_SR)
    peak = float(np.max(np.abs(mono))) if len(mono) else 0.0
    if peak > 1.0:
        mono = mono / peak
    return mono


def scores_to_events(scores, labels: list[str], duration_s: float, hop_s: float = FRAME_HOP_S) -> list[dict]:
    """Collapse YAMNet frame scores into one SFX event per second."""
    import numpy as np

    scores = np.asarray(scores)
    if scores.ndim != 2 or scores.shape[0] == 0:
        return []
    n_sec = max(1, int(np.ceil(max(duration_s, hop_s))))
    events = []
    for sec in range(n_sec):
        start = sec
        end = sec + 1.0
        idxs = [i for i in range(scores.shape[0]) if (i * hop_s) < end and (i * hop_s + 0.96) > start]
        if not idxs:
            continue
        window = scores[idxs].mean(axis=0)
        top_idx = int(np.argmax(window))
        raw = labels[top_idx] if top_idx < len(labels) else f"class_{top_idx}"
        raw_conf = float(window[top_idx])
        best = None
        for idx, conf in enumerate(window):
            label = labels[idx] if idx < len(labels) else f"class_{idx}"
            category = map_category(label)
            if category is None:
                continue
            if best is None or float(conf) > best[0]:
                best = (float(conf), label, category)
        if best and best[0] >= SFX_MIN_CONF:
            conf, label, category = best
            events.append(
                {
                    "t_sec": float(sec),
                    "label": category,
                    "category": category,
                    "confidence": round(conf, 3),
                    "raw_class": label,
                    "raw_confidence": round(conf, 3),
                    "top_raw_class": raw,
                    "top_raw_confidence": round(raw_conf, 3),
                }
            )
            continue
        if raw.lower() not in IGNORE_RAW and raw_conf >= 0.35 and map_category(raw) is None:
            events.append(
                {
                    "t_sec": float(sec),
                    "label": raw,
                    "category": "other",
                    "confidence": round(raw_conf, 3),
                    "raw_class": raw,
                    "raw_confidence": round(raw_conf, 3),
                    "top_raw_class": raw,
                    "top_raw_confidence": round(raw_conf, 3),
                }
            )
    return events


def summarize_sfx(events: list[dict], duration_s: float) -> dict:
    duration = max(float(duration_s or 0.0), 0.001)
    counts = Counter(ev.get("category") or "other" for ev in events)
    top = [{"category": name, "count": count} for name, count in counts.most_common(5)]
    hook = sum(1 for ev in events if float(ev.get("t_sec") or 0) < HOOK_WINDOW_S)
    return {
        "total_sfx": len(events),
        "sfx_density_per_sec": round(len(events) / duration, 4),
        "top_categories": top,
        "hook_window_sfx_hits": hook,
        "hook_window_s": HOOK_WINDOW_S,
    }


def tag_sfx(wav_path: str | Path | None, duration_s: float | None = None) -> dict:
    empty_summary = summarize_sfx([], duration_s or 0.0)
    result = {
        "enabled": True,
        "model": "yamnet-onnx",
        "events": [],
        "summary": empty_summary,
        "skipped_reason": None,
        "error": "",
    }
    path = Path(wav_path) if wav_path else None
    if path is None or not path.exists() or path.stat().st_size < 100:
        result["enabled"] = False
        result["skipped_reason"] = "missing_audio"
        return result
    try:
        import numpy as np

        wav = _load_mono_16k(path)
        if wav is None or len(wav) < 1600:
            result["skipped_reason"] = "audio_too_short"
            result["enabled"] = False
            return result
        if float(np.max(np.abs(wav))) < 1e-4:
            result["skipped_reason"] = "silent"
            return result
        session, labels = _session_and_labels()
        input_name = session.get_inputs()[0].name
        scores = session.run(None, {input_name: wav.astype(np.float32)})[0]
        dur = float(duration_s) if duration_s else (len(wav) / float(YAMNET_SR))
        events = scores_to_events(scores, labels, dur)
        result["events"] = events
        result["summary"] = summarize_sfx(events, dur)
        return result
    except Exception as exc:
        result["error"] = str(exc)[:200]
        result["skipped_reason"] = "sfx_tag_failed"
        return result
