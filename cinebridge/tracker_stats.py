"""Best-effort seed/leecher lookup for bare magnet hashes.

The public Cue gateway returns only magnet links. This module supplements those
results with live scrape data from a public HTTP tracker. The data is
approximate (one tracker, cached), so callers must treat missing entries as
unknown instead of zero.
"""

from __future__ import annotations

import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx

TRACKER_SOURCE = "open.tracker.cl"
TRACKER_SCRAPE_URL = "http://open.tracker.cl:1337/scrape"
CACHE_TTL = 600
NEGATIVE_TTL = 120
CACHE_MAX = 2000
MAX_HASHES = 48
_TIMEOUT = 2.2
_WORKERS = 10
_cache: dict[str, tuple[float, dict | None]] = {}
_cache_lock = threading.Lock()


def valid_tracker_hash(value: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-fA-F]{40}", str(value or "")))


def _bdecode(raw: bytes):
    """Decode the small bencoded subset used by tracker scrape responses."""

    def parse(pos: int):
        marker = raw[pos : pos + 1]
        if marker == b"d":
            pos += 1
            out = {}
            while raw[pos : pos + 1] != b"e":
                key, pos = parse(pos)
                value, pos = parse(pos)
                out[key] = value
            return out, pos + 1
        if marker == b"i":
            end = raw.index(b"e", pos)
            return int(raw[pos + 1 : end]), end + 1
        if marker == b"l":
            pos += 1
            out = []
            while raw[pos : pos + 1] != b"e":
                value, pos = parse(pos)
                out.append(value)
            return out, pos + 1
        end = raw.index(b":", pos)
        length = int(raw[pos:end])
        return raw[end + 1 : end + 1 + length], end + 1 + length

    return parse(0)[0]


def _fetch_one(info_hash: str) -> dict | None:
    encoded = urllib.parse.quote_from_bytes(bytes.fromhex(info_hash))
    try:
        response = httpx.get(
            f"{TRACKER_SCRAPE_URL}?info_hash={encoded}",
            timeout=httpx.Timeout(_TIMEOUT),
            headers={"User-Agent": "X_Cue/tracker-stats"},
        )
        if response.status_code != 200:
            return None
        files = _bdecode(response.content).get(b"files")
        if not isinstance(files, dict):
            return None
        entry = files.get(bytes.fromhex(info_hash))
        if not isinstance(entry, dict):
            return None
        seeders = int(entry.get(b"complete") or 0)
        leechers = int(entry.get(b"incomplete") or 0)
        if seeders < 0 or leechers < 0:
            return None
        return {
            "seeders": seeders,
            "leechers": leechers,
            "source": TRACKER_SOURCE,
        }
    except Exception:
        return None


def _normalize(values) -> list[str]:
    result = []
    seen = set()
    for value in values or []:
        text = str(value or "").strip().lower()
        if not valid_tracker_hash(text) or text in seen:
            continue
        seen.add(text)
        result.append(text)
        if len(result) >= MAX_HASHES:
            break
    return result


def fetch_tracker_stats(info_hashes, *, now=None, fetcher=None) -> dict[str, dict]:
    """Return cached/live stats for hashes; missing hashes stay unknown."""

    hashes = _normalize(info_hashes)
    if not hashes:
        return {}
    now_ts = float(now() if now else time.time())
    result: dict[str, dict] = {}
    missing: list[str] = []
    with _cache_lock:
        for info_hash in hashes:
            cached = _cache.get(info_hash)
            if cached:
                stamp, value = cached
                ttl = CACHE_TTL if value else NEGATIVE_TTL
                if now_ts - stamp < ttl:
                    if value:
                        result[info_hash] = dict(value)
                    continue
            missing.append(info_hash)
    if not missing:
        return result
    probe = fetcher or _fetch_one
    with ThreadPoolExecutor(max_workers=min(_WORKERS, len(missing))) as executor:
        futures = {executor.submit(probe, info_hash): info_hash for info_hash in missing}
        for future in as_completed(futures):
            info_hash = futures[future]
            try:
                value = future.result()
            except Exception:
                value = None
            if not isinstance(value, dict):
                value = None
            else:
                seeders = int(value.get("seeders") or 0)
                leechers = int(value.get("leechers") or 0)
                value = {
                    "seeders": max(0, seeders),
                    "leechers": max(0, leechers),
                    "source": str(value.get("source") or TRACKER_SOURCE)[:80],
                }
            with _cache_lock:
                _cache[info_hash] = (now_ts, value)
                while len(_cache) > CACHE_MAX:
                    oldest = min(_cache, key=lambda key: _cache[key][0])
                    _cache.pop(oldest, None)
            if value:
                result[info_hash] = dict(value)
    return result


def clear_tracker_cache() -> None:
    with _cache_lock:
        _cache.clear()
