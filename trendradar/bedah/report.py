"""Aggregate Layer-1 metrics into top-vs-under and old-vs-new slices. Stdlib only."""

from __future__ import annotations

import statistics
from collections import defaultdict


def _num(value):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _median(values: list[float]) -> float | None:
    clean = [v for v in values if v is not None]
    if not clean:
        return None
    return round(float(statistics.median(clean)), 3)


def _share(flags: list[bool]) -> float | None:
    if not flags:
        return None
    return round(sum(1 for flag in flags if flag) / len(flags), 4)


def _era(row: dict) -> str:
    era = (row.get("era") or "").strip()
    if era:
        return era
    year = str(row.get("upload_year") or row.get("upload_date") or "")[:4]
    if year.isdigit() and int(year) <= 2024:
        return "old_<=2024"
    if year.isdigit() and int(year) >= 2025:
        return "new_2025_2026"
    return "unknown"


def _motion_map(visual_tags: list[dict]) -> dict[tuple[str, str], bool]:
    out = {}
    for row in visual_tags or []:
        key = (str(row.get("platform") or ""), str(row.get("id") or ""))
        flag = str(row.get("motion_at_0s") or "").strip().lower()
        if flag in {"yes", "true", "1"}:
            out[key] = True
        elif flag in {"no", "false", "0"}:
            out[key] = False
    return out


def summarize_group(rows: list[dict], motion: dict[tuple[str, str], bool]) -> dict:
    durations = []
    shots = []
    first_cuts = []
    cut_le_3 = []
    loudness = []
    music = []
    ocr = []
    motion_flags = []
    sfx_density = []
    beat_sync = []
    vfx_density = []
    hook_sfx = []
    for row in rows:
        durations.append(_num(row.get("duration_s") or row.get("duration")))
        shots.append(_num(row.get("shot_count")))
        first_cuts.append(_num(row.get("first_cut_s")))
        cuts3 = _num(row.get("cuts_first_3s"))
        first = _num(row.get("first_cut_s"))
        cut_le_3.append(bool((cuts3 is not None and cuts3 > 0) or (first is not None and first <= 3)))
        loudness.append(_num(row.get("mean_vol_db")))
        audio = str(row.get("audio_type") or "")
        music.append(audio == "music_or_sfx")
        text_flag = row.get("has_text_first_3s")
        if isinstance(text_flag, str):
            ocr.append(text_flag.strip().lower() in {"true", "1", "yes"})
        else:
            ocr.append(bool(text_flag))
        key = (str(row.get("platform") or ""), str(row.get("id") or ""))
        if key in motion:
            motion_flags.append(motion[key])
        sfx_density.append(_num(row.get("sfx_density_per_sec")))
        beat_sync.append(_num(row.get("beat_sync_pct")))
        vfx_density.append(_num(row.get("vfx_density_per_min")))
        hook_sfx.append(_num(row.get("hook_sfx_hits")))
    summary = {
        "n": len(rows),
        "duration_s": _median(durations),
        "shots": _median(shots),
        "first_cut_s": _median(first_cuts),
        "cut_le_3s_share": _share(cut_le_3),
        "loudness_db": _median(loudness),
        "music_sfx_only_share": _share(music),
        "ocr_in_3s_share": _share(ocr),
        "motion_by_0_2s_share": _share(motion_flags) if motion_flags else None,
        "sfx_density_per_sec": _median(sfx_density),
        "hook_sfx_hits": _median(hook_sfx),
        "beat_sync_pct": _median(beat_sync),
        "vfx_density_per_min": _median(vfx_density),
    }
    return summary


def build_report(metrics: list[dict], visual_tags: list[dict] | None = None) -> dict:
    motion = _motion_map(visual_tags or [])
    buckets: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for row in metrics:
        platform = row.get("platform") or ""
        country = row.get("country") or ""
        label = row.get("label") or ""
        if label:
            buckets[(platform, country, label)].append(row)
        era = _era(row)
        if era in {"old_<=2024", "new_2025_2026"}:
            buckets[(platform, country, era)].append(row)
    groups = []
    for platform, country, slice_name in sorted(buckets):
        groups.append(
            {
                "platform": platform,
                "country": country,
                "slice": slice_name,
                **summarize_group(buckets[(platform, country, slice_name)], motion),
            }
        )
    return {"groups": groups, "n_videos": len(metrics), "n_visual_tagged": len(visual_tags or [])}
