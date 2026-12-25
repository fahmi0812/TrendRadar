"""Command line: backfill, daily, schedule, serve, export."""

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
