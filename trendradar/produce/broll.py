"""Fetch portrait B-roll from stock APIs, a local bank, or FFmpeg."""

from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

from trendradar.produce.paths import BROLL_CACHE_DIR, DEFAULT_BROLL_DIR, VIDEO_SUFFIXES

PALETTES = [
    ("0x123055", "0x1f6f8b", "0x14b8a6"),
    ("0x3b1d4a", "0xb45309", "0xf59e0b"),
    ("0x0f3d32", "0x0f766e", "0x34d399"),
    ("0x1e1b4b", "0x4338ca", "0xa78bfa"),
    ("0x4c0519", "0xbe123c", "0xfb7185"),
    ("0x0c4a6e", "0x0284c7", "0x38bdf8"),
]


def _cache_path(kind: str, key: str, suffix: str = ".mp4") -> Path:
    BROLL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(f"{kind}:{key}".encode("utf-8")).hexdigest()[:20]
    return BROLL_CACHE_DIR / f"{kind}_{digest}{suffix}"


def _download(url: str, dest: Path, headers: dict | None = None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 1000:
        return dest
    req_headers = {"User-Agent": "TrendRadarProduce/1.0"}
    if headers:
        req_headers.update(headers)
    request = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(request, timeout=45) as response:
        dest.write_bytes(response.read())
    return dest


def _http_json(url: str, headers: dict | None = None) -> dict:
    req_headers = {"User-Agent": "TrendRadarProduce/1.0", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    request = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def _pick_pexels_file(video: dict) -> str | None:
    files = list(video.get("video_files") or [])
    portrait = [row for row in files if int(row.get("height") or 0) > int(row.get("width") or 0)]
    pool = portrait or files
    if not pool:
        return None
    pool.sort(key=lambda row: abs(int(row.get("height") or 0) - 1920))
    return pool[0].get("link")


def fetch_pexels(query: str, used: set[str]) -> Path | None:
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key:
        return None
    params = urllib.parse.urlencode(
        {"query": query, "orientation": "portrait", "per_page": 8, "size": "medium"}
    )
    try:
        payload = _http_json(
            f"https://api.pexels.com/videos/search?{params}",
            headers={"Authorization": key},
        )
    except Exception:
        return None
    for video in payload.get("videos") or []:
        vid = f"pexels:{video.get('id')}"
        if vid in used:
            continue
        link = _pick_pexels_file(video)
        if not link:
            continue
        dest = _cache_path("pexels", str(video.get("id")))
        try:
            _download(link, dest)
        except Exception:
            continue
        used.add(vid)
        return dest
    return None


def fetch_pixabay(query: str, used: set[str]) -> Path | None:
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        return None
    params = urllib.parse.urlencode({"key": key, "q": query, "per_page": 8, "safesearch": "true"})
    try:
        payload = _http_json(f"https://pixabay.com/api/videos/?{params}")
    except Exception:
        return None
    for video in payload.get("hits") or []:
        vid = f"pixabay:{video.get('id')}"
        if vid in used:
            continue
        files = video.get("videos") or {}
        chosen = None
        for size in ("medium", "small", "large", "tiny"):
            row = files.get(size) or {}
            if row.get("url"):
                chosen = row
                if int(row.get("height") or 0) >= int(row.get("width") or 0):
                    break
        if not chosen:
            continue
        dest = _cache_path("pixabay", str(video.get("id")))
        try:
            _download(chosen["url"], dest)
        except Exception:
            continue
        used.add(vid)
        return dest
    return None


def _iter_local_videos(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    found = []
    for path in folder.rglob("*"):
        if path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES:
            found.append(path)
    return found


def fetch_local(query: str, used: set[str], broll_dir: Path | None, last_path: str | None) -> Path | None:
    roots = []
    if broll_dir:
        roots.append(Path(broll_dir))
    roots.append(DEFAULT_BROLL_DIR)
    clips: list[Path] = []
    for root in roots:
        clips.extend(_iter_local_videos(root))
    if not clips:
        return None
    tokens = [token for token in query.casefold().replace("_", " ").split() if len(token) > 2]
    scored = []
    for clip in clips:
        hay = str(clip).casefold()
        score = sum(1 for token in tokens if token in hay)
        scored.append((score, clip))
    scored.sort(key=lambda item: item[0], reverse=True)
    ordered = [clip for score, clip in scored if score > 0] or [clip for _, clip in scored]
    random.shuffle(ordered if not any(score > 0 for score, _ in scored) else ordered)
    for clip in ordered:
        key = f"local:{clip.resolve()}"
        if key in used:
            continue
        if last_path and str(clip) == last_path and len(ordered) > 1:
            continue
        used.add(key)
        return clip
    # Allow reuse only when the bank is smaller than the shotlist.
    for clip in ordered:
        if last_path and str(clip) == last_path and len(ordered) > 1:
            continue
        return clip
    return ordered[0]


def render_procedural(query: str, caption: str, duration: float, dest: Path, index: int) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    c0, c1, c2 = PALETTES[index % len(PALETTES)]
    vf = (
        f"zoompan=z='min(1.0+0.10*on/({max(duration, 0.5)}*30),1.14)':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"gradients=s=1080x1920:c0={c0}:c1={c1}:c2={c2}:speed=0.10:duration={duration:.2f}:rate=30",
            "-vf",
            vf,
            "-t",
            f"{duration:.2f}",
            "-an",
            "-pix_fmt",
            "yuv420p",
            str(dest),
        ],
        check=True,
        capture_output=True,
    )
    return dest


def fetch_scene_clip(
    scene: dict,
    dest: Path,
    *,
    used: set[str],
    broll_dir: Path | None,
    last_path: str | None,
    index: int,
) -> dict:
    query = str(scene.get("broll_query") or "lifestyle portrait")
    duration = float(scene.get("duration_s") or 2.0)
    source = None
    path = fetch_pexels(query, used)
    if path:
        source = "pexels"
    if path is None:
        path = fetch_pixabay(query, used)
        if path:
            source = "pixabay"
    if path is None:
        path = fetch_local(query, used, broll_dir, last_path)
        if path:
            source = "local"
    if path is None:
        path = render_procedural(query, str(scene.get("caption") or ""), duration, dest, index)
        source = "procedural"
    return {"path": str(path), "source": source, "query": query}
