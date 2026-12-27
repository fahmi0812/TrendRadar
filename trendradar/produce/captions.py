"""Kinetic ASS captions in the 9:16 safe zone."""

from __future__ import annotations

from pathlib import Path

PLAY_RES_X = 1080
PLAY_RES_Y = 1920


def _ass_time(seconds: float) -> str:
    total = max(0.0, float(seconds))
    hours = int(total // 3600)
    minutes = int((total % 3600) // 60)
    secs = total % 60
    return f"{hours}:{minutes:02d}:{secs:05.2f}"


def _escape(text: str) -> str:
    return (
        (text or "")
        .replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\n", r"\N")
    )


def find_font() -> str:
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    return "DejaVu Sans"


def write_ass(script: dict, path: Path) -> Path:
    font = Path(find_font()).name.replace(".ttf", "").replace("-Bold", " Bold")
    if "NotoSans" in find_font():
        font = "Noto Sans"
    elif "DejaVuSans" in find_font():
        font = "DejaVu Sans"
    elif "LiberationSans" in find_font():
        font = "Liberation Sans"

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {PLAY_RES_X}
PlayResY: {PLAY_RES_Y}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,{font},78,&H0000F0FF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,0,2,70,70,420,1
Style: Caption,{font},68,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,0,2,70,70,460,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for scene in script.get("scenes") or []:
        start = float(scene.get("start_s") or 0)
        end = start + float(scene.get("duration_s") or 2)
        caption = _escape(str(scene.get("caption") or "").strip())
        if not caption:
            continue
        style = "Hook" if start < 3 else "Caption"
        # Keep the first 3s to a short punch line.
        if start < 3:
            caption = " ".join(caption.split()[:5])
        effect = r"{\fad(80,80)\t(0,180,\fscy110)\t(180,360,\fscy100)}"
        lines.append(
            f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},{style},,0,0,0,,{effect}{caption}\n"
        )
    path.write_text("".join(lines), encoding="utf-8")
    srt_path = path.with_suffix(".srt")
    write_srt(script, srt_path)
    return path


def write_srt(script: dict, path: Path) -> Path:
    def srt_time(seconds: float) -> str:
        total_ms = int(max(0.0, seconds) * 1000)
        hours, rem = divmod(total_ms, 3_600_000)
        minutes, rem = divmod(rem, 60_000)
        secs, ms = divmod(rem, 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"

    blocks = []
    for index, scene in enumerate(script.get("scenes") or [], start=1):
        start = float(scene.get("start_s") or 0)
        end = start + float(scene.get("duration_s") or 2)
        caption = str(scene.get("caption") or "").strip()
        if not caption:
            continue
        blocks.append(f"{index}\n{srt_time(start)} --> {srt_time(end)}\n{caption}\n")
    path.write_text("\n".join(blocks), encoding="utf-8")
    return path
