"""The one record shape every adapter returns."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


FORMATS = ("video", "text", "carousel", "photo", "short_video")
PLATFORMS = (
    "tiktok",
    "instagram",
    "facebook",
    "threads",
    "x",
    "youtube",
    "google",
    "wikipedia",
    "douyin",
)


@dataclass
class Record:
    platform: str
    format: str
    topic: str
    country: str
    date: str
    rank: int | None
    metrics: dict
    source_url: str
    source_name: str
    is_top: bool
    extra: dict = field(default_factory=dict)

    def topic_key(self) -> str:
        return normalize_topic(self.topic)


def normalize_topic(topic: str) -> str:
    text = topic.strip().lower()
    text = text.lstrip("#")
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parse_count(value) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().upper().replace(",", "")
    match = re.fullmatch(r"([0-9]*\.?[0-9]+)\s*([KMB])?", text)
    if not match:
        digits = re.sub(r"[^0-9.]", "", text)
        return float(digits) if digits else None
    number = float(match.group(1))
    scale = {None: 1, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}[match.group(2)]
    return number * scale
