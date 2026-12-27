"""Command line: backfill, daily, schedule, serve, export, videos, bedah, formulas, produce."""

from __future__ import annotations

import argparse
import os
import time
from datetime import date, datetime, timedelta

from trendradar.config import load_config
from trendradar.db import connect
from trendradar.export import export_dashboard
from trendradar.pipeline import run_adapters, run_apify


def main() -> None:
    parser = argparse.ArgumentParser(description="Trend Radar Global")
    sub = parser.add_subparsers(dest="command", required=True)

    backfill = sub.add_parser("backfill", help="Collect history from 2024-01 to today")
    backfill.add_argument("--start", default=None)
    backfill.add_argument("--end", default=None)

    sub.add_parser("daily", help="Collect the latest day from live sources")
    schedule = sub.add_parser("schedule", help="Run the daily job once per day")
    schedule.add_argument("--hour", type=int, default=6, help="UTC hour to run")

    serve = sub.add_parser("serve", help="Serve the dashboard locally")
    serve.add_argument("--port", type=int, default=8000)

    sub.add_parser("export", help="Rewrite public/data from the current database")
    sub.add_parser("apify", help="Collect a small public post sample via Apify")

    videos = sub.add_parser("videos", help="Download a short-video library for bedah")
    videos.add_argument("--out", required=True, help="Library directory")
    videos.add_argument("--markets", default="JP,KR,ID,US")
    videos.add_argument("--top", type=int, default=50)
    videos.add_argument("--under", type=int, default=30)
    videos.add_argument("--links-csv", default=None, help="User-provided Instagram/X (etc) URL list")

    bedah_cmd = sub.add_parser("bedah", help="Layer-1 metrics, sheets, audio/VFX, and report.json")
    bedah_cmd.add_argument("--library", required=True)
    bedah_cmd.add_argument("--workers", type=int, default=2, help="CPU workers for Stage A/C (default 2)")
    bedah_cmd.add_argument("--force", action="store_true", help="Recompute audio/VFX JSON even if cached")
    bedah_cmd.add_argument("--skip-audio-vfx", action="store_true", help="Skip separation, SFX, beats, VFX, AudD")
    bedah_cmd.add_argument("--skip-separation", action="store_true", help="Skip Demucs; tag mix audio instead")
    bedah_cmd.add_argument("--skip-sfx", action="store_true")
    bedah_cmd.add_argument("--skip-vfx", action="store_true")
    bedah_cmd.add_argument("--skip-song", action="store_true", help="Skip optional AudD lookup")

    formulas = sub.add_parser("formulas", help="Validate or publish formulas.json")
    form_sub = formulas.add_subparsers(dest="formulas_cmd", required=True)
    form_sub.add_parser("validate").add_argument("file")
    form_sub.add_parser("publish").add_argument("file")

    produce = sub.add_parser("produce", help="Render a 9:16 short from opportunities and formulas")
    produce.add_argument("--country", default="ID", help="Opportunity country (default ID, fallback WW)")
    produce.add_argument("--topic", default=None, help="Optional topic override")
    produce.add_argument("--formula", default="F04", help="Formula id, or auto for best-fit (default F04)")
    produce.add_argument("--lang", default="id", choices=["id", "en"], help="Narration language")
    produce.add_argument("--broll-dir", default=None, help="Local raw video bank folder")
    produce.add_argument("--output-dir", default=None, help="Run output folder")
    produce.add_argument("--dry-run", action="store_true", help="Write script/shotlist JSON without rendering")

    args = parser.parse_args()
    if args.command == "backfill":
        cfg = load_config()
        start = date.fromisoformat(args.start or cfg["backfill_start"])
        end = date.fromisoformat(args.end) if args.end else date.today()
        result = run_adapters("backfill", start, end)
        print(result["detail"])
    elif args.command == "daily":
        today = date.today()
        result = run_adapters("daily", today, today)
        print(result["detail"])
    elif args.command == "schedule":
        _schedule(args.hour)
    elif args.command == "serve":
        from trendradar.app import create_app

        create_app().run(host="0.0.0.0", port=args.port, debug=False)
    elif args.command == "export":
        conn = connect()
        export_dashboard(conn)
        conn.close()
    elif args.command == "apify":
        os.environ["APIFY_ENABLED"] = "1"
        os.environ["APIFY_FORCE"] = "1"
        result = run_apify()
        print(result["detail"])
    elif args.command == "videos":
        from trendradar.bedah.collect import collect_library

        markets = [code.strip().upper() for code in args.markets.split(",") if code.strip()]
        result = collect_library(
            args.out,
            markets,
            top_n=args.top,
            under_n=args.under,
            links_csv=args.links_csv,
        )
        print(f"videos ok={result['ok']} failed={result['failed']} jobs={result['jobs']}")
    elif args.command == "bedah":
        from trendradar.bedah.analyze import run_bedah

        run_bedah(
            args.library,
            workers=args.workers,
            force=args.force,
            skip_audio_vfx=args.skip_audio_vfx,
            skip_separation=args.skip_separation,
            skip_sfx=args.skip_sfx,
            skip_vfx=args.skip_vfx,
            skip_song=args.skip_song,
        )
    elif args.command == "formulas":
        from trendradar.bedah.formulas import publish_formulas, validate_formulas

        if args.formulas_cmd == "validate":
            payload = validate_formulas(args.file)
            print(f"ok formulas={len(payload['formulas'])} findings={len(payload['findings'])}")
        else:
            publish_formulas(args.file)
    elif args.command == "produce":
        from trendradar.produce.pipeline import run_produce

        run_produce(
            country=args.country,
            topic=args.topic,
            formula=args.formula,
            lang=args.lang,
            broll_dir=args.broll_dir,
            output_dir=args.output_dir,
            dry_run=args.dry_run,
        )


def _schedule(hour: int) -> None:
    print(f"scheduler waiting for daily runs at {hour:02d}:00 UTC", flush=True)
    last_run = None
    while True:
        now = datetime.utcnow()
        if now.hour == hour and last_run != now.date():
            today = date.today()
            run_adapters("daily", today, today)
            last_run = now.date()
        time.sleep(30)


if __name__ == "__main__":
    main()
