import json
import os
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from trendradar.bedah.audio_vfx import empty_result, validate_audio_vfx
from trendradar.bedah.beats import BEAT_SYNC_TOLERANCE_S, beat_sync_stats
from trendradar.bedah.formulas import validate_formulas
from trendradar.bedah.sfx import map_category, scores_to_events, summarize_sfx, load_labels
from trendradar.bedah.song import recognize_song, skipped_payload
from trendradar.bedah.vfx import detect_vfx_from_frames, summarize_vfx

ROOT = Path(__file__).resolve().parents[1]


def test_audio_vfx_schema_accepts_empty_payload():
    payload = empty_result("youtube__JP__abc")
    validate_audio_vfx(payload)
    schema = json.loads((ROOT / "schemas" / "audio_vfx.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(payload, schema)
    assert payload["schema_version"] == 1
    assert payload["song_recognition"]["skipped_reason"] == "AUDD_API_TOKEN not set"


def test_audio_vfx_schema_rejects_missing_keys():
    with pytest.raises(jsonschema.ValidationError):
        validate_audio_vfx({"schema_version": 1, "key": "x"})


def test_beat_sync_80ms_window():
    beats = [1.0, 2.0, 3.0]
    cuts = [1.08, 2.081, 2.50]
    stats = beat_sync_stats(cuts, beats, tolerance_s=0.08)
    assert BEAT_SYNC_TOLERANCE_S == 0.08
    assert stats["total_cuts"] == 3
    assert stats["beat_sync_cut_count"] == 1
    assert stats["beat_sync_pct"] == 33.33
    exact = beat_sync_stats([1.0, 2.08], [1.0, 2.0])
    assert exact["beat_sync_cut_count"] == 2
    assert exact["beat_sync_pct"] == 100.0
    none = beat_sync_stats([], [1.0])
    assert none["beat_sync_pct"] == 0.0
    assert none["total_cuts"] == 0


def _base_frame(h=90, w=160, seed=0):
    rng = np.random.default_rng(seed)
    frame = rng.integers(40, 180, size=(h, w, 3), dtype=np.uint8)
    frame[20:70, 30:80] = (30, 90, 200)
    frame[10:25, 100:150] = (200, 40, 40)
    return frame


def _times(n, fps=8.0):
    return [i / fps for i in range(n)]


def test_vfx_detects_flash_whiteout():
    frames = [_base_frame() for _ in range(6)]
    frames[3] = np.full_like(frames[3], 255)
    frames[4] = np.full_like(frames[4], 250)
    events = detect_vfx_from_frames(frames, _times(len(frames)))
    assert any(ev["type"] == "flash_whiteout" for ev in events)


def test_vfx_detects_zoom_push_in():
    import cv2

    base = _base_frame(h=120, w=160, seed=1)
    frames = []
    for i in range(10):
        scale = 1.0 + i * 0.06
        h, w = base.shape[:2]
        nh, nw = int(h * scale), int(w * scale)
        big = cv2.resize(base, (nw, nh), interpolation=cv2.INTER_LINEAR)
        y0 = (nh - h) // 2
        x0 = (nw - w) // 2
        frames.append(big[y0 : y0 + h, x0 : x0 + w])
    events = detect_vfx_from_frames(frames, _times(len(frames)))
    assert any(ev["type"] == "zoom_push_in" for ev in events)


def test_vfx_detects_shake():
    import cv2

    base = _base_frame(seed=2)
    frames = []
    offsets = [0, 6, -7, 8, -6, 7, -8, 5, -6, 7]
    for dx in offsets:
        matrix = np.float32([[1, 0, dx], [0, 1, -dx // 2]])
        frames.append(cv2.warpAffine(base, matrix, (base.shape[1], base.shape[0]), borderMode=cv2.BORDER_REFLECT))
    events = detect_vfx_from_frames(frames, _times(len(frames)))
    assert any(ev["type"] == "shake" for ev in events)


def test_vfx_detects_color_shift():
    import cv2

    frames = []
    base = _base_frame(seed=3)
    for i in range(8):
        frame = base.copy()
        if i >= 4:
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            hsv[..., 0] = (hsv[..., 0].astype(np.int16) + 40) % 180
            frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        frames.append(frame)
    events = detect_vfx_from_frames(frames, _times(len(frames)), cut_times_sec=[])
    assert any(ev["type"] == "color_shift" for ev in events)


def test_vfx_detects_speed_ramp():
    frames = []
    h, w = 90, 160
    positions = [10, 12, 14, 16, 22, 34, 52, 78, 110]
    for x in positions:
        frame = np.full((h, w, 3), 30, dtype=np.uint8)
        x0 = min(w - 20, max(0, x))
        frame[30:60, x0 : x0 + 18] = (20, 220, 40)
        frames.append(frame)
    events = detect_vfx_from_frames(frames, _times(len(frames)))
    assert any(ev["type"] == "speed_ramp" for ev in events)


def test_vfx_summary_density():
    events = [
        {"start_sec": 0.2, "end_sec": 0.5, "type": "shake", "intensity": 0.7, "confidence": 0.7},
        {"start_sec": 1.0, "end_sec": 1.2, "type": "flash_whiteout", "intensity": 0.9, "confidence": 0.9},
    ]
    summary = summarize_vfx(events, duration_s=10)
    assert summary["total"] == 2
    assert summary["counts"]["shake"] == 1
    assert summary["density_per_sec"] == 0.2
    assert summary["density_per_min"] == 12.0


def test_sfx_category_mapping_and_summary():
    assert map_category("Whoosh, swoosh, swish") == "whoosh"
    assert map_category("Thump, thud") == "impact"
    assert map_category("Boom") == "bass_drop"
    assert map_category("Static") == "glitch"
    assert map_category("Burst, pop") == "click_pop"
    assert map_category("Applause") == "applause"
    assert map_category("Laughter") == "laughter"
    assert map_category("Chime") == "bell_chime"
    assert map_category("Speech") is None
    labels = load_labels()
    assert len(labels) == 521
    scores = np.zeros((6, 521), dtype=np.float32)
    whoosh = labels.index("Whoosh, swoosh, swish")
    scores[0, whoosh] = 0.8
    scores[1, whoosh] = 0.7
    events = scores_to_events(scores, labels, duration_s=3.0)
    assert events
    assert events[0]["t_sec"] == 0.0
    assert events[0]["category"] == "whoosh"
    summary = summarize_sfx(events, duration_s=3.0)
    assert summary["total_sfx"] == len(events)
    assert summary["hook_window_sfx_hits"] >= 1
    assert summary["sfx_density_per_sec"] > 0


def test_audd_disabled_without_token(monkeypatch):
    monkeypatch.delenv("AUDD_API_TOKEN", raising=False)
    payload = recognize_song("/tmp/does-not-matter.wav")
    assert payload == skipped_payload()
    assert payload["enabled"] is False
    monkeypatch.setenv("AUDD_API_TOKEN", "   ")
    assert recognize_song(None)["skipped_reason"] == "AUDD_API_TOKEN not set"


def test_audd_enabled_mocked(monkeypatch, tmp_path):
    wav = tmp_path / "music.wav"
    wav.write_bytes(b"RIFF" + b"\x00" * 200)
    monkeypatch.setenv("AUDD_API_TOKEN", "test-token-not-real")

    class FakeResponse:
        def read(self):
            return json.dumps(
                {
                    "status": "success",
                    "result": {
                        "artist": "Test Artist",
                        "title": "Test Song",
                        "album": "Test Album",
                        "release_date": "2024-01-02",
                        "score": 0.91,
                    },
                }
            ).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout=25):
        body = request.data.decode("utf-8", errors="ignore")
        assert "test-token-not-real" in body
        return FakeResponse()

    monkeypatch.setattr("trendradar.bedah.song.urlopen", fake_urlopen)
    payload = recognize_song(wav)
    assert payload["enabled"] is True
    assert payload["matched"] is True
    assert payload["title"] == "Test Song"
    assert payload["artist"] == "Test Artist"
    dumped = json.dumps(payload)
    assert "test-token-not-real" not in dumped
    assert "AUDD_API_TOKEN" not in dumped


def test_formulas_optional_audio_vfx_fields_validate(tmp_path):
    payload = json.loads((ROOT / "public" / "data" / "formulas.json").read_text(encoding="utf-8"))
    payload["formulas"][0]["sfx_per_sec"] = 0.42
    payload["formulas"][0]["beat_sync_pct"] = 61.5
    payload["formulas"][0]["vfx_patterns"] = ["zoom_push_in", "flash_whiteout"]
    payload["formulas"][0]["sound_design"] = "whoosh on first cut, bass drop at reveal"
    path = tmp_path / "formulas.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    checked = validate_formulas(path)
    assert checked["formulas"][0]["beat_sync_pct"] == 61.5
    original = validate_formulas(ROOT / "public" / "data" / "formulas.json")
    assert len(original["formulas"]) == 12
