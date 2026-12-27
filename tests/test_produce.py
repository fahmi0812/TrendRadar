import json
import os
import subprocess
import sys
from pathlib import Path

from trendradar.produce.script import build_script, template_script, validate_script
from trendradar.produce.select import (
    best_fit_formula,
    load_formulas,
    load_opportunities,
    select_formula,
    select_opportunity,
)
from trendradar.produce.voice import pick_voice, retime_scenes

ROOT = Path(__file__).resolve().parents[1]


def test_select_id_opportunity_and_ww_fallback():
    rows = load_opportunities()
    chosen = select_opportunity(rows, country="ID")
    assert chosen["country"] == "ID"
    assert chosen["topic"]
    assert chosen["fallback_country"] is False

    missing = select_opportunity(rows, country="ZZ")
    assert missing["country"] == "WW"
    assert missing["fallback_country"] is True


def test_custom_topic_override():
    rows = load_opportunities()
    chosen = select_opportunity(rows, country="ID", topic="kopi susu gula aren")
    assert "kopi susu" in chosen["topic"].casefold()


def test_default_formula_is_f04_and_auto_best_fit():
    payload = load_formulas()
    default = select_formula(payload, "F04", "ID")
    assert default["id"] == "F04"
    auto = best_fit_formula(payload, "ID")
    assert auto["aspect"] == "9:16"
    assert auto["id"].startswith("F")


def test_template_shotlist_follows_formula_pacing():
    formulas = load_formulas()
    opportunity = select_opportunity(load_opportunities(), country="ID")
    formula = select_formula(formulas, "F04", "ID")
    script = template_script(opportunity, formula, formulas, lang="id")
    validate_script(script)
    assert script["source"] == "template"
    assert script["hook_0_3s"]
    assert len(script["scenes"]) == 8
    assert 15 <= script["duration_target_s"] <= 20
    first = script["scenes"][0]
    assert first["motion"] == "push_in"
    assert len(first["caption"].split()) <= 6
    for scene in script["scenes"]:
        assert 1.5 <= scene["duration_s"] <= 2.5
        assert scene["broll_query"]
        assert scene["narration"]
    assert any(scene.get("sfx") == "bell_chime" for scene in script["scenes"])


def test_english_template_and_voice_names():
    formulas = load_formulas()
    opportunity = {"topic": "Christmas", "topic_key": "christmas", "country": "ID"}
    formula = select_formula(formulas, "F04", "ID")
    script = build_script(opportunity, formula, formulas, lang="en")
    assert script["lang"] == "en"
    assert "99" in script["hook_0_3s"]
    assert pick_voice("id") == "id-ID-ArdiNeural"
    assert pick_voice("en") == "en-US-AndrewNeural"


def test_retime_scenes_covers_voice_duration():
    script = {
        "duration_target_s": 16,
        "scenes": [
            {"duration_s": 2.0, "caption": "a"},
            {"duration_s": 2.0, "caption": "b"},
            {"duration_s": 2.0, "caption": "c"},
            {"duration_s": 2.0, "caption": "d"},
            {"duration_s": 2.0, "caption": "e"},
            {"duration_s": 2.0, "caption": "f"},
            {"duration_s": 2.0, "caption": "g"},
            {"duration_s": 2.0, "caption": "h"},
        ],
    }
    updated = retime_scenes(script, {"duration_s": 18.0})
    total = sum(scene["duration_s"] for scene in updated["scenes"])
    assert 15 <= total <= 20
    assert all(1.5 <= scene["duration_s"] <= 2.5 for scene in updated["scenes"])
    assert updated["scenes"][1]["start_s"] > 0


def test_produce_dry_run_writes_script(tmp_path):
    out = tmp_path / "dry"
    env = os.environ.copy()
    env.pop("OPENAI_API_KEY", None)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "trendradar",
            "produce",
            "--country",
            "ID",
            "--dry-run",
            "--output-dir",
            str(out),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    script = json.loads((out / "script.json").read_text(encoding="utf-8"))
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["dry_run"] is True
    assert script["formula_id"] == "F04"
    assert script["scenes"]
    assert "dry-run" in result.stdout


def test_produce_zero_key_smoke_renders_vertical_mp4(tmp_path):
    out = tmp_path / "smoke"
    env = os.environ.copy()
    for key in ("OPENAI_API_KEY", "PEXELS_API_KEY", "PIXABAY_API_KEY"):
        env.pop(key, None)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "trendradar",
            "produce",
            "--country",
            "ID",
            "--formula",
            "F04",
            "--lang",
            "id",
            "--output-dir",
            str(out),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    video = out / "video.mp4"
    assert video.exists()
    probe = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(video),
            ],
            text=True,
        )
    )
    video_stream = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
    audio_stream = next(stream for stream in probe["streams"] if stream["codec_type"] == "audio")
    duration = float(probe["format"]["duration"])
    assert int(video_stream["width"]) == 1080
    assert int(video_stream["height"]) == 1920
    assert audio_stream["codec_type"] == "audio"
    assert 10 <= duration <= 25
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["width"] == 1080
    assert manifest["height"] == 1920
    assert (out / "script.json").exists()
