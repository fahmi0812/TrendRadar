"""Layer-1 bedah: ffprobe, scene detect, loudness, OCR, whisper. Resumable."""

from __future__ import annotations

import csv
import json
import math
import re
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from trendradar.bedah import METRICS_COLUMNS
from trendradar.bedah.report import build_report

SCENE_FPS = 5
SCENE_THR = 0.30
SCENE_DEBOUNCE_S = 0.25
OCR_CONF = 75.0


def _key(row: dict) -> str:
    return f"{row['platform']}__{row['country']}__{row['id']}"


def load_jsonl(path: Path) -> dict:
    data = {}
    if not path.exists():
        return data
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "key" in obj:
            data[obj["key"]] = obj
    return data


def append_jsonl(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(obj, ensure_ascii=False) + "\n")


def run_cmd(cmd: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)


def ocr_lang(country: str) -> str:
    if country == "JP":
        return "jpn+eng"
    if country == "KR":
        return "kor+eng"
    if country == "ID":
        return "ind+eng"
    return "eng"


def title_features(title: str, upload_date: str) -> dict:
    text = title or ""
    year = int(upload_date[:4]) if upload_date and len(upload_date) >= 4 and upload_date[:4].isdigit() else 0
    era = "old_<=2024" if 0 < year <= 2024 else ("new_2025_2026" if year >= 2025 else "unknown")
    emoji = re.compile("[\U0001F300-\U0001F9FF\U00002600-\U000027BF\U0001FA00-\U0001FAFF]")
    return {
        "title_len": len(text),
        "hashtag_count": len(re.findall(r"#[^\s#]+", text)),
        "has_jp_brackets": bool(re.search(r"[「」『』【】]", text)),
        "has_emoji": bool(emoji.search(text)),
        "has_number": bool(re.search(r"\d", text)),
        "has_question_or_excl": bool(re.search(r"[?!？！]", text)),
        "upload_year": year,
        "era": era,
    }


def classify_audio(has_audio, mean_vol, speech_ratio, floor_db, active_ratio) -> str:
    if not has_audio or mean_vol is None or mean_vol < -55.0:
        return "silent"
    sr = speech_ratio or 0.0
    floor = floor_db if floor_db is not None else -60.0
    active = active_ratio or 0.0
    if sr >= 0.25:
        if floor > -32.0 or (active - sr) > 0.30:
            return "voice_and_music"
        return "voice_only"
    if active >= 0.45 and mean_vol > -32.0:
        return "music_or_sfx"
    return "ambient_or_sparse"


def wav_energy_stats(wav_path: Path):
    if not wav_path.exists() or wav_path.stat().st_size < 100:
        return None, None, None
    try:
        with wave.open(str(wav_path), "rb") as handle:
            n_frames = handle.getnframes()
            rate = handle.getframerate()
            raw = handle.readframes(n_frames)
            width = handle.getsampwidth()
        if n_frames == 0 or rate == 0 or width != 2:
            return None, None, None
        samples = [
            int.from_bytes(raw[i : i + 2], "little", signed=True) / 32768.0
            for i in range(0, len(raw) - 1, 2)
        ]
        clip_dur = n_frames / float(rate)
        win = max(1, int(rate * 0.1))
        n_win = len(samples) // win
        if n_win == 0:
            rms = math.sqrt(sum(s * s for s in samples) / max(len(samples), 1) + 1e-9)
            return round(clip_dur, 2), round(20 * math.log10(rms), 1), 0.0
        db_frames = []
        for i in range(n_win):
            chunk = samples[i * win : (i + 1) * win]
            rms = math.sqrt(sum(s * s for s in chunk) / len(chunk) + 1e-9)
            db_frames.append(20.0 * math.log10(rms))
        db_frames.sort()
        p20 = db_frames[max(0, int(len(db_frames) * 0.2) - 1)]
        active_ratio = sum(1 for db in db_frames if db > -35.0) / len(db_frames)
        return round(clip_dur, 2), round(p20, 1), round(active_ratio, 3)
    except Exception:
        return None, None, None


def tesseract_words(image: Path, lang: str) -> str:
    try:
        proc = run_cmd(
            ["tesseract", str(image), "stdout", "-l", lang, "--psm", "6", "--oem", "1", "tsv"],
            timeout=15,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""
    words = []
    for line in proc.stdout.splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) < 12:
            continue
        try:
            conf = float(parts[10])
        except ValueError:
            continue
        text = parts[11].strip()
        if conf < OCR_CONF or not text:
            continue
        cjk = re.findall(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", text)
        alnum = re.findall(r"[A-Za-z0-9]", text)
        if len(cjk) >= 2 or len(alnum) >= 3:
            words.append(text)
    return " ".join(words)


def resolve_mp4(library: Path, row: dict) -> Path:
    raw = row.get("file_path") or ""
    path = Path(raw)
    if path.is_absolute() and path.exists():
        return path
    if raw:
        candidate = library / raw
        if candidate.exists():
            return candidate
    return library / "videos" / row["platform"] / row["country"] / f"{row['id']}.mp4"


def process_stage_a(row: dict, library: Path, tmp: Path) -> dict:
    key = _key(row)
    mp4 = resolve_mp4(library, row)
    res = {
        "key": key,
        "status": "ok",
        "error": "",
        "duration_s": None,
        "width": None,
        "height": None,
        "aspect_ratio": None,
        "orientation": "unknown",
        "fps": None,
        "has_audio": False,
        "cut_count": None,
        "shot_count": None,
        "avg_shot_len_s": None,
        "first_cut_s": None,
        "cuts_first_3s": None,
        "cuts_first_5s": None,
        "cut_times_sec": [],
        "mean_vol_db": None,
        "max_vol_db": None,
        "ocr_first_3s_chars": 0,
        "has_text_first_3s": False,
        "ocr_first_3s_sample": "",
        "wav_dur_s": None,
        "wav_floor_db": None,
        "wav_active_ratio": None,
    }
    if not mp4.exists():
        res["status"] = "missing_file"
        res["error"] = "mp4 not found"
        return res
    try:
        probe = run_cmd(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(mp4)],
            timeout=25,
        )
        info = json.loads(probe.stdout) if probe.returncode == 0 and probe.stdout.strip() else {}
        vstream = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
        astream = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
        dur = float(info.get("format", {}).get("duration") or vstream.get("duration") or 0)
        width = int(vstream.get("width") or 0)
        height = int(vstream.get("height") or 0)
        for side in vstream.get("side_data_list") or []:
            rot = side.get("rotation")
            if rot in (-90, 90, -270, 270):
                width, height = height, width
                break
        aspect = round(width / height, 3) if width and height else 0
        if aspect > 1.2:
            orient = "landscape"
        elif aspect > 0.85:
            orient = "square"
        elif aspect > 0:
            orient = "vertical"
        else:
            orient = "unknown"
        fps_str = vstream.get("avg_frame_rate") or vstream.get("r_frame_rate") or "0/1"
        try:
            num, den = fps_str.split("/")
            fps = round(float(num) / float(den), 2) if float(den) > 0 else 0
        except Exception:
            fps = 0
        res.update(
            {
                "duration_s": round(dur, 2),
                "width": width,
                "height": height,
                "aspect_ratio": aspect,
                "orientation": orient,
                "fps": fps,
                "has_audio": astream is not None,
            }
        )
        scene = run_cmd(
            [
                "ffmpeg",
                "-hide_banner",
                "-threads",
                "1",
                "-i",
                str(mp4),
                "-an",
                "-vf",
                f"fps={SCENE_FPS},scale=240:-2,select='gt(scene,{SCENE_THR})',showinfo",
                "-f",
                "null",
                "-",
            ],
            timeout=90,
        )
        cuts = []
        for line in scene.stderr.splitlines():
            if "pts_time:" not in line:
                continue
            match = re.search(r"pts_time:([0-9.]+)", line)
            if not match:
                continue
            t = float(match.group(1))
            if not cuts or (t - cuts[-1]) >= SCENE_DEBOUNCE_S:
                cuts.append(round(t, 2))
        shot_count = len(cuts) + 1
        res.update(
            {
                "cut_count": len(cuts),
                "shot_count": shot_count,
                "avg_shot_len_s": round(dur / shot_count, 2) if dur > 0 else 0,
                "first_cut_s": cuts[0] if cuts else None,
                "cuts_first_3s": sum(1 for c in cuts if c <= 3.0),
                "cuts_first_5s": sum(1 for c in cuts if c <= 5.0),
                "cut_times_sec": cuts,
            }
        )
        wav_path = tmp / "wav" / f"{key}.wav"
        wav_path.parent.mkdir(parents=True, exist_ok=True)
        if res["has_audio"]:
            loud = run_cmd(
                ["ffmpeg", "-hide_banner", "-i", str(mp4), "-vn", "-af", "volumedetect", "-f", "null", "-"],
                timeout=45,
            )
            mean = re.search(r"mean_volume:\s*([-0-9.]+)\s*dB", loud.stderr)
            peak = re.search(r"max_volume:\s*([-0-9.]+)\s*dB", loud.stderr)
            if mean:
                res["mean_vol_db"] = float(mean.group(1))
            if peak:
                res["max_vol_db"] = float(peak.group(1))
            run_cmd(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-y",
                    "-i",
                    str(mp4),
                    "-t",
                    "6",
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-f",
                    "wav",
                    str(wav_path),
                ],
                timeout=30,
            )
            wd, wf, wa = wav_energy_stats(wav_path)
            res["wav_dur_s"] = wd
            res["wav_floor_db"] = wf
            res["wav_active_ratio"] = wa
        times = [t for t in (0.6, 2.2) if t < max(dur - 0.1, 0.7)] or [0.2]
        lang = ocr_lang(row.get("country") or "")
        best_chars = 0
        best_sample = ""
        frames = tmp / "frames"
        frames.mkdir(parents=True, exist_ok=True)
        for idx, t in enumerate(times):
            fpath = frames / f"{key}_{idx}.jpg"
            run_cmd(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-y",
                    "-ss",
                    str(t),
                    "-i",
                    str(mp4),
                    "-threads",
                    "1",
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale='min(480,iw)':-2",
                    "-q:v",
                    "5",
                    str(fpath),
                ],
                timeout=20,
            )
            if fpath.exists():
                sample = tesseract_words(fpath, lang)
                chars = len(re.findall(r"[A-Za-z0-9\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", sample))
                if chars > best_chars:
                    best_chars = chars
                    best_sample = sample[:100]
                try:
                    fpath.unlink()
                except OSError:
                    pass
                if best_chars >= 6:
                    break
        res["ocr_first_3s_chars"] = best_chars
        res["has_text_first_3s"] = best_chars >= 6
        res["ocr_first_3s_sample"] = best_sample
    except Exception as exc:
        res["status"] = "error"
        res["error"] = str(exc)[:200]
    return res


def run_whisper(rows_and_a: list, tmp: Path, stage_b: Path) -> dict:
    done = load_jsonl(stage_b)
    todo = [(row, a) for row, a in rows_and_a if _key(row) not in done]
    if not todo:
        return done
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("faster-whisper is required. pip install -r requirements-bedah.txt") from exc
    model = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=4)
    stage_b.parent.mkdir(parents=True, exist_ok=True)
    for row, a in todo:
        key = _key(row)
        wav_path = tmp / "wav" / f"{key}.wav"
        item = {
            "key": key,
            "hook_lang": "",
            "hook_lang_prob": None,
            "hook_transcript": "",
            "speech_sec_first_6s": 0.0,
            "speech_ratio_first_6s": 0.0,
            "audio_type": "silent",
        }
        if a.get("has_audio") and wav_path.exists() and wav_path.stat().st_size > 1000:
            try:
                import numpy as np

                with wave.open(str(wav_path), "rb") as handle:
                    raw = handle.readframes(handle.getnframes())
                audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                segs, info = model.transcribe(
                    audio,
                    beam_size=1,
                    vad_filter=True,
                    vad_parameters={"min_silence_duration_ms": 250},
                    condition_on_previous_text=False,
                )
                texts = []
                speech_sec = 0.0
                for seg in segs:
                    if seg.text.strip():
                        texts.append(seg.text.strip())
                    speech_sec += max(0.0, float(seg.end) - float(seg.start))
                wd = a.get("wav_dur_s") or 6.0
                sr = min(1.0, round(speech_sec / max(wd, 0.5), 3))
                item["hook_lang"] = info.language or ""
                item["hook_lang_prob"] = round(float(info.language_probability or 0.0), 3)
                item["hook_transcript"] = " ".join(texts)[:200]
                item["speech_sec_first_6s"] = round(speech_sec, 2)
                item["speech_ratio_first_6s"] = sr
                item["audio_type"] = classify_audio(
                    a.get("has_audio"), a.get("mean_vol_db"), sr, a.get("wav_floor_db"), a.get("wav_active_ratio")
                )
            except Exception:
                item["audio_type"] = "error"
        else:
            item["audio_type"] = classify_audio(
                a.get("has_audio"), a.get("mean_vol_db"), 0.0, a.get("wav_floor_db"), a.get("wav_active_ratio")
            )
        append_jsonl(stage_b, item)
        done[key] = item
    return done


def write_metrics(path: Path, rows: list[dict], stage_a: dict, stage_b: dict, stage_c: dict | None = None) -> None:
    from trendradar.bedah.audio_vfx import flatten_metrics

    stage_c = stage_c or {}
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=METRICS_COLUMNS)
        writer.writeheader()
        for row in rows:
            key = _key(row)
            a = stage_a.get(key, {})
            b = stage_b.get(key, {})
            c = flatten_metrics(stage_c[key]) if key in stage_c else {}
            feats = title_features(row.get("title") or "", row.get("upload_date") or "")
            merged = {
                "platform": row.get("platform"),
                "country": row.get("country"),
                "label": row.get("label"),
                "id": row.get("id"),
                "url": row.get("url"),
                "title": row.get("title"),
                "creator": row.get("creator"),
                "upload_date": row.get("upload_date"),
                "views": row.get("views"),
                "likes": row.get("likes"),
                "comments": row.get("comments"),
                "shares": row.get("shares"),
                "source_query": row.get("source_query"),
            }
            for col in METRICS_COLUMNS:
                if col in merged and merged[col] not in (None, ""):
                    continue
                if col in a:
                    merged[col] = a[col]
                elif col in b:
                    merged[col] = b[col]
                elif col in c:
                    merged[col] = c[col]
                elif col in feats:
                    merged[col] = feats[col]
                else:
                    merged[col] = merged.get(col, "")
            writer.writerow({col: "" if merged.get(col) is None else merged.get(col) for col in METRICS_COLUMNS})


def run_bedah(
    library: str | Path,
    workers: int = 4,
    force: bool = False,
    skip_audio_vfx: bool = False,
    skip_separation: bool = False,
    skip_sfx: bool = False,
    skip_vfx: bool = False,
    skip_song: bool = False,
) -> dict:
    root = Path(library)
    manifest = root / "manifest.csv"
    if not manifest.exists():
        raise SystemExit(f"missing {manifest}")
    with manifest.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    out = root / "bedah"
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    stage_a_path = out / "stage_a.jsonl"
    stage_b_path = out / "stage_b.jsonl"
    done_a = load_jsonl(stage_a_path)
    todo = [row for row in rows if _key(row) not in done_a]
    workers = max(1, int(workers or 1))
    if todo:
        print(f"[Stage A] {len(todo)} videos", flush=True)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(process_stage_a, row, root, tmp): row for row in todo}
            for fut in as_completed(futs):
                res = fut.result()
                append_jsonl(stage_a_path, res)
                done_a[res["key"]] = res
    else:
        print(f"[Stage A] all {len(rows)} already done", flush=True)
    done_b = run_whisper([(row, done_a.get(_key(row), {})) for row in rows], tmp, stage_b_path)
    done_c = {}
    if skip_audio_vfx:
        print("[Stage C] skipped (--skip-audio-vfx)", flush=True)
    else:
        from trendradar.bedah.audio_vfx import run_audio_vfx

        done_c = run_audio_vfx(
            rows,
            root,
            out,
            done_a,
            workers=workers,
            force=force,
            skip_separation=skip_separation,
            skip_sfx=skip_sfx,
            skip_vfx=skip_vfx,
            skip_song=skip_song,
        )
    write_metrics(out / "metrics.csv", rows, done_a, done_b, done_c)
    tags_path = out / "visual_tags.csv"
    if not tags_path.exists():
        snap = root / "visual_tags.csv"
        tags_path = snap if snap.exists() else tags_path
    tags = []
    if tags_path.exists():
        with tags_path.open(encoding="utf-8") as handle:
            tags = list(csv.DictReader(handle))
    with (out / "metrics.csv").open(encoding="utf-8") as handle:
        metrics = list(csv.DictReader(handle))
    report = build_report(metrics, tags)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        from trendradar.bedah.sheets import make_sheets

        make_sheets(root, rows, out / "sheets")
    except Exception as exc:
        print(f"[sheets] skipped: {exc}", flush=True)
    print(f"[DONE] metrics={len(metrics)} groups={len(report['groups'])}", flush=True)
    return report
