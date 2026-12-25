"""Heuristic VFX detection from inter-frame motion, luminance, and color. CPU OpenCV."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

VFX_FPS = 8.0
FRAME_WIDTH = 160
VFX_TYPES = ("zoom_push_in", "shake", "flash_whiteout", "color_shift", "speed_ramp")


def summarize_vfx(events: list[dict], duration_s: float) -> dict:
    duration = max(float(duration_s or 0.0), 0.001)
    counts = Counter(ev.get("type") for ev in events)
    out_counts = {name: int(counts.get(name, 0)) for name in VFX_TYPES}
    total = len(events)
    return {
        "counts": out_counts,
        "total": total,
        "density_per_sec": round(total / duration, 4),
        "density_per_min": round(total / duration * 60.0, 3),
        "duration_s": round(float(duration_s or 0.0), 3),
    }


def _near_cut(t: float, cut_times: list[float], window: float = 0.25) -> bool:
    return any(abs(t - cut) <= window for cut in cut_times or [])


def _merge_runs(flags: list[bool], times: list[float], intensities: list[float], kind: str, min_len: int = 1) -> list[dict]:
    events = []
    start = None
    peak = 0.0
    for idx, flag in enumerate(flags):
        if flag:
            if start is None:
                start = idx
                peak = intensities[idx]
            else:
                peak = max(peak, intensities[idx])
        elif start is not None:
            if idx - start >= min_len:
                events.append(
                    {
                        "start_sec": round(float(times[start]), 3),
                        "end_sec": round(float(times[min(idx, len(times) - 1)]), 3),
                        "type": kind,
                        "intensity": round(float(peak), 3),
                        "confidence": round(min(1.0, float(peak)), 3),
                    }
                )
            start = None
            peak = 0.0
    if start is not None and len(flags) - start >= min_len:
        events.append(
            {
                "start_sec": round(float(times[start]), 3),
                "end_sec": round(float(times[-1]), 3),
                "type": kind,
                "intensity": round(float(peak), 3),
                "confidence": round(min(1.0, float(peak)), 3),
            }
        )
    return events


def read_video_frames(mp4: str | Path, fps: float = VFX_FPS, width: int = FRAME_WIDTH):
    import cv2

    cap = cv2.VideoCapture(str(mp4))
    if not cap.isOpened():
        return [], []
    src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0) or 25.0
    step = max(1, int(round(src_fps / fps)))
    frames = []
    times = []
    idx = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % step == 0:
                h, w = frame.shape[:2]
                new_h = max(2, int(round(h * (width / max(w, 1)))))
                frames.append(cv2.resize(frame, (width, new_h), interpolation=cv2.INTER_AREA))
                times.append(idx / src_fps)
            idx += 1
    finally:
        cap.release()
    return frames, times


def _pair_features(prev, curr):
    import cv2
    import numpy as np

    prev_g = cv2.cvtColor(prev, cv2.COLOR_BGR2GRAY)
    curr_g = cv2.cvtColor(curr, cv2.COLOR_BGR2GRAY)
    flow = cv2.calcOpticalFlowFarneback(prev_g, curr_g, None, 0.5, 3, 15, 3, 5, 1.2, 0)
    fx = flow[..., 0]
    fy = flow[..., 1]
    mag = np.sqrt(fx * fx + fy * fy)
    h, w = prev_g.shape
    ys, xs = np.mgrid[0:h, 0:w]
    cx = (w - 1) / 2.0
    cy = (h - 1) / 2.0
    rx = xs - cx
    ry = ys - cy
    norm = np.sqrt(rx * rx + ry * ry) + 1e-6
    radial = (fx * rx + fy * ry) / norm
    prev_hsv = cv2.cvtColor(prev, cv2.COLOR_BGR2HSV)
    curr_hsv = cv2.cvtColor(curr, cv2.COLOR_BGR2HSV)
    hue_delta = np.abs(curr_hsv[..., 0].astype(np.float32) - prev_hsv[..., 0].astype(np.float32))
    hue_delta = np.minimum(hue_delta, 180.0 - hue_delta)
    mae = float(np.mean(np.abs(curr_g.astype(np.float32) - prev_g.astype(np.float32))))
    return {
        "mag": float(np.mean(mag)),
        "tx": float(np.mean(fx)),
        "ty": float(np.mean(fy)),
        "radial": float(np.mean(radial)),
        "lum": float(np.mean(curr_g) / 255.0),
        "prev_lum": float(np.mean(prev_g) / 255.0),
        "hue_delta": float(np.mean(hue_delta)),
        "sat": float(np.mean(curr_hsv[..., 1]) / 255.0),
        "prev_sat": float(np.mean(prev_hsv[..., 1]) / 255.0),
        "mae": mae,
    }


def detect_vfx_from_frames(frames: list, times: list[float], cut_times_sec: list[float] | None = None) -> list[dict]:
    import numpy as np

    if len(frames) < 3 or len(times) != len(frames):
        return []
    feats = [_pair_features(frames[i - 1], frames[i]) for i in range(1, len(frames))]
    pair_times = times[1:]
    cuts = [float(t) for t in cut_times_sec or []]

    flash_flags = []
    flash_int = []
    shake_flags = []
    shake_int = []
    zoom_flags = []
    zoom_int = []
    color_flags = []
    color_int = []
    ramp_flags = []
    ramp_int = []

    txs = [f["tx"] for f in feats]
    tys = [f["ty"] for f in feats]
    mags = [f["mag"] for f in feats]
    dtx = [0.0] + [abs(txs[i] - txs[i - 1]) for i in range(1, len(txs))]
    dty = [0.0] + [abs(tys[i] - tys[i - 1]) for i in range(1, len(tys))]
    jitter = [dtx[i] + dty[i] for i in range(len(feats))]
    acc = [0.0] + [mags[i] - mags[i - 1] for i in range(1, len(mags))]

    for i, feat in enumerate(feats):
        t = pair_times[i]
        lum_jump = feat["lum"] - feat["prev_lum"]
        flash = feat["lum"] >= 0.90 or (lum_jump >= 0.32 and feat["lum"] >= 0.72)
        flash_flags.append(bool(flash))
        flash_int.append(min(1.0, max(feat["lum"], lum_jump + 0.4)))

        shake = jitter[i] >= 0.85 and feat["mag"] >= 0.45
        shake_flags.append(bool(shake))
        shake_int.append(min(1.0, jitter[i] / 3.0))

        zoom = abs(feat["radial"]) >= 0.28 and feat["mag"] >= 0.25
        zoom_flags.append(bool(zoom))
        zoom_int.append(min(1.0, abs(feat["radial"]) / 0.8))

        sat_jump = abs(feat["sat"] - feat["prev_sat"])
        color = (
            feat["hue_delta"] >= 8.0
            and feat["mae"] < 22.0
            and not flash
            and not _near_cut(t, cuts)
        ) or (sat_jump >= 0.18 and feat["mae"] < 22.0 and not flash and not _near_cut(t, cuts))
        color_flags.append(bool(color))
        color_int.append(min(1.0, max(feat["hue_delta"] / 30.0, sat_jump / 0.4)))

        window = mags[max(0, i - 3) : i + 1]
        ramp = False
        ramp_score = abs(acc[i])
        if len(window) >= 3 and not _near_cut(t, cuts, window=0.2) and not shake:
            early = float(np.mean(window[: max(1, len(window) // 2)]))
            late = float(np.mean(window[len(window) // 2 :]))
            if early > 0.05 and (late / early >= 1.7 or early / max(late, 1e-6) >= 1.7) and max(early, late) >= 0.18:
                ramp = True
                ramp_score = abs(late - early)
        ramp_flags.append(bool(ramp))
        ramp_int.append(min(1.0, ramp_score / 0.8))

    events = []
    events.extend(_merge_runs(flash_flags, pair_times, flash_int, "flash_whiteout", min_len=1))
    events.extend(_merge_runs(shake_flags, pair_times, shake_int, "shake", min_len=2))
    events.extend(_merge_runs(zoom_flags, pair_times, zoom_int, "zoom_push_in", min_len=2))
    events.extend(_merge_runs(color_flags, pair_times, color_int, "color_shift", min_len=1))
    events.extend(_merge_runs(ramp_flags, pair_times, ramp_int, "speed_ramp", min_len=1))
    events.sort(key=lambda ev: (ev["start_sec"], ev["type"]))
    return events


def detect_vfx(mp4: str | Path, cut_times_sec: list[float] | None = None, duration_s: float | None = None) -> dict:
    result = {
        "enabled": True,
        "events": [],
        "summary": summarize_vfx([], duration_s or 0.0),
        "skipped_reason": None,
        "error": "",
    }
    path = Path(mp4)
    if not path.exists():
        result["enabled"] = False
        result["skipped_reason"] = "missing_file"
        return result
    try:
        frames, times = read_video_frames(path)
        if len(frames) < 3:
            result["skipped_reason"] = "too_few_frames"
            return result
        events = detect_vfx_from_frames(frames, times, cut_times_sec)
        dur = float(duration_s) if duration_s else (times[-1] if times else 0.0)
        result["events"] = events
        result["summary"] = summarize_vfx(events, dur)
        return result
    except Exception as exc:
        result["error"] = str(exc)[:200]
        result["skipped_reason"] = "vfx_failed"
        return result
