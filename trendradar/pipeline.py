"""Run adapters, store records, then score and export."""

from __future__ import annotations

from datetime import date

from trendradar.adapters import ADAPTERS
from trendradar.adapters import apify as apify_adapter
from trendradar.db import connect, finish_run, insert_records, start_run
from trendradar.export import export_dashboard
from trendradar.score import rebuild_periods, rebalance_sample, rescore, sample_balance


def run_adapters(mode: str, start: date, end: date) -> dict:
    conn = connect()
    run_id = start_run(conn, mode)
    summary = []
    for adapter in ADAPTERS:
        name = getattr(adapter, "NAME", adapter.__name__)
        print(f"adapter {name}", flush=True)
        try:
            records = adapter.collect(mode, start, end)
            stored = insert_records(conn, records)
            summary.append(f"{name}:{stored}")
            print(f"  stored {stored}", flush=True)
        except Exception as exc:
            summary.append(f"{name}:ERROR {exc}")
            print(f"  adapter {name} failed: {exc}", flush=True)
    rescore(conn)
    rebalance_sample(conn)
    rebuild_periods(conn)
    balance = sample_balance(conn)
    export_dashboard(conn)
    detail = "; ".join(summary) + f"; balance={balance}"
    finish_run(conn, run_id, detail)
    conn.close()
    return {"detail": detail, "balance": balance}


def run_apify() -> dict:
    conn = connect()
    run_id = start_run(conn, "apify")
    today = date.today().isoformat()
    conn.execute("DELETE FROM observations WHERE source_name = 'apify' AND observed_on = ?", (today,))
    conn.commit()
    print("adapter apify", flush=True)
    try:
        records = apify_adapter.collect("apify", date.today(), date.today())
        stored = insert_records(conn, records)
        print(f"  stored {stored}", flush=True)
        detail = f"apify:{stored}"
    except Exception as exc:
        detail = f"apify:ERROR {exc}"
        print(f"  adapter apify failed: {exc}", flush=True)
        stored = 0
    rescore(conn)
    rebuild_periods(conn)
    export_dashboard(conn)
    finish_run(conn, run_id, detail)
    conn.close()
    return {"detail": detail, "stored": stored}
