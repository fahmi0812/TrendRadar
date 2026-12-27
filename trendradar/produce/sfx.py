"""Sparse synthesized bell_chime for hook and reveal (finding K02)."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path


def write_bell_chime(path: Path, duration: float = 0.55, sample_rate: int = 24000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    n_samples = int(duration * sample_rate)
    frames = bytearray()
    for i in range(n_samples):
        t = i / sample_rate
        env = math.exp(-4.2 * t)
        sample = (
            0.55 * math.sin(2 * math.pi * 880 * t)
            + 0.28 * math.sin(2 * math.pi * 1320 * t)
            + 0.12 * math.sin(2 * math.pi * 1760 * t)
        ) * env
        frames += struct.pack("<h", int(max(-1.0, min(1.0, sample)) * 28000))
    with wave.open(str(path), "w") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(frames)
    return path


def mix_filter(chime_times: list[float]) -> str:
    """Build an ffmpeg filter that overlays delayed chimes onto voice input 1."""
    if not chime_times:
        return "[1:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,apad[aout]"
    parts = ["[1:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,volume=1.0[voice]"]
    labels = ["[voice]"]
    for index, start in enumerate(chime_times):
        delay_ms = max(0, int(start * 1000))
        parts.append(
            f"[2:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
            f"adelay={delay_ms}|{delay_ms},volume=0.28[ch{index}]"
        )
        labels.append(f"[ch{index}]")
    parts.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:dropout_transition=0,alimiter=limit=0.95[aout]")
    return ";".join(parts)
