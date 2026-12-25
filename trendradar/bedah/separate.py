"""CPU Demucs stem split: vocals, music, and SFX/non-vocal residual.

Strategy (htdemucs 4-stem, one forward pass):
  vocals = vocals stem
  music  = drums + bass + other   (accompaniment)
  sfx    = other                  (non-vocal residual used for SFX tagging)

Stems are cached under bedah/stems/{key}/ and reused unless --force.
"""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

MODEL_NAME = "htdemucs"
STRATEGY = "htdemucs 4-stem: vocals; music=drums+bass+other; sfx=other (non-vocal residual)"
MAX_SECONDS = 180
STEM_NAMES = ("vocals", "music", "sfx")

_MODEL = None
_MODEL_LOCK = threading.Lock()
_APPLY_LOCK = threading.Lock()


def stem_dir(root: Path, key: str) -> Path:
    return Path(root) / "stems" / key


def stems_ready(folder: Path) -> bool:
    return all((folder / f"{name}.wav").exists() and (folder / f"{name}.wav").stat().st_size > 100 for name in STEM_NAMES)


def extract_mix_wav(mp4: Path, wav_path: Path, max_seconds: int = MAX_SECONDS) -> bool:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-y",
                "-i",
                str(mp4),
                "-t",
                str(max_seconds),
                "-vn",
                "-ac",
                "2",
                "-ar",
                "44100",
                "-f",
                "wav",
                str(wav_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=60,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0 and wav_path.exists() and wav_path.stat().st_size > 100


def _load_model():
    global _MODEL
    with _MODEL_LOCK:
        if _MODEL is None:
            from demucs.pretrained import get_model

            model = get_model(MODEL_NAME)
            model.cpu()
            model.eval()
            _MODEL = model
        return _MODEL


def _write_wav(path: Path, audio, sr: int) -> None:
    import numpy as np
    import soundfile as sf

    data = np.asarray(audio, dtype=np.float32)
    if data.ndim == 2 and data.shape[0] <= 8:
        data = data.T
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    if peak > 1.0:
        data = data / peak
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), data, sr)


def separate_file(mix_wav: Path, out_dir: Path, force: bool = False) -> dict:
    """Split mix_wav into vocals/music/sfx. Returns metadata; never raises to caller."""
    out_dir = Path(out_dir)
    result = {
        "enabled": True,
        "model": MODEL_NAME,
        "strategy": STRATEGY,
        "cached": False,
        "device": "cpu",
        "stems": {},
        "skipped_reason": None,
        "error": "",
    }
    if not force and stems_ready(out_dir):
        result["cached"] = True
        result["stems"] = {name: str(out_dir / f"{name}.wav") for name in STEM_NAMES}
        return result
    if not mix_wav.exists() or mix_wav.stat().st_size < 100:
        result["enabled"] = False
        result["skipped_reason"] = "missing_audio"
        return result
    try:
        import numpy as np
        import soundfile as sf
        import torch
        from demucs.apply import apply_model

        audio, sr = sf.read(str(mix_wav), always_2d=True)
        if audio.size == 0:
            result["enabled"] = False
            result["skipped_reason"] = "empty_audio"
            return result
        wav = torch.tensor(audio.T, dtype=torch.float32)
        if wav.shape[0] == 1:
            wav = wav.repeat(2, 1)
        model = _load_model()
        if sr != model.samplerate:
            import torchaudio

            wav = torchaudio.functional.resample(wav, sr, model.samplerate)
            sr = model.samplerate
        ref = wav.mean(0)
        std = float(ref.std()) + 1e-8
        wav_n = (wav - ref.mean()) / std
        with _APPLY_LOCK:
            with torch.no_grad():
                sources = apply_model(
                    model,
                    wav_n[None],
                    device="cpu",
                    split=True,
                    overlap=0.25,
                    progress=False,
                )[0]
        sources = sources * std + ref.mean()
        names = list(model.sources)
        by_name = {name: sources[idx].cpu().numpy() for idx, name in enumerate(names)}
        vocals = by_name.get("vocals")
        drums = by_name.get("drums")
        bass = by_name.get("bass")
        other = by_name.get("other")
        if vocals is None or other is None:
            raise RuntimeError("htdemucs did not return expected stems")
        music = np.zeros_like(other)
        for part in (drums, bass, other):
            if part is not None:
                music = music + part
        _write_wav(out_dir / "vocals.wav", vocals, sr)
        _write_wav(out_dir / "music.wav", music, sr)
        _write_wav(out_dir / "sfx.wav", other, sr)
        result["stems"] = {name: str(out_dir / f"{name}.wav") for name in STEM_NAMES}
        return result
    except Exception as exc:
        result["error"] = str(exc)[:200]
        result["skipped_reason"] = "separation_failed"
        return result


def separate_video(mp4: Path, mix_wav: Path, out_dir: Path, force: bool = False) -> dict:
    if not force and stems_ready(out_dir):
        return {
            "enabled": True,
            "model": MODEL_NAME,
            "strategy": STRATEGY,
            "cached": True,
            "device": "cpu",
            "stems": {name: str(out_dir / f"{name}.wav") for name in STEM_NAMES},
            "skipped_reason": None,
            "error": "",
        }
    if not extract_mix_wav(mp4, mix_wav):
        return {
            "enabled": False,
            "model": MODEL_NAME,
            "strategy": STRATEGY,
            "cached": False,
            "device": "cpu",
            "stems": {},
            "skipped_reason": "audio_extract_failed",
            "error": "",
        }
    return separate_file(mix_wav, out_dir, force=force)
