"""Contact sheets from sampled videos. Needs ffmpeg + Pillow."""

from __future__ import annotations

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover
    Image = None
    ImageDraw = None


def _num(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return -1.0


def select_sample(rows: list[dict]) -> list[tuple[str, dict]]:
    selected = []
    for country in ["JP", "KR", "ID", "US"]:
        tops = sorted(
            [r for r in rows if r.get("platform") == "youtube" and r.get("country") == country and r.get("label") == "top"],
            key=lambda r: -_num(r.get("views")),
        )[:10]
        unders = sorted(
            [r for r in rows if r.get("platform") == "youtube" and r.get("country") == country and r.get("label") == "under"],
            key=lambda r: _num(r.get("views")),
        )[:5]
        for row in tops:
            selected.append((f"yt_{country}_top", row))
        for row in unders:
            selected.append((f"yt_{country}_under", row))
    for row in sorted(
        [r for r in rows if r.get("platform") == "instagram"],
        key=lambda r: -_num(r.get("likes")),
    )[:25]:
        selected.append(("ig_top", row))
    for country in ["JP", "KR", "ID", "US"]:
        for row in sorted(
            [r for r in rows if r.get("platform") == "tiktok" and r.get("country") == country],
            key=lambda r: -_num(r.get("views")),
        )[:5]:
            selected.append((f"tt_{country}_top", row))
    return selected


def make_sheets(library: Path, rows: list[dict], out_dir: Path) -> int:
    if Image is None:
        raise RuntimeError("Pillow is required for contact sheets")
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir.parent / "tmp" / "sheet-frames"
    tmp.mkdir(parents=True, exist_ok=True)
    selected = select_sample(rows)
    index = []
    for i, (group, row) in enumerate(selected, start=1):
        index.append(
            {
                "idx": i,
                "group": group,
                "platform": row.get("platform"),
                "country": row.get("country"),
                "label": row.get("label"),
                "id": row.get("id"),
                "url": row.get("url"),
                "views": row.get("views"),
                "likes": row.get("likes"),
                "duration": row.get("duration"),
                "upload_date": row.get("upload_date"),
                "title": row.get("title"),
                "file_path": row.get("file_path"),
            }
        )
    (out_dir / "sample_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not index:
        return 0

    def extract_strip(item: dict):
        from trendradar.bedah.analyze import resolve_mp4

        mp4 = resolve_mp4(library, item)
        dur = max(_num(item.get("duration")), 1.0)
        times = [0.2, 1.0, 2.0, 3.0, round(dur * 0.5, 2), round(dur * 0.85, 2)]
        times = [min(max(0.1, t), max(0.2, dur - 0.15)) for t in times]
        imgs = []
        for fi, t in enumerate(times):
            out_f = tmp / f"v{item['idx']}_{fi}.jpg"
            if mp4.exists():
                subprocess.run(
                    [
                        "ffmpeg",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-y",
                        "-ss",
                        str(t),
                        "-i",
                        str(mp4),
                        "-frames:v",
                        "1",
                        "-vf",
                        "scale=160:240:force_original_aspect_ratio=decrease,pad=160:240:(ow-iw)/2:(oh-ih)/2:black",
                        "-q:v",
                        "5",
                        str(out_f),
                    ],
                    timeout=20,
                    check=False,
                )
            if out_f.exists():
                imgs.append((t, Image.open(out_f).convert("RGB")))
            else:
                imgs.append((t, Image.new("RGB", (160, 240), (30, 30, 30))))
        strip = Image.new("RGB", (960, 264), (18, 18, 22))
        draw = ImageDraw.Draw(strip)
        views = _num(item.get("views"))
        likes = _num(item.get("likes"))
        v_str = f"{int(views):,}v" if views >= 0 else (f"{int(likes):,}L" if likes >= 0 else "")
        hdr = f"#{item['idx']:03d} [{item['group']}] {item['id']} | {v_str} | {item.get('duration')}s"
        draw.text((6, 5), hdr, fill=(240, 240, 240))
        for fi, (t, im) in enumerate(imgs):
            strip.paste(im, (fi * 160, 24))
        return item["idx"], strip

    strips = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = {pool.submit(extract_strip, item): item["idx"] for item in index}
        for fut in as_completed(futs):
            idx, strip = fut.result()
            strips[idx] = strip
    count = 0
    per = 5
    for start in range(0, len(index), per):
        batch = index[start : start + per]
        sheet = Image.new("RGB", (960, len(batch) * 266), (10, 10, 14))
        for r_i, item in enumerate(batch):
            sheet.paste(strips[item["idx"]], (0, r_i * 266))
        fname = out_dir / f"sheet_{batch[0]['idx']:03d}_{batch[-1]['idx']:03d}_{batch[0]['group']}.jpg"
        sheet.save(fname, quality=82)
        count += 1
    print(f"[sheets] {count} files in {out_dir}", flush=True)
    return count
