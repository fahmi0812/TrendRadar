"""Local dashboard server. The published app uses the static files in public/."""

from __future__ import annotations

import threading

from flask import Flask, jsonify, send_from_directory

from trendradar.config import PUBLIC_DIR

_kickoff_lock = threading.Lock()
_kickoff_started = False


def create_app() -> Flask:
    app = Flask(__name__, static_folder=str(PUBLIC_DIR), static_url_path="")

    @app.get("/")
    def index():
        return send_from_directory(PUBLIC_DIR, "index.html")

    @app.get("/api/posts")
    def api_posts():
        # Public GET only reads the weekly sample. It never starts a paid Apify run.
        from trendradar.adapters.apify import hosted_sample

        try:
            _schedule_weekly_sample()
            return jsonify(hosted_sample(start=False))
        except Exception as exc:
            return jsonify(
                {
                    "status": "error",
                    "posts": [],
                    "detail": str(exc)[:300],
                    "failures": [{"platform": "*", "reason": str(exc)[:240]}],
                }
            )

    @app.get("/<path:filename>")
    def assets(filename: str):
        return send_from_directory(PUBLIC_DIR, filename)

    return app


def _schedule_weekly_sample() -> None:
    """Start at most one weekly sample per process; Apify last-run checks stop repeats."""
    global _kickoff_started
    if _kickoff_started:
        return
    with _kickoff_lock:
        if _kickoff_started:
            return
        _kickoff_started = True
    threading.Thread(target=_run_weekly_sample, daemon=True).start()


def _run_weekly_sample() -> None:
    try:
        from trendradar.adapters.apify import hosted_sample

        hosted_sample(start=True)
    except Exception as exc:
        print(f"apify weekly kickoff skipped: {exc}", flush=True)
