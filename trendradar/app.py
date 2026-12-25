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
        # Weekly public sample only. Reuses a run less than APIFY_INTERVAL_DAYS old
        # and sends maxTotalChargeUsd, so a visitor cannot drain the $5 free tier.
        from trendradar.adapters.apify import hosted_sample

        return jsonify(hosted_sample())

    @app.get("/<path:filename>")
    def assets(filename: str):
        return send_from_directory(PUBLIC_DIR, filename)

    return app
