"""View counts, age, and duration filters for the bedah library. Stdlib only."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone

from trendradar.bedah import MAX_DURATION_S, MIN_UNDER_AGE_DAYS

# Indian L/Cr must be matched before Latin K/M/B. Original yt_discover dropped "1.2L".
_UNIT = (
    r"lakh|lacs|lac|crore|cr|ribu|juta|rb|jt|"
    r"万|億|천|만|억|"
    r"[kmb]|l\b"
)
_VIEW_RE = re.compile(
    rf"([\d]+(?:[.,]\d+)?(?:[.,]\d+)*)\s*({_UNIT})?",
    re.I,
)
_MULT = {
    "万": 10_000,
    "만": 10_000,
    "천": 1_000,
    "억": 100_000_000,
    "億": 100_000_000,
    "rb": 1_000,
    "ribu": 1_000,
    "jt": 1_000_000,
    "juta": 1_000_000,
    "k": 1_000,
    "m": 1_000_000,
    "b": 1_000_000_000,
    "lakh": 100_000,
    "lac": 100_000,
    "lacs": 100_000,
    "l": 100_000,
    "crore": 10_000_000,
    "cr": 10_000_000,
}


def parse_view_count(text) -> int | None:
    """Parse overlay view strings including Indian lakh/crore (1.2L, 2 crore)."""
    if text is None or text == "":
        return None
    if isinstance(text, (int, float)):
        return int(text)
    raw = str(text).replace("\xa0", " ").strip()
    if not raw:
        return None
    match = _VIEW_RE.search(raw)
    if not match:
        digits = re.sub(r"[^0-9.]", "", raw)
        return int(float(digits)) if digits else None
    number = _to_float(match.group(1))
    if number is None:
        return None
    unit = (match.group(2) or "").lower()
    return int(number * _MULT.get(unit, 1))


def _to_float(num: str) -> float | None:
    text = num.strip()
    if not text:
        return None
    if text.count(",") == 1 and text.count(".") == 0 and len(text.split(",")[-1]) <= 2:
        text = text.replace(",", ".")
    else:
        text = text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def parse_age_days(text: str | None) -> int | None:
    if not text:
        return None
    t = text.lower().strip()
    if re.search(
        r"時間前|시간 전|jam (yang )?lalu|hours? ago|hr ago|分前|분 전|"
        r"minutes? ago|min ago|mnt lalu|menit",
        t,
    ):
        return 0
    match = re.search(r"(\d+)\s*(日|일|hari|days?|d ago|h lalu)", t)
    if match:
        return int(match.group(1))
    match = re.search(r"(\d+)\s*(週間|주|minggu|weeks?|w ago|wk|mgg)", t)
    if match:
        return int(match.group(1)) * 7
    match = re.search(r"(\d+)\s*((か|ヶ|ケ)?月|개월|bulan|months?|mo ago|bln|mo\b)", t)
    if match:
        return int(match.group(1)) * 30
    match = re.search(r"(\d+)\s*(年|년|tahun|years?|y ago|yr|thn)", t)
    if match:
        return int(match.group(1)) * 365
    return None


def parse_upload_date(value: str | None) -> date | None:
    if not value:
        return None
    text = str(value).strip()[:10]
    if re.fullmatch(r"\d{8}", text):
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def days_old(upload_date: str | None, today: date | None = None) -> int | None:
    parsed = parse_upload_date(upload_date)
    if parsed is None:
        return None
    return ((today or date.today()) - parsed).days


def under_age_ok(
    *,
    upload_date: str | None = None,
    age_days: int | None = None,
    today: date | None = None,
    min_days: int = MIN_UNDER_AGE_DAYS,
) -> bool:
    """Underperformers must be at least min_days old by real upload date when known."""
    real = days_old(upload_date, today)
    if real is not None:
        return real >= min_days
    if age_days is None:
        return False
    return age_days >= min_days


def too_long(duration_s, max_s: float = MAX_DURATION_S) -> bool:
    try:
        return float(duration_s) > max_s
    except (TypeError, ValueError):
        return False


def format_upload_date(value: str | None) -> str:
    parsed = parse_upload_date(value)
    return parsed.isoformat() if parsed else ""


def utc_today() -> date:
    return datetime.now(timezone.utc).date()
