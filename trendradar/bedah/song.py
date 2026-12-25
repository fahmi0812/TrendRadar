"""Optional AudD song recognition. Token is read only from the environment."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

AUDD_URL = "https://api.audd.io/"
CLIP_SECONDS = 12


def _token() -> str:
    return (os.environ.get("AUDD_API_TOKEN") or "").strip()


def skipped_payload() -> dict:
    return {"enabled": False, "skipped_reason": "AUDD_API_TOKEN not set"}


def _clip_wav(src: Path, dest: Path, seconds: int = CLIP_SECONDS) -> Path | None:
    try:
        import soundfile as sf

        audio, sr = sf.read(str(src), always_2d=True)
        if audio.size == 0 or sr <= 0:
            return None
        n = min(len(audio), int(sr * seconds))
        dest.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(dest), audio[:n], sr)
        return dest if dest.exists() and dest.stat().st_size > 100 else None
    except Exception:
        return src if src.exists() else None


def _multipart(fields: dict[str, str], file_field: str, filename: str, payload: bytes) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    chunks: list[bytes] = []
    for key, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode("utf-8"))
        chunks.append(value.encode("utf-8") + b"\r\n")
    chunks.append(f"--{boundary}\r\n".encode("utf-8"))
    chunks.append(
        f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'.encode("utf-8")
    )
    chunks.append(b"Content-Type: audio/wav\r\n\r\n")
    chunks.append(payload)
    chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _parse_result(payload: dict) -> dict:
    result = payload.get("result") if isinstance(payload, dict) else None
    if not result or not isinstance(result, dict):
        return {
            "enabled": True,
            "matched": False,
            "artist": None,
            "title": None,
            "album": None,
            "release_date": None,
            "confidence": None,
        }
    confidence = result.get("score")
    if confidence is None:
        confidence = result.get("confidence")
    try:
        confidence = round(float(confidence), 3) if confidence is not None else None
    except (TypeError, ValueError):
        confidence = None
    return {
        "enabled": True,
        "matched": True,
        "artist": result.get("artist"),
        "title": result.get("title"),
        "album": result.get("album"),
        "release_date": result.get("release_date"),
        "confidence": confidence,
    }


def recognize_song(audio_path: str | Path | None, clip_dir: str | Path | None = None) -> dict:
    """Query AudD when AUDD_API_TOKEN is set. Never returns or logs the token."""
    token = _token()
    if not token:
        return skipped_payload()
    path = Path(audio_path) if audio_path else None
    if path is None or not path.exists() or path.stat().st_size < 100:
        return {
            "enabled": True,
            "matched": False,
            "skipped_reason": "no_audio",
            "artist": None,
            "title": None,
            "album": None,
            "release_date": None,
            "confidence": None,
        }
    clip = path
    if clip_dir:
        clipped = _clip_wav(path, Path(clip_dir) / f"{path.stem}_audd.wav")
        if clipped:
            clip = clipped
    try:
        body, content_type = _multipart(
            {"api_token": token, "return": "apple_music,spotify"},
            "file",
            clip.name,
            clip.read_bytes(),
        )
        request = Request(AUDD_URL, data=body, method="POST")
        request.add_header("Content-Type", content_type)
        with urlopen(request, timeout=25) as response:
            raw = response.read().decode("utf-8", errors="replace")
        payload = json.loads(raw) if raw.strip() else {}
        if str(payload.get("status") or "").lower() == "error":
            return {
                "enabled": True,
                "matched": False,
                "error": "audd_error",
                "artist": None,
                "title": None,
                "album": None,
                "release_date": None,
                "confidence": None,
            }
        return _parse_result(payload)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {
            "enabled": True,
            "matched": False,
            "error": type(exc).__name__,
            "artist": None,
            "title": None,
            "album": None,
            "release_date": None,
            "confidence": None,
        }
    finally:
        token = ""
