"""Mikan Project RSS tracking and automatic Xunlei submission.

Only public RSS feeds are used. X_Cue never stores Mikan account cookies or
passwords; the user can paste a bangumi page URL/ID or an RSS URL.
"""

from __future__ import annotations

import contextlib
import email.utils
import html
import json
import re
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from . import __version__
from .core import is_safe_user_error


MIKAN_BASE = "https://mikanime.tv"
MIKAN_HOSTS = {"mikanime.tv", "www.mikanime.tv", "mikanani.me", "www.mikanani.me"}
FEED_PATH = "/RSS/Bangumi"
SUBS_KEY = "mikan_subscriptions"
AUTO_KEY = "mikan_auto_download"
LAST_POLL_KEY = "mikan_last_poll"
POLL_INTERVAL = 600
PAGE_CACHE_TTL = 300
PAGE_CACHE_MAX = 32
SEASON_NAMES = ("冬", "春", "夏", "秋")
SEASON_LABELS = {"冬": "冬季", "春": "春季", "夏": "夏季", "秋": "秋季"}
SHANGHAI = ZoneInfo("Asia/Shanghai")
USER_AGENT = f"X_Cue/{__version__} (self-hosted anime RSS tracker; https://github.com/zhangjunmiao123/X_Cue)"
MIKAN_IMAGE_RE = re.compile(r"images/Bangumi/\d{6}/[0-9a-f]+\.(?:jpg|jpeg|png|webp)", re.I)

_BATCH_PATTERNS = (
    re.compile(r"\[\s*\d{1,4}\s*[-~–—]\s*\d{1,4}\s*\]"),
    re.compile(r"\s[-–—]\s*\d{1,4}\s*[-~–—]\s*\d{1,4}(?=\s|[\[\(]|$)"),
    re.compile(r"第?\s*\d{1,4}\s*[-~–—]\s*\d{1,4}\s*[集话話季]"),
    re.compile(r"(?i)\bS\d{1,2}\s*[-~–—]\s*S?\d{1,2}\b"),
    re.compile(r"全\s*\d{1,4}\s*[集话話]"),
    re.compile(r"(?i)\b(?:batch|complete|全集|合集|合辑)\b"),
)
_EPISODE_PATTERNS = (
    re.compile(r"(?i)\bS\d{1,2}E(\d{1,4})(?:v\d+)?\b"),
    re.compile(r"第\s*(\d{1,4})\s*[集话話]"),
    re.compile(r"\s[-–—]\s*(\d{1,4})(?:v\d+)?(?=\s|[\[\(【]|$)"),
    re.compile(r"(?i)(?:^|[^A-Za-z])(?:EP?)\s*(\d{1,4})(?:v\d+)?\b"),
)


def new_client():
    return httpx.Client(
        timeout=httpx.Timeout(15.0, connect=8.0),
        follow_redirects=False,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.8",
        },
    )


def normalize_mikan_input(value: str) -> dict:
    """Resolve a Mikan page/RSS URL or a bare Bangumi id to a public RSS URL."""

    text = str(value or "").strip()
    if not text:
        raise ValueError("请填写 Mikan 番剧 RSS 或番剧页面链接")
    if "." in text and "://" not in text and not text.isdigit():
        text = "https://" + text
    if text.isdigit():
        if not (1 <= len(text) <= 9):
            raise ValueError("Mikan 番剧 ID 格式不正确")
        bangumi_id = str(int(text))
        return {
            "rss_url": f"{MIKAN_BASE}{FEED_PATH}?{urlencode({'bangumiId': bangumi_id})}",
            "bangumi_id": bangumi_id,
            "subgroup_id": "",
        }
    parsed = urlsplit(text)
    if parsed.scheme not in ("http", "https") or parsed.username or parsed.password:
        raise ValueError("请填写有效的 Mikan 链接")
    if (parsed.hostname or "").lower() not in MIKAN_HOSTS:
        raise ValueError("仅支持 Mikan Project（mikanime.tv / mikanani.me）的公开链接")
    path = parsed.path or "/"
    page_match = re.fullmatch(r"/Home/Bangumi/(\d{1,9})/?", path)
    if page_match:
        bangumi_id = str(int(page_match.group(1)))
        return {
            "rss_url": f"{MIKAN_BASE}{FEED_PATH}?{urlencode({'bangumiId': bangumi_id})}",
            "bangumi_id": bangumi_id,
            "subgroup_id": "",
        }
    if path.rstrip("/") != FEED_PATH:
        if path.startswith("/RSS/Classic") or path.startswith("/RSS/Classic/"):
            raise ValueError("请粘贴具体番剧的 RSS，不支持整个 Mikan 全站 RSS")
        raise ValueError("仅支持 Mikan 番剧 RSS 或 /Home/Bangumi/<ID> 页面链接")
    query = {}
    for key, values in parse_qs(parsed.query, keep_blank_values=False).items():
        if values:
            query[key.casefold()] = str(values[0]).strip()
    bangumi_raw = query.get("bangumiid", "")
    subgroup_raw = query.get("subgroupid", "")
    if not bangumi_raw.isdigit() or not (1 <= len(bangumi_raw) <= 9):
        raise ValueError("Mikan RSS 缺少有效的 bangumiId")
    params = {"bangumiId": str(int(bangumi_raw))}
    if subgroup_raw:
        if not subgroup_raw.isdigit():
            raise ValueError("Mikan 字幕组 ID 格式不正确")
        params["subgroupid"] = str(int(subgroup_raw))
    return {
        "rss_url": f"{MIKAN_BASE}{FEED_PATH}?{urlencode(params)}",
        "bangumi_id": str(int(bangumi_raw)),
        "subgroup_id": params.get("subgroupid", ""),
    }


def clean_channel_title(value: str) -> str:
    text = re.sub(r"^Mikan Project\s*[-–—]\s*", "", str(value or "").strip(), flags=re.I).strip()
    return "" if text.casefold() == "mikan project" else text


def is_batch_title(title: str) -> bool:
    return any(pattern.search(title or "") for pattern in _BATCH_PATTERNS)


def extract_episode(title: str) -> int | None:
    for pattern in _EPISODE_PATTERNS:
        match = pattern.search(title or "")
        if match:
            try:
                value = int(match.group(1))
            except (TypeError, ValueError):
                continue
            if 0 < value < 10000:
                return value
    return None


def release_resolution(title: str) -> int:
    text = str(title or "").casefold()
    if re.search(r"(?<![0-9a-z])(?:2160p|4k|uhd)(?![0-9a-z])|3840\s*[x×]\s*2160", text):
        return 2160
    if re.search(r"(?<![0-9a-z])1080[pi](?![0-9a-z])|1920\s*[x×]\s*1080", text):
        return 1080
    if re.search(r"(?<![0-9a-z])720p?(?![0-9a-z])|1280\s*[x×]\s*720", text):
        return 720
    if re.search(r"(?<![0-9a-z])480p?(?![0-9a-z])", text):
        return 480
    return 0


def make_release_key(title: str, guid: str) -> str:
    if is_batch_title(title):
        return f"batch:{guid}"
    episode = extract_episode(title)
    return f"ep:{episode}" if episode is not None else f"guid:{guid}"


def choose_release(candidates: list[dict], quality_pref: str) -> dict | None:
    pref = quality_pref if quality_pref in ("auto", "1080p", "1080p_only") else "1080p"
    usable = candidates
    if pref == "1080p_only":
        usable = [item for item in candidates if item.get("resolution") == 1080]
        if not usable:
            return None
    if pref == "1080p":
        return max(
            usable,
            key=lambda item: (
                1 if item.get("resolution") == 1080 else 0,
                int(item.get("resolution") or 0),
                int(item.get("pub_ts") or 0),
            ),
        )
    return max(
        usable,
        key=lambda item: (
            int(item.get("resolution") or 0),
            int(item.get("pub_ts") or 0),
        ),
    )


def magnet_from_enclosure(url: str, title: str) -> str:
    if not url:
        return ""
    parsed = urlsplit(str(url))
    if (parsed.hostname or "").lower() not in MIKAN_HOSTS:
        return ""
    match = re.search(r"/([0-9a-fA-F]{40})\.torrent(?:$|\?)", parsed.path)
    if not match:
        return ""
    return f"magnet:?xt=urn:btih:{match.group(1).lower()}&dn={quote(title or 'Mikan release')}"


def parse_feed(data: bytes) -> tuple[str, list[dict]]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValueError("Mikan RSS 格式无法识别") from exc
    channel = root.find("channel")
    if channel is None:
        raise ValueError("Mikan RSS 缺少 channel")
    channel_title = clean_channel_title(channel.findtext("title") or "")
    items = []
    for node in channel.findall("item"):
        title = (node.findtext("title") or "").strip()
        if not title:
            continue
        guid = (node.findtext("guid") or node.findtext("link") or title).strip()
        link = (node.findtext("link") or "").strip()
        parsed_link = urlsplit(link)
        if parsed_link.scheme not in ("http", "https") or not parsed_link.hostname:
            link = ""
        enclosure = node.find("enclosure")
        torrent_url = enclosure.get("url", "") if enclosure is not None else ""
        magnet = magnet_from_enclosure(torrent_url, title)
        if not magnet:
            continue
        published = 0
        try:
            dt = email.utils.parsedate_to_datetime(node.findtext("pubDate") or "")
            published = int(dt.timestamp())
        except (TypeError, ValueError, OverflowError):
            published = 0
        size = 0
        with contextlib.suppress(TypeError, ValueError):
            size = int(enclosure.get("length") or 0)
        items.append(
            {
                "guid": guid,
                "title": title,
                "link": link,
                "magnet": magnet,
                "pub_ts": published,
                "size": size,
                "key": make_release_key(title, guid),
                "episode": extract_episode(title),
                "resolution": release_resolution(title),
            }
        )
    items.sort(key=lambda item: (int(item.get("pub_ts") or 0), item.get("title") or ""), reverse=True)
    return channel_title, items


def _mikan_season(now: datetime | None = None) -> tuple[int, str]:
    current = now or datetime.now(SHANGHAI)
    return current.year, SEASON_NAMES[(current.month - 1) // 3]


def _mikan_season_label(year: int, season: str) -> str:
    return f"{year} {SEASON_LABELS.get(season, season)}番组"


def _mikan_season_options(now: datetime | None = None, min_year: int = 2012) -> list[dict]:
    current = now or datetime.now(SHANGHAI)
    year, season = _mikan_season(current)
    index = SEASON_NAMES.index(season)
    options: list[dict] = []

    def add(option_year: int, option_index: int):
        option_season = SEASON_NAMES[option_index]
        option = {
            "year": option_year,
            "season": option_season,
            "label": _mikan_season_label(option_year, option_season),
        }
        if option not in options:
            options.append(option)

    next_index = (index + 1) % 4
    add(year + (1 if next_index == 0 else 0), next_index)
    loop_year, loop_index = year, index
    while loop_year >= min_year:
        add(loop_year, loop_index)
        loop_index -= 1
        if loop_index < 0:
            loop_year -= 1
            loop_index = 3
    return options


def _plain_text(value) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))).strip()


def valid_mikan_image_rel(rel: str) -> bool:
    return bool(MIKAN_IMAGE_RE.fullmatch(str(rel or "")))


def _mikan_proxy_poster(src: str) -> str:
    """Map a Mikan CDN poster to the local cache route allowed by the CSP."""
    if not src:
        return ""
    parts = urlsplit(src)
    if (parts.hostname or "").lower() not in MIKAN_HOSTS:
        return ""
    rel = parts.path.lstrip("/")
    return "/api/mikan/image/" + rel if valid_mikan_image_rel(rel) else ""


def fetch_mikan_image(rel: str, limit: int = 5 * 1024 * 1024) -> bytes:
    if not valid_mikan_image_rel(rel):
        raise ValueError("Mikan 图片地址不受信任")
    url = f"{MIKAN_BASE}/{rel}?{urlencode({'width': 400, 'height': 400, 'format': 'webp'})}"
    with httpx.Client(
        timeout=httpx.Timeout(15.0, connect=8.0),
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"},
    ) as client:
        response = client.get(url)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if not content_type.startswith("image/"):
            raise ValueError("Mikan 图片类型不正确")
        data = bytearray()
        for chunk in response.iter_bytes():
            data.extend(chunk)
            if len(data) > limit:
                raise ValueError("Mikan 图片超过大小限制")
        if not data:
            raise ValueError("Mikan 图片为空")
        return bytes(data)


def parse_mikan_schedule(fragment: str) -> dict[str, list[dict]]:
    """Parse the weekday / movie / OVA HTML fragments returned by Mikan."""
    days: dict[str, list[dict]] = {str(index): [] for index in range(9)}
    starts = [
        (match.start(), match.group(1))
        for match in re.finditer(r'<div class="sk-bangumi" data-dayofweek="(\d+)">', fragment, re.I)
    ]
    for position, (start, day) in enumerate(starts):
        end = starts[position + 1][0] if position + 1 < len(starts) else len(fragment)
        section = fragment[start:end]
        seen: set[str] = set()
        for card in re.finditer(r"<li\b[^>]*>(.*?)</li>", section, re.S | re.I):
            block = card.group(1)
            id_match = re.search(r'data-bangumiid="(\d+)"', block, re.I)
            if not id_match:
                continue
            link_match = re.search(
                r'<a\b[^>]*href="/Home/Bangumi/(\d+)"[^>]*>(.*?)</a>',
                block,
                re.S | re.I,
            )
            if not link_match:
                continue
            title_match = re.search(r'title="([^"]+)"', link_match.group(0), re.I)
            title = html.unescape(title_match.group(1)) if title_match else _plain_text(link_match.group(2))
            id_value = id_match.group(1)
            if not title or id_value in seen:
                continue
            seen.add(id_value)
            poster_match = re.search(r'data-src="([^"]+)"', block, re.I)
            poster = html.unescape(poster_match.group(1)) if poster_match else ""
            if poster.startswith("/images/"):
                poster = MIKAN_BASE + poster
            updated_match = re.search(
                r'<div[^>]*class="[^"]*date-text[^"]*"[^>]*>(.*?)</div>',
                block,
                re.S | re.I,
            )
            updated = _plain_text(updated_match.group(1)) if updated_match else ""
            days.setdefault(day, []).append(
                {
                    "id": id_value,
                    "title": title,
                    "poster": poster,
                    "image": _mikan_proxy_poster(poster),
                    "updated": updated,
                    "url": f"{MIKAN_BASE}/Home/Bangumi/{id_value}",
                }
            )
    return days


def parse_mikan_subgroups(text: str) -> list[dict]:
    """Extract release groups and their RSS ids from a Mikan bangumi page."""
    raw = text or ""
    groups = []
    seen = set()
    markers = list(
        re.finditer(
            r'<div\b[^>]*class="[^"]*subgroup-scroll-top-(\d+)[^"]*"[^>]*>\s*</div>',
            raw,
            re.I,
        )
    )
    if markers:
        for index, marker in enumerate(markers):
            group_id = marker.group(1)
            if group_id in seen:
                continue
            end = markers[index + 1].start() if index + 1 < len(markers) else len(raw)
            block = raw[marker.start() : end]
            name_match = re.search(
                r'<a\b[^>]*href="/Home/PublishGroup/\d+"[^>]*>(.*?)</a>',
                block,
                re.S | re.I,
            )
            name = _plain_text(name_match.group(1)) if name_match else ""
            if not name:
                continue
            dates = re.findall(r"\b(\d{4}/\d{2}/\d{2})\s+\d{1,2}:\d{2}\b", block)
            seen.add(group_id)
            groups.append(
                {
                    "id": group_id,
                    "name": name,
                    "updated": max(dates) if dates else "",
                }
            )
        groups.sort(key=lambda item: item["updated"], reverse=True)
        return groups
    pattern = re.compile(
        r'<div\b[^>]*class="[^"]*subgroup-text[^"]*"[^>]*id="(\d+)"[^>]*>(.*?)</div>',
        re.S | re.I,
    )
    for match in pattern.finditer(raw):
        group_id, block = match.group(1), match.group(2)
        if group_id in seen:
            continue
        name_match = re.search(
            r'<a\b[^>]*href="/Home/PublishGroup/\d+"[^>]*>(.*?)</a>',
            block,
            re.S | re.I,
        )
        name = _plain_text(name_match.group(1)) if name_match else ""
        if not name:
            continue
        seen.add(group_id)
        groups.append({"id": group_id, "name": name, "updated": ""})
    return groups


class MikanTracker:
    def __init__(self, store, enqueue, client_factory=None, clock=None):
        self.store = store
        self._enqueue = enqueue
        self._client_factory = client_factory or new_client
        self._clock = clock or time.time
        self._lock = threading.RLock()
        self._poll_guard = threading.Lock()
        try:
            self._last_poll = float(store.get_setting(LAST_POLL_KEY, "0") or 0)
        except (TypeError, ValueError):
            self._last_poll = 0.0
        self._browse_lock = threading.RLock()
        self._browse_cache: dict[tuple[int, str], tuple[float, dict]] = {}
        self._subgroup_cache: dict[str, tuple[float, list[dict]]] = {}
        self._page_cache: dict[str, tuple[float, str]] = {}

    def _cache_page(self, bangumi_id: str, now_ts: float, raw: str) -> None:
        with self._browse_lock:
            self._page_cache[bangumi_id] = (now_ts, raw)
            while len(self._page_cache) > PAGE_CACHE_MAX:
                oldest = min(self._page_cache, key=lambda key: self._page_cache[key][0])
                self._page_cache.pop(oldest, None)

    def _now(self) -> float:
        return float(self._clock())

    def _decode_subs(self) -> list[dict]:
        raw = self.store.get_setting(SUBS_KEY, "")
        if not raw:
            return []
        try:
            value = json.loads(raw)
        except (TypeError, ValueError):
            return []
        if not isinstance(value, list):
            return []
        return [dict(item) for item in value if isinstance(item, dict) and item.get("id")]

    def _save_subs(self, subs: list[dict]) -> None:
        self.store.set_setting(SUBS_KEY, json.dumps(subs, ensure_ascii=False))

    def _global_auto(self) -> bool:
        return self.store.get_setting(AUTO_KEY, "1") != "0"

    def _has_downloader(self) -> bool:
        try:
            return any(
                connection.get("enabled") and connection.get("kind") in ("xunlei", "cd2")
                for connection in self.store.connections()
            )
        except Exception:
            return False

    def _quality_pref(self) -> str:
        value = self.store.get_setting("quality_pref", "") or "1080p"
        return value if value in ("auto", "1080p", "1080p_only") else "1080p"

    @staticmethod
    def _public_sub(sub: dict) -> dict:
        return {
            "id": sub.get("id") or "",
            "name": sub.get("name") or "",
            "rss_url": sub.get("rss_url") or "",
            "bangumi_id": sub.get("bangumi_id") or "",
            "subgroup_id": sub.get("subgroup_id") or "",
            "subgroup_name": sub.get("subgroup_name") or "",
            "target": str(sub.get("target") or "anime"),
            "enabled": bool(sub.get("enabled", True)),
            "auto_download": bool(sub.get("auto_download", True)),
            "added_at": float(sub.get("added_at") or 0),
            "last_checked": float(sub.get("last_checked") or 0),
            "last_error": str(sub.get("last_error") or ""),
            "latest": list(sub.get("latest") or []),
            "last_download": sub.get("last_download") or None,
            "downloaded_count": len(sub.get("downloaded") or []),
        }

    def public_state(self) -> dict:
        with self._lock:
            subs = self._decode_subs()
            return {
                "auto_download": self._global_auto(),
                "poll_interval": POLL_INTERVAL,
                "last_poll": self._last_poll,
                "downloader_available": self._has_downloader(),
                "quality_pref": self._quality_pref(),
                "subscriptions": [self._public_sub(sub) for sub in subs],
            }

    def browse_season(self, year=None, season=None) -> dict:
        now_dt = datetime.fromtimestamp(self._now(), SHANGHAI)
        current_year, current_season = _mikan_season(now_dt)
        value = str(season or "").strip()
        aliases = {"winter": "冬", "spring": "春", "summer": "夏", "fall": "秋", "autumn": "秋"}
        season_key = aliases.get(value.casefold(), value) or current_season
        if season_key not in SEASON_NAMES:
            raise ValueError("无效的 Mikan 季度")
        try:
            season_year = int(year) if year is not None else current_year
        except (TypeError, ValueError):
            raise ValueError("无效的 Mikan 年份") from None
        if season_year < 2000 or season_year > current_year + 1:
            raise ValueError("无效的 Mikan 年份")
        cache_key = (season_year, season_key)
        now_ts = self._now()
        with self._browse_lock:
            cached = self._browse_cache.get(cache_key)
            if cached and now_ts - cached[0] < 900:
                return cached[1]
        client = self._client_factory()
        try:
            response = client.get(
                MIKAN_BASE + "/Home/BangumiCoverFlowByDayOfWeek",
                params={"year": season_year, "seasonStr": season_key},
                headers={
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9",
                },
            )
            response.raise_for_status()
            days = parse_mikan_schedule(response.text)
        except Exception:
            raise ValueError("Mikan 番组表暂时无法读取，请稍后重试") from None
        finally:
            with contextlib.suppress(Exception):
                client.close()
        payload = {
            "ok": True,
            "year": season_year,
            "season": season_key,
            "label": _mikan_season_label(season_year, season_key),
            "default_day": (now_dt.weekday() + 1) % 7,
            "today": now_dt.date().isoformat(),
            "seasons": _mikan_season_options(now_dt),
            "days": days,
            "fetched_at": int(now_ts),
        }
        with self._browse_lock:
            self._browse_cache[cache_key] = (now_ts, payload)
        return payload

    def subgroups(self, bangumi_id) -> list[dict]:
        value = str(bangumi_id or "").strip()
        if not value.isdigit() or not (1 <= len(value) <= 9):
            raise ValueError("Mikan 番剧 ID 格式不正确")
        value = str(int(value))
        now_ts = self._now()
        with self._browse_lock:
            cached = self._subgroup_cache.get(value)
            if cached and now_ts - cached[0] < 900:
                return [dict(group) for group in cached[1]]
        client = self._client_factory()
        try:
            response = client.get(
                f"{MIKAN_BASE}/Home/Bangumi/{value}",
                headers={
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9",
                },
            )
            response.raise_for_status()
            page_source = response.text
            groups = parse_mikan_subgroups(page_source)
        except Exception:
            raise ValueError("Mikan 字幕组暂时无法读取，请稍后重试") from None
        finally:
            with contextlib.suppress(Exception):
                client.close()
        if not groups:
            raise ValueError("Mikan 未返回该番剧的字幕组")
        with self._browse_lock:
            self._subgroup_cache[value] = (now_ts, [dict(group) for group in groups])
        if page_source:
            self._cache_page(value, now_ts, page_source)
        return groups

    def page_html(self, bangumi_id) -> str:
        value = str(bangumi_id or "").strip()
        if not value.isdigit() or not (1 <= len(value) <= 9):
            raise ValueError("Mikan 番剧 ID 格式不正确")
        value = str(int(value))
        now_ts = self._now()
        with self._browse_lock:
            cached = self._page_cache.get(value)
            if cached and now_ts - cached[0] < PAGE_CACHE_TTL:
                return cached[1]
        client = self._client_factory()
        try:
            response = client.get(
                f"{MIKAN_BASE}/Home/Bangumi/{value}",
                headers={
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9",
                },
            )
            response.raise_for_status()
            raw = response.text
        except Exception:
            with self._browse_lock:
                stale = self._page_cache.get(value)
            if stale:
                return stale[1]
            raise ValueError("Mikan 番剧页面暂时无法读取，请稍后重试") from None
        finally:
            with contextlib.suppress(Exception):
                client.close()
        self._cache_page(value, now_ts, raw)
        return raw


    def add_subscription(
        self,
        input_value: str,
        name: str = "",
        auto_download: bool = True,
        download_existing: bool = False,
        target: str = "anime",
        subgroup_name: str = "",
    ) -> dict:
        target = str(target or "anime").strip().lower()
        if target not in ("movie", "tv", "anime"):
            raise ValueError("无效的下载目录")
        normalized = normalize_mikan_input(input_value)
        with self._lock:
            for sub in self._decode_subs():
                same_show = normalized["bangumi_id"] and str(sub.get("bangumi_id") or "") == normalized["bangumi_id"]
                if sub.get("rss_url") == normalized["rss_url"] or same_show:
                    raise ValueError("这部 Mikan 番剧已经在追番列表中")
        client = self._client_factory()
        try:
            channel_title, items = self._fetch_feed(client, normalized["rss_url"])
        finally:
            with contextlib.suppress(Exception):
                client.close()
        display_name = (name or "").strip()[:100] or clean_channel_title(channel_title)
        if not display_name:
            display_name = f"Mikan 番剧 {normalized['bangumi_id']}"
        now = self._now()
        sub = {
            "id": uuid.uuid4().hex,
            "name": display_name,
            "rss_url": normalized["rss_url"],
            "bangumi_id": normalized["bangumi_id"],
            "subgroup_id": normalized["subgroup_id"],
            "subgroup_name": (
                (str(subgroup_name or "").strip()[:100] if normalized["subgroup_id"] else "")
            ),
            "enabled": True,
            "auto_download": bool(auto_download),
            "target": target,
            "added_at": now,
            "last_checked": now,
            "last_error": "",
            "handled": [],
            "downloaded": [],
            "latest": [],
            "last_download": None,
        }
        handled: set[str] = set()
        downloaded: set[str] = set()
        if download_existing and auto_download:
            groups: dict[str, list[dict]] = {}
            for item in items:
                key = item["key"]
                if key.startswith("batch:"):
                    handled.add(key)
                else:
                    groups.setdefault(key, []).append(item)
            if self._has_downloader():
                quality_pref = self._quality_pref()
                errors = []
                for key, candidates in groups.items():
                    chosen = choose_release(candidates, quality_pref)
                    if chosen is None:
                        continue
                    title = self._task_title(sub, chosen)
                    try:
                        task = self._enqueue(title, chosen["magnet"], target)
                    except Exception as exc:
                        message = self._safe_error(exc)
                        if message not in errors:
                            errors.append(message)
                        continue
                    handled.add(key)
                    downloaded.add(key)
                    sub["last_download"] = {
                        "title": title,
                        "task_id": str((task or {}).get("id") or ""),
                        "at": now,
                    }
                if errors:
                    sub["last_error"] = "；".join(errors[:2])
        else:
            handled = {item["key"] for item in items}
        sub["handled"] = sorted(handled)
        sub["downloaded"] = sorted(downloaded)
        sub["latest"] = self._latest(items, handled, downloaded)
        with self._lock:
            subs = self._decode_subs()
            for existing in subs:
                same_show = str(existing.get("bangumi_id") or "") == str(sub.get("bangumi_id") or "")
                if existing.get("rss_url") == sub["rss_url"] or same_show:
                    raise ValueError("这部 Mikan 番剧已经在追番列表中")
            subs.append(sub)
            self._save_subs(subs)
        return self._public_sub(sub)

    def update_subscription(self, sid: str, **changes) -> dict:
        with self._lock:
            subs = self._decode_subs()
            for index, sub in enumerate(subs):
                if sub.get("id") != sid:
                    continue
                if changes.get("enabled") is not None:
                    sub["enabled"] = bool(changes["enabled"])
                if changes.get("auto_download") is not None:
                    sub["auto_download"] = bool(changes["auto_download"])
                if changes.get("name") is not None:
                    new_name = str(changes["name"]).strip()[:100]
                    if new_name:
                        sub["name"] = new_name
                subs[index] = sub
                self._save_subs(subs)
                return self._public_sub(sub)
        raise ValueError("追番不存在")

    def delete_subscription(self, sid: str) -> None:
        with self._lock:
            subs = self._decode_subs()
            new_subs = [sub for sub in subs if sub.get("id") != sid]
            if len(new_subs) == len(subs):
                raise ValueError("追番不存在")
            self._save_subs(new_subs)

    def set_auto_download(self, enabled: bool) -> dict:
        with self._lock:
            self.store.set_setting(AUTO_KEY, "1" if enabled else "0")
        return self.public_state()

    def _fetch_feed(self, client, rss_url: str) -> tuple[str, list[dict]]:
        try:
            response = client.get(rss_url)
            response.raise_for_status()
            data = response.content
        except Exception as exc:
            raise ValueError("Mikan RSS 暂时无法读取，请检查链接或稍后再试") from exc
        if len(data) > 5 * 1024 * 1024:
            raise ValueError("Mikan RSS 内容过大")
        return parse_feed(data)

    def _latest(self, items: list[dict], handled: set[str], downloaded: set[str]) -> list[dict]:
        latest = []
        for item in items[:4]:
            key = item["key"]
            state = "downloaded" if key in downloaded else ("handled" if key in handled else "waiting")
            latest.append(
                {
                    "title": item["title"],
                    "link": item["link"],
                    "pub_ts": int(item.get("pub_ts") or 0),
                    "episode": item.get("episode"),
                    "state": state,
                }
            )
        return latest

    def _task_title(self, sub: dict, item: dict) -> str:
        name = str(sub.get("name") or "Mikan 番剧").strip()
        episode = item.get("episode")
        if episode is not None:
            return f"番剧 {name} 第{int(episode):02d}话"
        return f"番剧 {name} {str(item.get('title') or '')[:80]}".strip()

    @staticmethod
    def _safe_error(exc: Exception) -> str:
        message = str(exc).strip()
        return message if message and is_safe_user_error(exc) else "自动提交到下载器失败"

    def poll_if_due(self, force: bool = False) -> dict:
        now = self._now()
        if not force and now - self._last_poll < POLL_INTERVAL:
            return self.public_state()
        return self.poll(force=True)

    def poll(self, force: bool = False) -> dict:
        if not self._poll_guard.acquire(blocking=False):
            return self.public_state()
        try:
            now = self._now()
            with self._lock:
                subs = self._decode_subs()
            auto_download = self._global_auto()
            downloader_ready = self._has_downloader()
            client = None
            try:
                if any(sub.get("enabled") for sub in subs):
                    client = self._client_factory()
                for sub in subs:
                    if not sub.get("enabled"):
                        continue
                    updated = self._poll_subscription(
                        client,
                        sub,
                        auto_download=auto_download,
                        downloader_ready=downloader_ready,
                        now=now,
                    )
                    with self._lock:
                        current = self._decode_subs()
                        for index, existing in enumerate(current):
                            if existing.get("id") == updated.get("id"):
                                current[index] = updated
                                self._save_subs(current)
                                break
            finally:
                if client is not None:
                    with contextlib.suppress(Exception):
                        client.close()
                with self._lock:
                    self._last_poll = now
                    self.store.set_setting(LAST_POLL_KEY, str(now))
            return self.public_state()
        finally:
            self._poll_guard.release()

    def _poll_subscription(
        self,
        client,
        sub: dict,
        *,
        auto_download: bool,
        downloader_ready: bool,
        now: float,
    ) -> dict:
        sub = dict(sub)
        handled = set(sub.get("handled") or [])
        downloaded = set(sub.get("downloaded") or [])
        try:
            _channel_title, items = self._fetch_feed(client, sub["rss_url"])
        except Exception:
            sub["last_checked"] = now
            sub["last_error"] = "Mikan RSS 暂时无法读取"
            return sub
        new_groups: dict[str, list[dict]] = {}
        for item in items:
            key = item["key"]
            if key.startswith("batch:"):
                handled.add(key)
                continue
            if key in handled:
                continue
            new_groups.setdefault(key, []).append(item)
        effective_auto = bool(auto_download and sub.get("auto_download", True))
        if not effective_auto:
            handled.update(new_groups.keys())
            sub["last_error"] = ""
        elif not downloader_ready:
            sub["last_error"] = "未连接迅雷或 CD2，无法自动下载新条目"
        else:
            errors = []
            quality_pref = self._quality_pref()
            for key, candidates in new_groups.items():
                chosen = choose_release(candidates, quality_pref)
                if chosen is None:
                    # 1080P-only mode waits for a 1080P release instead of
                    # silently downloading a lower resolution.
                    continue
                title = self._task_title(sub, chosen)
                try:
                    task = self._enqueue(title, chosen["magnet"], str(sub.get("target") or "anime"))
                except Exception as exc:
                    message = self._safe_error(exc)
                    if message not in errors:
                        errors.append(message)
                    continue
                handled.add(key)
                downloaded.add(key)
                sub["last_download"] = {
                    "title": title,
                    "task_id": str((task or {}).get("id") or ""),
                    "at": now,
                }
                with contextlib.suppress(Exception):
                    self.store.event(f"Mikan 追番已提交：{title}")
            sub["last_error"] = "；".join(errors[:2])
        sub["last_checked"] = now
        sub["handled"] = sorted(handled)
        sub["downloaded"] = sorted(downloaded)
        sub["latest"] = self._latest(items, handled, downloaded)
        return sub

def render_mikan_embed(raw_html: str, bangumi_id: str) -> str:
    """Render a self-contained X_Cue-styled bangumi page without Mikan CSS or JS.

    The upstream page is parsed into a small, read-only model (title, poster,
    metadata, synopsis, subgroups and episode rows). No upstream style or
    script is copied into the iframe, so its white theme and missing icon font
    can never leak into the X_Cue dialog again.
    """
    soup = BeautifulSoup(raw_html or "", "html.parser")
    root = soup.find(id="sk-container") or soup.find(id="sk-mobile-container")
    if root is None:
        raise ValueError("Mikan 番剧页面结构无法识别")
    central = root.select_one(".central-container") or root

    def esc(value) -> str:
        return html.escape(str(value or ""), quote=True)

    def abs_url(value) -> str:
        raw = html.unescape(str(value or "").strip())
        if not raw:
            return ""
        if raw.startswith("//"):
            return "https:" + raw
        if raw.startswith(("http://", "https://")):
            return raw
        return MIKAN_BASE + (raw if raw.startswith("/") else "/" + raw)

    title = str((root.select_one(".bangumi-title") or root.find(["h1", "h2"])).get_text(" ", strip=True) if (root.select_one(".bangumi-title") or root.find(["h1", "h2"])) else "Mikan 番剧")

    poster_url = ""
    poster_box = root.select_one(".bangumi-poster")
    if poster_box:
        style = str(poster_box.get("style") or "")
        match = re.search(r"url\((['\"]?)(.*?)\1\)", style, re.I | re.S)
        if match:
            poster_url = abs_url(match.group(2))
        if not poster_url:
            poster_img = poster_box.find("img", src=True)
            if poster_img:
                poster_url = abs_url(poster_img.get("src"))
    if not poster_url:
        poster_img = root.select_one(".bangumi-poster img[src]")
        if poster_img:
            poster_url = abs_url(poster_img.get("src"))
    if poster_url:
        parsed_poster = urlsplit(poster_url)
        if parsed_poster.netloc.endswith("mikanime.tv") and parsed_poster.path.startswith("/images/"):
            # Use the same-origin image cache instead of re-downloading from Mikan on every open.
            poster_url = "/api/mikan/image" + parsed_poster.path

    info_rows: list[tuple[str, str, str]] = []
    for info in root.select(".bangumi-info"):
        anchor = info.find("a", href=True)
        link_text = anchor.get_text(" ", strip=True) if anchor else ""
        text = info.get_text(" ", strip=True)
        if link_text:
            label_part = text.replace(link_text, "").strip()
            value = link_text
        else:
            label_part = text
            value = ""
        parts = re.split(r"[:：]", label_part, maxsplit=1)
        label = parts[0].strip()
        if not value:
            value = parts[1].strip() if len(parts) > 1 else text
        if label and value:
            info_rows.append((label, value, abs_url(anchor.get("href")) if anchor else ""))

    desc_el = central.select_one(".header2-desc")
    synopsis = desc_el.get_text("\n", strip=True) if desc_el else ""

    groups: list[dict] = []
    current_group: dict | None = None
    for child in central.find_all(recursive=False):
        classes = set(child.get("class") or [])
        if "subgroup-text" in classes:
            name_link = None
            rss_link = ""
            for link in child.find_all("a", href=True):
                link_classes = set(link.get("class") or [])
                if "mikan-rss" in link_classes:
                    rss_link = rss_link or abs_url(link.get("href"))
                elif name_link is None:
                    name_link = link
            name = name_link.get_text(" ", strip=True) if name_link else child.get_text(" ", strip=True)
            current_group = {
                "name": name or "字幕组",
                "page": abs_url(name_link.get("href")) if name_link else "",
                "rss": rss_link,
                "rows": [],
            }
            groups.append(current_group)
        elif "episode-table" in classes and current_group is not None:
            for tr in child.select("tbody tr"):
                cells = tr.find_all("td", recursive=False)
                if len(cells) < 4:
                    continue
                title_link = cells[1].find("a", href=True)
                episode_title = title_link.get_text(" ", strip=True) if title_link else cells[1].get_text(" ", strip=True)
                if not episode_title:
                    continue
                magnet_link = cells[1].select_one("a[data-clipboard-text]") or cells[1].select_one("a[href^='magnet:']")
                magnet = ""
                if magnet_link:
                    magnet = str(
                        magnet_link.get("data-clipboard-text")
                        or magnet_link.get("data-clipboard")
                        or magnet_link.get("href")
                        or ""
                    ).strip()
                    if not magnet.lower().startswith("magnet:?"):
                        magnet = ""
                torrent_href = ""
                if len(cells) > 4:
                    torrent_link = cells[4].find("a", href=True)
                    if torrent_link:
                        torrent_href = abs_url(torrent_link.get("href"))
                play_href = ""
                if len(cells) > 5:
                    play_link = cells[5].find("a", href=True)
                    if play_link:
                        play_href = abs_url(play_link.get("href"))
                current_group["rows"].append(
                    {
                        "title": episode_title,
                        "page": abs_url(title_link.get("href")) if title_link else "",
                        "magnet": magnet,
                        "size": cells[2].get_text(" ", strip=True),
                        "updated": cells[3].get_text(" ", strip=True),
                        "torrent": torrent_href,
                        "play": play_href,
                    }
                )

    meta_chips = []
    hero_links = []
    for label, value, href in info_rows:
        if href:
            display_label = "Bangumi 番组" if "Bangumi" in label else label
            hero_links.append(
                f'<a class="mk-link" href="{esc(href)}" target="_blank" rel="noopener noreferrer">'
                f'{esc(display_label)}<span aria-hidden="true">↗</span></a>'
            )
        else:
            meta_chips.append(
                f'<div class="mk-chip"><span>{esc(label)}</span><b>{esc(value)}</b></div>'
            )
    chips_html = f'<div class="mk-chips">{"".join(meta_chips)}</div>' if meta_chips else ""
    links_html = f'<div class="mk-links">{"".join(hero_links)}</div>' if hero_links else ""

    group_cards = []
    for index, group in enumerate(groups):
        rows = group["rows"]
        episode_rows = []
        for row in rows:
            actions = []
            if row["magnet"]:
                actions.append(
                    f'<button type="button" class="mk-action mk-copy" data-magnet="{esc(row["magnet"])}">复制磁链</button>'
                )
            if row["page"]:
                title_html = (
                    f'<a class="mk-episode-title" href="{esc(row["page"])}" target="_blank" '
                    f'rel="noopener noreferrer">{esc(row["title"])}</a>'
                )
            else:
                title_html = f'<span class="mk-episode-title">{esc(row["title"])}</span>'
            meta_bits = []
            if row["size"]:
                meta_bits.append(f'<span class="mk-size">{esc(row["size"])}</span>')
            if row["updated"]:
                meta_bits.append(f'<span>{esc(row["updated"])}</span>')
            checkbox_html = (
                f'<input type="checkbox" class="mk-check" data-episode-magnet="{esc(row["magnet"])}" '
                f'aria-label="选择 {esc(row["title"])}" />'
                if row["magnet"]
                else ""
            )
            episode_rows.append(
                '<article class="mk-episode">'
                f'<div class="mk-episode-main"><div class="mk-episode-head">{checkbox_html}{title_html}</div>'
                f'<div class="mk-episode-meta">{"".join(meta_bits)}</div></div>'
                f'<div class="mk-episode-actions">{"".join(actions)}</div>'
                "</article>"
            )
        latest = max((row["updated"] for row in rows if row["updated"]), default="")
        group_meta = f'{len(rows)} 条' + (f' · 最新 {latest}' if latest else '')
        group_cards.append(
            '<details class="mk-group" open>'
            f'<summary><span class="mk-group-name">{esc(group["name"])}</span>'
            '<button type="button" class="mk-copy-selected" data-group-copy="1">复制选中磁链</button>'
            f'<span class="mk-group-meta">{esc(group_meta)}</span>'
            f'<span class="mk-caret" aria-hidden="true">›</span></summary>'
            f'<div class="mk-group-body">'
            f'<div class="mk-episodes">{"".join(episode_rows) if episode_rows else "<div class=mk-empty>暂无剧集条目</div>"}</div>'
            "</div></details>"
        )

    if poster_url:
        poster_html = (
            f'<div class="mk-poster"><img src="{esc(poster_url)}" alt="{esc(title)} 海报" loading="lazy" '
            'referrerpolicy="no-referrer"></div>'
        )
    else:
        poster_html = '<div class="mk-poster mk-poster-placeholder">Mikan</div>'

    groups_html = (
        '<div class="mk-groups">' + "".join(group_cards) + "</div>"
        if group_cards
        else '<div class="mk-empty">暂无字幕组条目</div>'
    )
    body_html = (
        '<main class="mk-shell">'
        '<section class="mk-hero">'
        f'{poster_html}'
        '<div class="mk-hero-copy">'
        '<div class="mk-kicker"><span class="mk-kicker-dot"></span>MIKAN BANGUMI</div>'
        f'<h1>{esc(title)}</h1>'
        f'{chips_html}{links_html}'
        '</div></section>'
        '<section class="mk-panel mk-synopsis">'
        '<div class="mk-section-head"><h2>作品简介</h2></div>'
        f'<p>{esc(synopsis) if synopsis else "暂无简介"}</p>'
        '</section>'
        '<section class="mk-panel mk-groups-panel">'
        f'<div class="mk-section-head"><h2>字幕组与剧集</h2><span>{len(groups)} 个字幕组</span></div>'
        f'{groups_html}'
        '</section>'
        '<div class="mk-foot">内容来自 Mikan Project · 右上角“新标签页打开”可查看原网页</div>'
        '</main>'
    )

    style = """
:root{color-scheme:dark;--bg:#0c0f15;--panel:rgba(255,255,255,.045);--line:rgba(255,255,255,.085);--text:#f3f0ea;--muted:#98a1b0;--gold:#ffd48a;--mint:#7dd3c7}
*{box-sizing:border-box}
html{min-height:100%;background:var(--bg)}
body{margin:0;min-height:100%;color:var(--text);font-family:"Noto Sans SC","Microsoft YaHei","PingFang SC",system-ui,-apple-system,"Segoe UI",sans-serif;font-size:14px;line-height:1.6;-webkit-font-smoothing:antialiased;background:radial-gradient(1100px 520px at 8% -8%,rgba(126,64,73,.32),transparent 60%),radial-gradient(900px 500px at 100% 10%,rgba(45,92,110,.18),transparent 55%),var(--bg)}
a{color:inherit;text-decoration:none}
button{font:inherit}
.mk-shell{width:min(1120px,100%);margin:0 auto;padding:24px 26px 34px}
.mk-hero{display:grid;grid-template-columns:158px minmax(0,1fr);gap:26px;align-items:start;padding:22px;border:1px solid var(--line);border-radius:24px;background:linear-gradient(145deg,rgba(255,255,255,.075),rgba(255,255,255,.025));box-shadow:0 24px 70px rgba(0,0,0,.28)}
.mk-poster{aspect-ratio:5/7;border-radius:16px;overflow:hidden;background:#1a1f28;box-shadow:0 12px 30px rgba(0,0,0,.45)}
.mk-poster img{width:100%;height:100%;object-fit:cover;display:block}
.mk-poster-placeholder{display:flex;align-items:center;justify-content:center;color:var(--muted);font-size:12px;letter-spacing:.08em}
.mk-kicker{display:flex;align-items:center;gap:8px;font-size:10.5px;font-weight:600;letter-spacing:.18em;color:rgba(255,255,255,.42)}
.mk-kicker-dot{width:6px;height:6px;border-radius:50%;background:var(--gold);box-shadow:0 0 12px rgba(255,212,138,.65)}
.mk-hero h1{margin:10px 0 16px;font-size:clamp(24px,3.2vw,36px);line-height:1.25;font-weight:650;letter-spacing:-.01em;color:#fffaf3;text-wrap:balance}
.mk-chips{display:flex;flex-wrap:wrap;gap:8px}
.mk-chip{display:inline-flex;align-items:center;gap:8px;padding:6px 12px;border:1px solid rgba(255,255,255,.07);border-radius:999px;background:rgba(255,255,255,.045);font-size:12px}
.mk-chip span{color:rgba(255,255,255,.38)}
.mk-chip b{font-weight:500;color:rgba(255,255,255,.84)}
.mk-links{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.mk-link{display:inline-flex;align-items:center;gap:6px;padding:7px 13px;border:1px solid rgba(255,212,138,.22);border-radius:999px;color:var(--gold);font-size:12px;background:rgba(255,212,138,.055);transition:background .16s ease,border-color .16s ease}
.mk-link:hover{background:rgba(255,212,138,.12);border-color:rgba(255,212,138,.4)}
.mk-link span{font-size:11px;opacity:.75}
.mk-panel{margin-top:16px;padding:20px 22px;border:1px solid var(--line);border-radius:22px;background:var(--panel)}
.mk-section-head{display:flex;align-items:baseline;justify-content:space-between;gap:12px;margin-bottom:10px}
.mk-section-head h2{margin:0;font-size:14px;font-weight:600;letter-spacing:.01em;color:#fffaf3}
.mk-section-head>span{font-size:11px;color:var(--muted)}
.mk-synopsis p{margin:0;color:rgba(255,255,255,.7);font-size:13.5px;line-height:1.85;white-space:pre-line;overflow-wrap:anywhere}
.mk-groups{display:grid;gap:10px}
.mk-group{border:1px solid rgba(255,255,255,.075);border-radius:16px;background:rgba(0,0,0,.14);overflow:hidden}
.mk-group summary{display:flex;align-items:center;gap:12px;padding:13px 16px;cursor:pointer;list-style:none;user-select:none;background:rgba(125,211,199,.045);transition:background .16s ease}
.mk-group summary::-webkit-details-marker{display:none}
.mk-group summary:hover{background:rgba(125,211,199,.08)}
.mk-group[open] summary{background:linear-gradient(90deg,rgba(125,211,199,.1),rgba(125,211,199,.03));border-bottom:1px solid rgba(125,211,199,.1)}
.mk-group-name{font-size:14px;font-weight:600;color:#fffaf3}
.mk-copy-selected{appearance:none;flex:none;margin-left:2px;padding:4px 9px;border:1px solid rgba(255,212,138,.18);border-radius:8px;background:rgba(255,212,138,.055);color:rgba(255,212,138,.86);font-size:10.5px;line-height:1.5;white-space:nowrap;cursor:pointer;transition:color .16s ease,background .16s ease,border-color .16s ease}
.mk-copy-selected:hover{color:#ffd48a;background:rgba(255,212,138,.12);border-color:rgba(255,212,138,.32)}
.mk-copy-selected.is-done{color:var(--mint);border-color:rgba(125,211,199,.3);background:rgba(125,211,199,.08)}
.mk-group-meta{margin-left:auto;font-size:11.5px;color:var(--muted)}
.mk-caret{font-size:18px;line-height:1;color:rgba(255,255,255,.35);transition:transform .18s ease,color .18s ease}
.mk-group[open] .mk-caret{transform:rotate(90deg);color:var(--gold)}
.mk-group-body{padding:2px 10px 10px;background:rgba(255,255,255,.015)}
.mk-group-tools{display:flex;flex-wrap:wrap;gap:8px;padding:0 6px 9px}
.mk-tool{font-size:11px;color:var(--muted);padding:4px 8px;border-radius:8px;border:1px solid rgba(255,255,255,.07);transition:color .16s ease,border-color .16s ease}
.mk-tool:hover{color:var(--gold);border-color:rgba(255,212,138,.25)}
.mk-episodes{display:grid;gap:2px}
.mk-episode{display:grid;grid-template-columns:minmax(0,1fr) minmax(76px,auto);align-items:center;gap:16px;padding:12px 10px;border-top:1px solid rgba(255,255,255,.055)}
.mk-episode:first-child{border-top:0}
.mk-episode-main{min-width:0;flex:1 1 auto}
.mk-episode-head{display:flex;align-items:flex-start;gap:9px}
.mk-check{flex:none;width:14px;height:14px;margin:3px 0 0;accent-color:var(--gold);cursor:pointer}
.mk-episode-title{display:block;color:rgba(255,255,255,.86);font-size:12.5px;line-height:1.55;overflow-wrap:anywhere;transition:color .16s ease}
a.mk-episode-title:hover{color:var(--gold)}
.mk-episode-meta{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin-top:6px;font-size:10.5px;color:rgba(255,255,255,.36)}
.mk-size{display:inline-flex;padding:2px 7px;border-radius:6px;background:rgba(125,211,199,.08);color:rgba(125,211,199,.85);font-variant-numeric:tabular-nums}
.mk-episode-actions{display:flex;flex-wrap:wrap;gap:6px;align-items:center;justify-content:flex-end;flex:none}
.mk-action{appearance:none;padding:5px 9px;border:1px solid rgba(255,255,255,.075);border-radius:8px;background:rgba(255,255,255,.035);color:rgba(255,255,255,.55);font-size:10.5px;line-height:1.5;cursor:pointer;transition:color .16s ease,background .16s ease,border-color .16s ease}
.mk-action:hover{color:#fff;background:rgba(255,255,255,.085);border-color:rgba(255,255,255,.15)}
.mk-copy{color:rgba(255,212,138,.85);border-color:rgba(255,212,138,.16);background:rgba(255,212,138,.045)}
.mk-copy:hover{color:#ffd48a;background:rgba(255,212,138,.1);border-color:rgba(255,212,138,.3)}
.mk-copy.is-done{color:var(--mint);border-color:rgba(125,211,199,.3);background:rgba(125,211,199,.08)}
.mk-empty{padding:20px;text-align:center;color:var(--muted);font-size:12px}
.mk-foot{margin-top:14px;text-align:center;color:rgba(255,255,255,.25);font-size:10.5px}
@media (max-width:760px){.mk-shell{padding:14px 12px 24px}.mk-hero{grid-template-columns:96px minmax(0,1fr);gap:14px;padding:14px;border-radius:18px}.mk-hero h1{font-size:20px;margin:8px 0 12px}.mk-chip{padding:5px 9px;font-size:11px;gap:5px}.mk-panel{padding:16px;border-radius:18px}.mk-episode{grid-template-columns:minmax(0,1fr);align-items:stretch;gap:10px}.mk-episode-actions{justify-content:flex-start}.mk-group summary{padding:11px 12px;gap:8px}.mk-group-name{font-size:13px}.mk-group-meta{font-size:10.5px}}
@media (max-width:440px){.mk-hero{grid-template-columns:76px minmax(0,1fr)}.mk-kicker{font-size:9px;letter-spacing:.12em}.mk-links{gap:6px}.mk-section-head{flex-wrap:wrap}}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
"""
    script = """
(() => {
  async function copyText(text) {
    if (!text) return false;
    // Run the synchronous fallback inside the click gesture: the HTTP NAS
    // iframe is not a secure context, so navigator.clipboard is unavailable.
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    let copied = false;
    try { copied = document.execCommand("copy"); } catch (error) {}
    area.remove();
    if (copied) return true;
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (error) {
      return false;
    }
  }
  function flash(button, label, ok) {
    if (!button || button.dataset.busy === "1") return;
    button.dataset.busy = "1";
    const original = button.textContent;
    button.textContent = label;
    button.classList.toggle("is-done", ok);
    setTimeout(() => {
      button.textContent = original;
      button.classList.remove("is-done");
      delete button.dataset.busy;
    }, 1400);
  }
  document.addEventListener("click", async (event) => {
    const groupButton = event.target.closest("[data-group-copy]");
    if (groupButton) {
      event.preventDefault();
      event.stopPropagation();
      const group = groupButton.closest(".mk-group");
      const magnets = [...(group?.querySelectorAll(".mk-check:checked") || [])]
        .map((input) => input.getAttribute("data-episode-magnet") || "")
        .filter(Boolean);
      if (!magnets.length) {
        flash(groupButton, "未选择资源", false);
        return;
      }
      const copied = await copyText(magnets.join("\\n"));
      flash(groupButton, copied ? `已复制 ${magnets.length} 条` : "复制失败", copied);
      return;
    }
    const button = event.target.closest("button[data-magnet]");
    if (!button) return;
    const magnet = button.getAttribute("data-magnet") || "";
    if (!magnet) return;
    const copied = await copyText(magnet);
    flash(button, copied ? "已复制" : "复制失败", copied);
  });
})();
"""
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{esc(title)} · Mikan</title><style>{style}</style></head><body>"
        f"{body_html}<script>{script}</script></body></html>"
    )
