"""Stub for Keenable Time Machine. The account does not have it enabled."""

from __future__ import annotations

from datetime import date

from trendradar.records import Record

NAME = "keenable_timemachine"


def collect(mode: str, start: date, end: date) -> list[Record]:
    print("  keenable_timemachine skipped: Time Machine is not enabled", flush=True)
    return []
