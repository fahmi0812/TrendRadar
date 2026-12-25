"""Small HTTP helper with a disk cache and a polite pause."""

from __future__ import annotations

import gzip
import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from trendradar.config import CACHE_DIR, load_config

USER_AGENT = "TrendRadarGlobal/1.0 (personal research dashboard; polite cache)"


def fetch_bytes(
    url: str,
    *,
    headers: dict | None = None,
    pause: bool = True,
    timeout: int = 45,
    cache: bool = True,
) -> bytes:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()
    path = CACHE_DIR / key
    if cache and path.exists():
        return path.read_bytes()

    req_headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    if headers:
        req_headers.update(headers)
    request = urllib.request.Request(url, headers=req_headers)
    last_error = None
    payload = b""
    encoding = ""
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = response.read()
                encoding = response.headers.get("Content-Encoding", "")
            last_error = None
            break
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in {429, 500, 502, 503, 504} or attempt == 3:
                raise RuntimeError(f"HTTP {exc.code} for {url}") from exc
            time.sleep(2 ** attempt)
        except urllib.error.URLError as exc:
            last_error = exc
            if attempt == 3:
                raise RuntimeError(f"request failed for {url}: {exc}") from exc
            time.sleep(2 ** attempt)
    if last_error is not None:
        raise RuntimeError(f"request failed for {url}: {last_error}")

    if encoding == "gzip" or payload[:2] == b"\x1f\x8b":
        payload = gzip.decompress(payload)
    if cache:
        path.write_bytes(payload)
    if pause:
        time.sleep(float(load_config().get("request_pause_seconds", 0.8)))
    return payload


def fetch_text(url: str, **kwargs) -> str:
    return fetch_bytes(url, **kwargs).decode("utf-8", "replace")


def fetch_json(url: str, **kwargs):
    return json.loads(fetch_text(url, **kwargs))


def post_json(url: str, body: dict, headers: dict | None = None, timeout: int = 45):
    payload = json.dumps(body).encode("utf-8")
    req_headers = {
        "User-Agent": USER_AGENT,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if headers:
        req_headers.update(headers)
    request = urllib.request.Request(url, data=payload, headers=req_headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
        if response.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
    time.sleep(float(load_config().get("request_pause_seconds", 0.8)))
    return json.loads(raw.decode("utf-8"))


def cache_file(name: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / name
