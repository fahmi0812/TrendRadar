"""Local dashboard server. The published app uses the static files in public/."""

from __future__ import annotations

from flask import Flask, jsonify, send_from_directory

from trendradar.config import PUBLIC_DIR


def create_app() -> Flask:
    app = Flask(__name__, static_folder=str(PUBLIC_DIR), static_url_path="")

    @app.get("/")
    def index():
        return send_from_directory(PUBLIC_DIR, "index.html")

    @app.get("/api/posts")
    def api_posts():
        # Read first. Only POST actor runs if this week has no sample yet; Apify
        # last-run checks and maxTotalChargeUsd stop a public client from repeating it.
        from trendradar.adapters.apify import hosted_sample

        try:
            result = hosted_sample(start=False)
            if result.get("status") == "empty":
                result = hosted_sample(start=True)
            return jsonify(result)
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
