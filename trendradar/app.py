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
        # Harvest last Apify datasets. If this week has none, start actors in this
        # request and wait briefly. Existing runs plus maxTotalChargeUsd cap repeats.
        from trendradar.adapters.apify import hosted_sample

        try:
            result = hosted_sample(start=True)
            response = jsonify(result)
            response.headers["Cache-Control"] = "no-store"
            return response
        except Exception as exc:
            return jsonify(
                {
                    "status": "error",
                    "posts": [],
                    "detail": str(exc)[:300],
                    "failures": [{"platform": "*", "reason": str(exc)[:240]}],
                    "spent": 0,
                }
            )

    @app.get("/<path:filename>")
    def assets(filename: str):
        return send_from_directory(PUBLIC_DIR, filename)

    return app
