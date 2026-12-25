"""yt-dlp downloads, max 720p, skip existing files. Optional extra dep."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from trendradar.bedah.parse import format_upload_date, too_long, under_age_ok

LOGIN_MARKERS = (
    "login",
    "sign in",
    "cookies",
    "cookie",
    "403",
    "private video",
    "join this channel",
    "please log in",
)


def yt_dlp_bin() -> str:
    path = shutil.which("yt-dlp")
    if not path:
        raise RuntimeError("yt-dlp is not on PATH. Install deps from requirements-bedah.txt")
    return path


def video_path(library: Path, platform: str, country: str, vid: str) -> Path:
    return library / "videos" / platform / country / f"{vid}.mp4"


def info_path(library: Path, platform: str, vid: str) -> Path:
    return library / "meta" / "info" / f"{platform}_{vid}.json"


def load_info(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def aspect_label(width, height) -> str:
    if not width or not height:
        return ""
    ratio = float(width) / float(height)
    if abs(ratio - 9 / 16) < 0.04:
        return "9:16"
    if abs(ratio - 16 / 9) < 0.06:
        return "16:9"
    if abs(ratio - 1) < 0.05:
        return "1:1"
    if abs(ratio - 4 / 5) < 0.03:
        return "4:5"
    return f"{int(width)}x{int(height)}"


def is_login_walled(stderr: str) -> bool:
    text = (stderr or "").lower()
    return any(marker in text for marker in LOGIN_MARKERS)


def download_one(job: dict, library: Path, today=None) -> dict:
    platform = job["platform"]
    country = job["country"]
    vid = job["id"]
    url = job["url"]
    dest = video_path(library, platform, country, vid)
    info = info_path(library, platform, vid)
    dest.parent.mkdir(parents=True, exist_ok=True)
    info.parent.mkdir(parents=True, exist_ok=True)
    row = {**job, "file_path": "", "download_status": "failed", "error": ""}
    if dest.exists() and dest.stat().st_size > 10_000:
        row["file_path"] = str(dest.relative_to(library))
        row["download_status"] = "ok"
        _merge_info(row, load_info(info) or load_info(dest.with_suffix(".info.json")), today)
        return row
    cmd = [
        yt_dlp_bin(),
        "--no-playlist",
        "--no-progress",
        "--socket-timeout",
        "30",
        "--retries",
        "2",
        "-S",
        "res:720",
        "-f",
        "bv*+ba/b",
        "--merge-output-format",
        "mp4",
        "--write-info-json",
        "-o",
        str(dest.with_suffix(".%(ext)s")),
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        err = " | ".join(line for line in proc.stderr.splitlines() if "ERROR" in line)[:300]
    except subprocess.TimeoutExpired:
        err = "timeout"
        proc = None
    sidecar = dest.with_suffix(".info.json")
    if sidecar.exists() and not info.exists():
        sidecar.replace(info)
    meta = load_info(info)
    _merge_info(row, meta, today)
    if too_long(row.get("duration")):
        if dest.exists():
            dest.unlink()
        row["file_path"] = ""
        row["download_status"] = "too_long"
        row["error"] = f"duration {row.get('duration')}s > 180"
        return row
    if row.get("label") == "under" and not under_age_ok(
        upload_date=row.get("upload_date"),
        age_days=job.get("age_days"),
        today=today,
    ):
        if dest.exists():
            dest.unlink()
        row["file_path"] = ""
        row["download_status"] = "too_new_for_under"
        row["error"] = "under must be >=3 days old by real upload date"
        return row
    if dest.exists() and dest.stat().st_size > 10_000:
        row["file_path"] = str(dest.relative_to(library))
        row["download_status"] = "ok"
        return row
    stderr = err or (proc.stderr if proc else "")
    if is_login_walled(stderr):
        row["download_status"] = "login_walled"
        row["error"] = (err or "login wall")[:300]
        return row
    row["error"] = err or "missing file"
    return row


def _merge_info(row: dict, meta: dict, today) -> None:
    if not meta:
        return
    upload = format_upload_date(meta.get("upload_date") or meta.get("release_date"))
    if upload:
        row["upload_date"] = upload
    title = meta.get("title") or ""
    if row.get("platform") in {"instagram", "tiktok"} and meta.get("description"):
        title = meta["description"]
    if title:
        row["title"] = " ".join(str(title).split())[:300]
    row["creator"] = meta.get("uploader") or meta.get("channel") or meta.get("uploader_id") or row.get("creator") or ""
    duration = meta.get("duration")
    if duration is not None:
        row["duration"] = round(float(duration), 1)
    row["views"] = meta.get("view_count") if meta.get("view_count") is not None else row.get("views", "")
    row["likes"] = meta.get("like_count") if meta.get("like_count") is not None else row.get("likes", "")
    row["comments"] = meta.get("comment_count") if meta.get("comment_count") is not None else row.get("comments", "")
    row["shares"] = meta.get("repost_count") if meta.get("repost_count") is not None else row.get("shares", "")
    width = meta.get("width")
    height = meta.get("height")
    row["aspect"] = aspect_label(width, height)
