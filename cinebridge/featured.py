"""Public metadata for the redesigned featured page.

The NAS network can reach AniList and Simkl, but not TMDB/Bangumi/Jikan API.
Everything here is public, read-only metadata and is cached for one day.
"""

from __future__ import annotations

import contextlib
import html
import json
import re
import threading
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx

from . import __version__


SHANGHAI = ZoneInfo("Asia/Shanghai")
ANILIST_URL = "https://graphql.anilist.co"
USER_AGENT = f"X_Cue/{__version__} (self-hosted media dashboard; https://github.com/zhangjunmiao123/X_Cue)"
_CJK_RE = re.compile(r"[\u3400-\u9fff]")
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_HTML_TAG_RE = re.compile(r"<[^>]+>")

ANILIST_IMAGE_PATH_RE = re.compile(
    r"^(?:cover/(?:large|medium|small)/[A-Za-z0-9_-]+\.(?:jpg|jpeg|png|webp)|"
    r"banner/[A-Za-z0-9_-]+\.(?:jpg|jpeg|png|webp))$"
)
SIMKL_IMAGE_TOKEN_RE = re.compile(r"^\d{1,8}/[A-Za-z0-9_-]{1,80}$")

FEATURED_CATEGORY_ORDER = (
    "anime_season",
    "anime_trending",
    "movie_trending",
    "tv_trending",
    "anime_airing",
    "anime_top",
    "movie_rated",
    "tv_rated",
    "anime_movies",
    "anime_action",
    "anime_romance",
)


class FeaturedError(Exception):
    pass


def _now_shanghai() -> datetime:
    return datetime.now(SHANGHAI)


def _clean_text(text, limit: int = 240) -> str:
    if not text:
        return ""
    value = html.unescape(str(text))
    value = re.sub(r"<br\s*/?>", " ", value, flags=re.I)
    value = _HTML_TAG_RE.sub(" ", value)
    value = re.sub(r"\s+", " ", value).strip()
    if limit and len(value) > limit:
        value = value[: max(1, limit - 1)].rstrip() + "…"
    return value


def _current_season(now: datetime) -> tuple[str, int]:
    month = now.month
    if month in (1, 2, 3):
        return "WINTER", now.year
    if month in (4, 5, 6):
        return "SPRING", now.year
    if month in (7, 8, 9):
        return "SUMMER", now.year
    return "FALL", now.year


def _season_label(season: str) -> str:
    return {
        "WINTER": "冬季",
        "SPRING": "春季",
        "SUMMER": "夏季",
        "FALL": "秋季",
    }.get(season, season)


def _choose_anilist_title(media: dict) -> tuple[str, str]:
    title = media.get("title") or {}
    synonyms = [str(value).strip() for value in (media.get("synonyms") or []) if isinstance(value, str)]
    chinese = [value for value in synonyms if _CJK_RE.search(value) and not _KANA_RE.search(value)]
    original = (
        title.get("romaji")
        or title.get("english")
        or title.get("native")
        or str(media.get("id") or "AniList")
    )
    if chinese:
        # Prefer the first Chinese synonym, but ignore obvious bracket annotations.
        chinese.sort(key=lambda value: (value.startswith("["), len(value)))
        return chinese[0], str(original)
    display = title.get("english") or title.get("romaji") or title.get("native") or str(media.get("id") or "AniList")
    return str(display), str(original)


def _year_from_value(value) -> int | None:
    match = re.search(r"(19|20)\d{2}", str(value or ""))
    return int(match.group(0)) if match else None


def _rm_text(value) -> str:
    return _clean_text(value, limit=0)


def _media_item(media: dict, rank: int, airing: dict | None = None) -> dict:
    display, original = _choose_anilist_title(media)
    cover = (media.get("coverImage") or {}).get("extraLarge") or (media.get("coverImage") or {}).get("large") or ""
    cover_rel = anilist_image_rel(cover)
    banner_rel = anilist_image_rel(media.get("bannerImage") or "")
    rating = media.get("averageScore")
    rating = round(float(rating) / 10.0, 1) if isinstance(rating, (int, float)) and rating > 0 else None
    year = (media.get("startDate") or {}).get("year") or media.get("seasonYear")
    fmt = str(media.get("format") or "")
    if airing:
        episode = int(airing.get("episode") or 0)
        airing_at = int(airing.get("airingAt") or 0)
    else:
        nxt = media.get("nextAiringEpisode") or {}
        episode = int(nxt.get("episode") or 0)
        airing_at = int(nxt.get("airingAt") or 0)
    return {
        "id": media.get("id"),
        "title": display,
        "original_title": original,
        "year": int(year) if isinstance(year, (int, float)) else None,
        "format": fmt,
        "format_label": _format_label(fmt),
        "rating": rating,
        "genres": [str(value) for value in (media.get("genres") or [])[:4]],
        "overview": _clean_text(media.get("description") or "", limit=240),
        "poster": f"/api/featured/image/anilist/{cover_rel}" if cover_rel else "",
        "banner": f"/api/featured/image/anilist/{banner_rel}" if banner_rel else "",
        "rank": rank,
        "episode": episode,
        "airing_at": airing_at,
        "source": "anilist",
    }


def _format_label(fmt: str) -> str:
    return {
        "TV": "TV",
        "TV_SHORT": "短片",
        "MOVIE": "电影",
        "OVA": "OVA",
        "ONA": "网络动画",
        "SPECIAL": "特别篇",
        "MUSIC": "音乐",
    }.get(fmt, fmt or "动画")


def anilist_image_rel(url) -> str:
    if not url:
        return ""
    parsed = urlsplit(str(url))
    if parsed.scheme != "https" or (parsed.hostname or "").lower() != "s4.anilist.co":
        return ""
    prefix = "/file/anilistcdn/media/anime/"
    if not parsed.path.startswith(prefix):
        return ""
    rel = parsed.path[len(prefix) :]
    return rel if ANILIST_IMAGE_PATH_RE.fullmatch(rel) else ""


def valid_anilist_image_rel(rel: str) -> bool:
    return bool(ANILIST_IMAGE_PATH_RE.fullmatch(str(rel or "")))


def valid_simkl_image_token(token: str) -> bool:
    return bool(SIMKL_IMAGE_TOKEN_RE.fullmatch(str(token or "")))


def _simkl_image_url(kind: str, token: str) -> str:
    if kind not in ("poster", "fanart") or not valid_simkl_image_token(token):
        raise ValueError("Simkl 图片地址不受信任")
    path = "posters" if kind == "poster" else "fanart"
    return f"https://simkl.in/{path}/{token}_m.jpg"


def fetch_anilist_image(rel: str, limit: int = 8 * 1024 * 1024) -> bytes:
    if not valid_anilist_image_rel(rel):
        raise ValueError("AniList 图片地址不受信任")
    return _fetch_fixed_image(f"https://s4.anilist.co/file/anilistcdn/media/anime/{rel}", limit)


def fetch_simkl_image(kind: str, token: str, limit: int = 8 * 1024 * 1024) -> bytes:
    return _fetch_fixed_image(_simkl_image_url(kind, token), limit)


def _fetch_fixed_image(url: str, limit: int) -> bytes:
    with httpx.Client(
        timeout=httpx.Timeout(15.0, connect=8.0),
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"},
    ) as client:
        response = client.get(url)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if not content_type.startswith("image/"):
            raise FeaturedError("精选图片类型不正确")
        data = bytearray()
        for chunk in response.iter_bytes():
            data.extend(chunk)
            if len(data) > limit:
                raise FeaturedError("精选图片超过大小限制")
        if not data:
            raise FeaturedError("精选图片为空")
        return bytes(data)


class DailyFeaturedSource:
    source_id = ""
    display_name = ""
    cache_key = ""
    CACHE_VERSION = 1
    RETRY_DELAY = 15 * 60

    def __init__(self, store, client_factory=None, clock=None):
        self.store = store
        self._client_factory = client_factory or self._new_client
        self._clock = clock or _now_shanghai
        self._lock = threading.RLock()
        self._last_error = ""
        self._retry_after = 0.0

    def _new_client(self):
        return httpx.Client(
            timeout=httpx.Timeout(14.0, connect=8.0),
            follow_redirects=False,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )

    def _read_cache(self):
        try:
            raw = self.store.get_setting(self.cache_key, "")
            if not raw:
                return None
            value = json.loads(raw)
            if not isinstance(value, dict) or value.get("version") != self.CACHE_VERSION:
                return None
            if not isinstance(value.get("categories"), list):
                return None
            return value
        except (TypeError, ValueError):
            return None

    def _save_cache(self, value):
        with contextlib.suppress(Exception):
            self.store.set_setting(self.cache_key, json.dumps(value, ensure_ascii=False))

    def _payload(self, cache, stale: bool):
        today = self._clock().date().isoformat()
        if not cache:
            return {
                "source": self.source_id,
                "display_name": self.display_name,
                "categories": [],
                "date": "",
                "today": today,
                "updated_at": 0,
                "stale": True,
                "error": self._last_error or f"{self.display_name} 暂时没有可用的榜单",
            }
        return {
            "source": self.source_id,
            "display_name": self.display_name,
            "categories": cache.get("categories") or [],
            "date": str(cache.get("date") or ""),
            "today": today,
            "updated_at": int(cache.get("fetched_at") or 0),
            "stale": bool(stale or cache.get("date") != today),
            "error": self._last_error if stale or cache.get("date") != today else "",
        }

    def get_payload(self, force: bool = False):
        with self._lock:
            now = self._clock()
            now_ts = now.timestamp()
            today = now.date().isoformat()
            cache = self._read_cache()
            if cache and cache.get("date") == today and not force:
                return self._payload(cache, False)
            if not force and now_ts < self._retry_after:
                return self._payload(cache, True)
            client = None
            try:
                client = self._client_factory()
                categories = self._fetch_categories(client, now)
                if not categories:
                    raise FeaturedError("没有获取到榜单")
            except Exception:
                self._retry_after = now_ts + self.RETRY_DELAY
                self._last_error = f"{self.display_name} 榜单暂时无法更新，继续使用上次缓存"
                return self._payload(cache, True)
            finally:
                if client is not None:
                    with contextlib.suppress(Exception):
                        client.close()
            new_cache = {
                "version": self.CACHE_VERSION,
                "date": today,
                "fetched_at": int(now_ts),
                "categories": categories,
            }
            self._save_cache(new_cache)
            self._last_error = ""
            self._retry_after = 0.0
            return self._payload(new_cache, False)

    def refresh_if_due(self):
        return self.get_payload()

    def _fetch_categories(self, client, now: datetime):
        raise NotImplementedError


class AniListFeatured(DailyFeaturedSource):
    source_id = "anilist"
    display_name = "AniList"
    cache_key = "featured_anilist_cache_v1"

    def _fetch_categories(self, client, now: datetime):
        season, year = _current_season(now)
        season_label = _season_label(season)
        specs = [
            {
                "id": "anime_season",
                "name": "当季新番",
                "group": "anime",
                "kind": "ranking",
                "subtitle": f"{year} {season_label}新番",
                "board_title": "当季新番 TOP 10",
                "eyebrow": "ANILIST DAILY",
                "query": f"season: {season}, seasonYear: {year}, sort: [POPULARITY_DESC]",
                "per_page": 24,
            },
            {
                "id": "anime_trending",
                "name": "动画趋势",
                "group": "anime",
                "kind": "ranking",
                "subtitle": "AniList 全站正在升温",
                "board_title": "动画趋势 TOP 10",
                "eyebrow": "ANILIST TRENDING",
                "query": "sort: [TRENDING_DESC]",
                "per_page": 24,
            },
            {
                "id": "anime_airing",
                "name": "新番日历",
                "group": "anime",
                "kind": "schedule",
                "subtitle": "接下来 7 天的更新",
                "board_title": "接下来播出",
                "eyebrow": "ANILIST AIRING",
                "schedule": True,
            },
            {
                "id": "anime_top",
                "name": "高分动画",
                "group": "anime",
                "kind": "ranking",
                "subtitle": "高人气口碑之作",
                "board_title": "高分动画 TOP 10",
                "eyebrow": "ANILIST TOP RATED",
                "query": "sort: [SCORE_DESC]",
                "per_page": 50,
                "popularity_min": 20000,
            },
            {
                "id": "anime_movies",
                "name": "动画电影",
                "group": "anime",
                "kind": "ranking",
                "subtitle": "人气动画电影",
                "board_title": "动画电影 TOP 10",
                "eyebrow": "ANILIST FILMS",
                "query": "format: MOVIE, sort: [POPULARITY_DESC]",
                "per_page": 24,
            },
            {
                "id": "anime_action",
                "name": "热血冒险",
                "group": "anime",
                "kind": "ranking",
                "subtitle": "动作与冒险题材",
                "board_title": "热血冒险 TOP 10",
                "eyebrow": "ANILIST GENRE",
                "query": 'genre_in: ["Action", "Adventure"], sort: [POPULARITY_DESC]',
                "per_page": 24,
            },
            {
                "id": "anime_romance",
                "name": "恋爱日常",
                "group": "anime",
                "kind": "ranking",
                "subtitle": "恋爱与治愈日常",
                "board_title": "恋爱日常 TOP 10",
                "eyebrow": "ANILIST GENRE",
                "query": 'genre_in: ["Romance", "Slice of Life"], sort: [POPULARITY_DESC]',
                "per_page": 24,
            },
        ]
        categories = []
        for spec in specs:
            items = self._fetch_category(client, spec, now)
            if not items:
                raise FeaturedError(f"AniList 榜单为空：{spec['id']}")
            categories.append(
                {
                    "id": spec["id"],
                    "name": spec["name"],
                    "group": spec["group"],
                    "kind": spec["kind"],
                    "subtitle": spec["subtitle"],
                    "board_title": spec["board_title"],
                    "eyebrow": spec["eyebrow"],
                    "source": self.source_id,
                    "items": items,
                }
            )
        return categories

    def _fetch_category(self, client, spec: dict, now: datetime) -> list[dict]:
        if spec.get("schedule"):
            page = self._post(
                client,
                f"query {{ Page(page: 1, perPage: 50) {{ airingSchedules("
                f"airingAt_greater: {int(now.timestamp())}, sort: TIME) {{ airingAt episode media {{ {ANILIST_MEDIA_FIELDS} }} }} }} }}",
            )
            rows = page.get("airingSchedules") or []
            now_ts = int(now.timestamp())
            cutoff = now_ts + 7 * 86400
            seen: set[int] = set()
            items = []
            for row in rows:
                media = row.get("media") or {}
                if media.get("isAdult"):
                    continue
                media_id = media.get("id")
                airing_at = int(row.get("airingAt") or 0)
                if not media_id or media_id in seen or airing_at <= now_ts or airing_at > cutoff:
                    continue
                seen.add(media_id)
                item = _media_item(media, len(items) + 1, airing=row)
                if not item.get("poster"):
                    continue
                items.append(item)
                if len(items) >= 20:
                    break
            return items

        query = (
            "query { Page(page: 1, perPage: %d) { media(type: ANIME, isAdult: false, %s) { %s } } }"
            % (int(spec.get("per_page", 24)), spec["query"], ANILIST_MEDIA_FIELDS)
        )
        page = self._post(client, query)
        rows = [row for row in (page.get("media") or []) if isinstance(row, dict)]
        popularity_min = int(spec.get("popularity_min") or 0)
        if popularity_min:
            rows = [
                row
                for row in rows
                if int(row.get("popularity") or 0) >= popularity_min and row.get("format") != "MUSIC"
            ]
        items = [_media_item(row, index + 1) for index, row in enumerate(rows[:20])]
        return [item for item in items if item.get("poster")]

    @staticmethod
    def _post(client, query: str) -> dict:
        response = client.post(ANILIST_URL, json={"query": query})
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise FeaturedError("AniList 返回格式异常")
        if payload.get("errors"):
            raise FeaturedError("AniList 返回错误")
        return (payload.get("data") or {}).get("Page") or {}


ANILIST_MEDIA_FIELDS = """
  id
  title { romaji english native }
  synonyms
  description(asHtml: false)
  startDate { year month day }
  season
  seasonYear
  format
  episodes
  status
  averageScore
  popularity
  genres
  isAdult
  coverImage { extraLarge large }
  bannerImage
  siteUrl
  nextAiringEpisode { episode airingAt }
"""


class SimklFeatured(DailyFeaturedSource):
    source_id = "simkl"
    display_name = "Simkl"
    cache_key = "featured_simkl_cache_v1"

    def _fetch_categories(self, client, now: datetime):
        movies = self._get_trending(client, "movies")
        series = self._get_trending(client, "tv")
        movie_items = [self._simkl_item(row, "movie", index + 1) for index, row in enumerate(movies[:20])]
        tv_items = [self._simkl_item(row, "tv", index + 1) for index, row in enumerate(series[:20])]
        movie_rated = self._rated_items(movies, "movie")
        tv_rated = self._rated_items(series, "tv")
        if not movie_items or not tv_items:
            raise FeaturedError("Simkl 榜单为空")
        return [
            {
                "id": "movie_trending",
                "name": "热门电影",
                "group": "movie",
                "kind": "ranking",
                "subtitle": "Simkl 本周电影趋势",
                "board_title": "热门电影 TOP 10",
                "eyebrow": "SIMKL TRENDING",
                "source": self.source_id,
                "items": movie_items,
            },
            {
                "id": "movie_rated",
                "name": "口碑电影",
                "group": "movie",
                "kind": "ranking",
                "subtitle": "本周热门中评分最高",
                "board_title": "口碑电影 TOP 10",
                "eyebrow": "SIMKL RATED",
                "source": self.source_id,
                "items": movie_rated,
            },
            {
                "id": "tv_trending",
                "name": "热门剧集",
                "group": "tv",
                "kind": "ranking",
                "subtitle": "Simkl 本周剧集趋势",
                "board_title": "热门剧集 TOP 10",
                "eyebrow": "SIMKL TRENDING",
                "source": self.source_id,
                "items": tv_items,
            },
            {
                "id": "tv_rated",
                "name": "口碑剧集",
                "group": "tv",
                "kind": "ranking",
                "subtitle": "本周热门中评分最高",
                "board_title": "口碑剧集 TOP 10",
                "eyebrow": "SIMKL RATED",
                "source": self.source_id,
                "items": tv_rated,
            },
        ]

    @staticmethod
    def _get_trending(client, kind: str) -> list[dict]:
        response = client.get(f"https://api.simkl.com/{kind}/trending?extended=full")
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            raise FeaturedError("Simkl 返回格式异常")
        return [row for row in rows if isinstance(row, dict) and row.get("title")]

    def _rated_items(self, rows: list[dict], kind: str) -> list[dict]:
        scored = []
        for row in rows:
            rating, votes = _simkl_rating(row)
            if not rating or votes < 500:
                continue
            scored.append((rating, votes, row))
        scored.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
        return [self._simkl_item(row, kind, index + 1) for index, (_, _, row) in enumerate(scored[:20])]

    def _simkl_item(self, row: dict, kind: str, rank: int) -> dict:
        rating, _votes = _simkl_rating(row)
        title = str(row.get("title") or "").strip()
        poster = str(row.get("poster") or "").strip()
        fanart = str(row.get("fanart") or "").strip()
        poster_url = f"/api/featured/image/simkl/poster/{poster}" if valid_simkl_image_token(poster) else ""
        banner_url = f"/api/featured/image/simkl/fanart/{fanart}" if valid_simkl_image_token(fanart) else ""
        runtime = _rm_text(row.get("runtime"))
        return {
            "id": (row.get("ids") or {}).get("simkl_id") or row.get("url") or title,
            "title": title,
            "original_title": "",
            "year": _year_from_value(row.get("release_date")),
            "format": kind,
            "format_label": "电影" if kind == "movie" else "剧集",
            "rating": rating,
            "genres": [],
            "overview": _clean_text(row.get("overview") or "", limit=240),
            "poster": poster_url,
            "banner": banner_url,
            "rank": rank,
            "episode": 0,
            "airing_at": 0,
            "runtime": runtime,
            "source": self.source_id,
            "site_url": ("https://simkl.com" + str(row.get("url") or "")) if row.get("url") else "",
        }


def _simkl_rating(row: dict) -> tuple[float | None, int]:
    ratings = row.get("ratings") or {}
    imdb = ratings.get("imdb") or {}
    simkl = ratings.get("simkl") or {}
    raw = imdb.get("rating") if imdb.get("rating") is not None else simkl.get("rating")
    votes = imdb.get("votes") if imdb.get("votes") is not None else simkl.get("votes")
    try:
        rating = round(float(raw), 1) if raw is not None else None
    except (TypeError, ValueError):
        rating = None
    try:
        vote_count = int(votes or 0)
    except (TypeError, ValueError):
        vote_count = 0
    return rating, vote_count


class FeaturedHub:
    """Merge the two reachable public sources into one daily category feed."""

    def __init__(self, store, clock=None, anilist=None, simkl=None):
        self._clock = clock or _now_shanghai
        self.anilist = anilist or AniListFeatured(store, clock=self._clock)
        self.simkl = simkl or SimklFeatured(store, clock=self._clock)

    def refresh_if_due(self):
        for source in (self.anilist, self.simkl):
            with contextlib.suppress(Exception):
                source.refresh_if_due()

    def get_payload(self, force: bool = False):
        anilist = self.anilist.get_payload(force=force)
        simkl = self.simkl.get_payload(force=force)
        categories = list(anilist.get("categories") or []) + list(simkl.get("categories") or [])
        order = {name: index for index, name in enumerate(FEATURED_CATEGORY_ORDER)}
        categories.sort(key=lambda category: order.get(category.get("id"), len(order)))
        errors = [value for value in (anilist.get("error"), simkl.get("error")) if value]
        dates = [value for value in (anilist.get("date"), simkl.get("date")) if value]
        return {
            "source": "anilist+simkl",
            "categories": categories,
            "date": max(dates) if dates else "",
            "today": self._clock().date().isoformat(),
            "updated_at": max(int(anilist.get("updated_at") or 0), int(simkl.get("updated_at") or 0)),
            "stale": bool(anilist.get("stale") or simkl.get("stale")),
            "error": "；".join(errors),
            "sources": {
                "anilist": {
                    "name": "AniList",
                    "date": anilist.get("date") or "",
                    "updated_at": anilist.get("updated_at") or 0,
                    "stale": bool(anilist.get("stale")),
                    "error": anilist.get("error") or "",
                },
                "simkl": {
                    "name": "Simkl",
                    "date": simkl.get("date") or "",
                    "updated_at": simkl.get("updated_at") or 0,
                    "stale": bool(simkl.get("stale")),
                    "error": simkl.get("error") or "",
                },
            },
        }
