"""Assemble 1080x1920 H.264 shorts with push-in motion and captions."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from trendradar.produce.captions import write_ass
from trendradar.produce.sfx import mix_filter, write_bell_chime

WIDTH = 1080
HEIGHT = 1920
FPS = 30


def _run(cmd: list[str]) -> None:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({result.returncode}): {result.stderr[-2000:]}")


def probe(path: Path) -> dict:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def normalize_clip(src: Path, dest: Path, duration: float, *, push_in: bool) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    zoom = (
        "zoompan=z='min(1.0+0.12*on/(%s*30),1.16)':"
        "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30" % max(duration, 0.5)
        if push_in
        else "fps=30"
    )
    vf = (
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={WIDTH}:{HEIGHT},setsar=1,{zoom}"
    )
    _run(
        [
            "ffmpeg",
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(src),
            "-t",
            f"{duration:.2f}",
            "-vf",
            vf,
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            str(dest),
        ]
    )
    return dest


def concat_clips(clips: list[Path], dest: Path) -> Path:
    listing = dest.with_suffix(".txt")
    listing.write_text("".join(f"file '{clip.resolve()}'\n" for clip in clips), encoding="utf-8")
    _run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-c",
            "copy",
            str(dest),
        ]
    )
    return dest


def assemble_video(
    script: dict,
    scene_files: list[Path],
    voice_audio: Path,
    out_dir: Path,
) -> Path:
    work = out_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    normalized = []
    scenes = script.get("scenes") or []
    for index, (scene, src) in enumerate(zip(scenes, scene_files)):
        duration = float(scene.get("duration_s") or 2.0)
        push_in = index == 0 or scene.get("motion") == "push_in" or float(scene.get("start_s") or 0) < 3
        clip_path = work / f"scene_{index:02d}.mp4"
        normalize_clip(Path(src), clip_path, duration, push_in=push_in)
        normalized.append(clip_path)

    silent = work / "silent.mp4"
    concat_clips(normalized, silent)
    ass_path = write_ass(script, out_dir / "captions.ass")
    chime_path = write_bell_chime(work / "bell_chime.wav")
    chime_times = []
    for scene in scenes:
        if scene.get("sfx") == "bell_chime":
            chime_times.append(float(scene.get("start_s") or 0) + 0.12)
    if not chime_times:
        chime_times = [0.15]

    video_path = out_dir / "video.mp4"
    # Escape ASS path for the subtitles filter.
    ass_filter = str(ass_path).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
    filter_complex = f"[0:v]ass={ass_filter}[vout];{mix_filter(chime_times)};[aout]apad[apad]"
    video_duration = sum(float(scene.get("duration_s") or 0) for scene in scenes)
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(silent),
            "-i",
            str(voice_audio),
            "-i",
            str(chime_path),
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-map",
            "[apad]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(FPS),
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-t",
            f"{video_duration:.2f}",
            "-movflags",
            "+faststart",
            str(video_path),
        ]
    )
    return video_path
