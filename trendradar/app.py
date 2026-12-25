"""Local dashboard server. The published app uses the static files in public/."""

from __future__ import annotations

import hmac
import os

from flask import Flask, jsonify, request, send_from_directory

from trendradar.config import PUBLIC_DIR


def create_app() -> Flask:
    app = Flask(__name__, static_folder=str(PUBLIC_DIR), static_url_path="")

    @app.get("/")
    def index():
        return send_from_directory(PUBLIC_DIR, "index.html")

    @app.get("/api/posts")
    def api_posts():
        from trendradar.adapters.apify import hosted_sample

        try:
            result = hosted_sample(start=False)
        except Exception:
            result = {
                "status": "error",
                "posts": [],
                "detail": "Could not load post samples.",
                "failures": [],
                "spent": 0,
            }
        response = jsonify(result)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/collect")
    def api_collect():
        if not _admin_token_ok(request.headers.get("X-Admin-Token", "")):
            return jsonify({"status": "error", "detail": "unauthorized", "posts": [], "failures": []}), 401
        from trendradar.adapters.apify import hosted_sample

        try:
            result = hosted_sample(start=True)
        except Exception:
            result = {
                "status": "error",
                "posts": [],
                "detail": "Collect failed.",
                "failures": [],
                "spent": 0,
            }
        response = jsonify(result)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/<path:filename>")
    def assets(filename: str):
        return send_from_directory(PUBLIC_DIR, filename)

    return app


def _admin_token_ok(provided: str) -> bool:
    expected = os.environ.get("TREND_RADAR_ADMIN_TOKEN", "") or os.environ.get("ADMIN_TOKEN", "")
    if not expected or not provided:
        return False
    left = provided.encode("utf-8")
    right = expected.encode("utf-8")
    if len(left) != len(right):
        hmac.compare_digest(right, right)
        return False
    return hmac.compare_digest(left, right)
