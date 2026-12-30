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
            groups = parse_mikan_subgroups(response.text)
        except Exception:
            raise ValueError("Mikan 字幕组暂时无法读取，请稍后重试") from None
        finally:
            with contextlib.suppress(Exception):
                client.close()
        if not groups:
            raise ValueError("Mikan 未返回该番剧的字幕组")
        with self._browse_lock:
            self._subgroup_cache[value] = (now_ts, [dict(group) for group in groups])
        return groups

    def page_html(self, bangumi_id) -> str:
        value = str(bangumi_id or "").strip()
        if not value.isdigit() or not (1 <= len(value) <= 9):
            raise ValueError("Mikan 番剧 ID 格式不正确")
        value = str(int(value))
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
            return response.text
        except Exception:
            raise ValueError("Mikan 番剧页面暂时无法读取，请稍后重试") from None
        finally:
            with contextlib.suppress(Exception):
                client.close()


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
    """Render a safe, headerless Mikan bangumi page for an in-app dialog iframe."""
    soup = BeautifulSoup(raw_html or "", "html.parser")
    container = soup.find(id="sk-container") or soup.find(id="sk-mobile-container")
    if container is None:
        raise ValueError("Mikan 番剧页面结构无法识别")
    for tag in container.find_all(["script", "noscript", "iframe", "form", "button", "input", "select", "textarea"]):
        tag.decompose()
    for tag in list(container.find_all(True)):
        if tag.attrs is None:
            continue
        classes = " ".join(tag.get("class") or []).lower()
        if any(word in classes for word in ("modal", "popover", "dropdown-menu", "mk-switch")):
            tag.decompose()
            continue
        for attr in list(tag.attrs):
            if attr.lower().startswith("on") or attr.lower() in ("action", "formaction", "srcdoc"):
                del tag.attrs[attr]
        if tag.name == "a":
            href = str(tag.get("href") or "").strip()
            if href and not href.lower().startswith(("javascript:", "data:")):
                tag["href"] = href if href.startswith(("http://", "https://")) else MIKAN_BASE + (href if href.startswith("/") else "/" + href)
                tag["target"] = "_blank"
                tag["rel"] = "noopener noreferrer"
            else:
                tag.attrs.pop("href", None)
        if tag.name == "img":
            src = str(tag.get("src") or "") or str(tag.get("data-src") or "")
            if src.startswith("/"):
                src = MIKAN_BASE + src
            if src.startswith(("http://", "https://")):
                tag["src"] = src
            tag.attrs.pop("srcset", None)
    # Mikan serves sponsor slots from third-party marketplaces. Remove the whole
    # linked block instead of leaving empty white rectangles behind.
    for link in list(container.find_all("a", href=True)):
        href = str(link.get("href") or "")
        if re.search(r"(?:tmall|taobao|jd\.com|sswj|advert|union\.click)", href, re.I):
            wrapper = link
            if wrapper.parent and wrapper.parent.name == "div" and wrapper.parent.get_text(" ", strip=True) == "":
                wrapper = wrapper.parent
            wrapper.decompose()
    for img in list(container.find_all("img")):
        if re.search(r"/images/SSWJ/|sswj", str(img.get("src") or ""), re.I):
            wrapper = img
            if wrapper.parent and wrapper.parent.name == "div" and wrapper.parent.get_text(" ", strip=True) == "":
                wrapper = wrapper.parent
            wrapper.decompose()
    for cls in ("hidden-xs", "hidden-sm", "hidden-md", "hidden-lg"):
        container.attrs.pop(cls, None)
        classes = [value for value in container.get("class") or [] if value != cls]
        if classes:
            container["class"] = classes
        else:
            container.attrs.pop("class", None)
    body = str(container)
    return (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'/>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'/>"
        f"<base href='{MIKAN_BASE}/'/>"
        f"<link rel='stylesheet' href='{MIKAN_BASE}/lib/bootstrap/dist/css/bootstrap.min.css'/>"
        f"<link rel='stylesheet' href='{MIKAN_BASE}/lib/font-awesome/css/font-awesome.min.css'/>"
        f"<link rel='stylesheet' href='{MIKAN_BASE}/css/mikan.min.css'/>"
        "<style>html,body{margin:0;background:#17131f;color:#f5f5f7}body{padding:14px 16px 28px}"
        ".container{width:100%!important;max-width:none!important;padding:0!important}"
        ".bangumi-background{display:none!important}img{max-width:100%;height:auto}"
        "a{color:#ffd48a}.table{color:#eee}.table>tbody>tr>td,.table>tbody>tr>th{border-color:#34303c}"
        ".m-detail{padding:0!important}</style></head><body>" + body + "</body></html>"
    )
