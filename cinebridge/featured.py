"""Public metadata for the redesigned featured page.

AniList and Simkl provide the daily rankings. Mikan and Douban are consulted
for Chinese titles and synopses, with per-title caching so refresh cycles stay
light on those public pages.
"""

from __future__ import annotations

import contextlib
import html
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from . import __version__


SHANGHAI = ZoneInfo("Asia/Shanghai")
FEATURED_LIMIT = 50
FEATURED_TOP_LIMIT = 100
_BOARD_TOP_RE = re.compile(r"TOP \d+$")
ANILIST_URL = "https://graphql.anilist.co"
USER_AGENT = f"X_Cue/{__version__} (self-hosted media dashboard; https://github.com/zhangjunmiao123/X_Cue)"
DOUBAN_SUGGEST_URL = "https://movie.douban.com/j/subject_suggest"
DOUBAN_ABSTRACT_URL = "https://movie.douban.com/j/subject_abstract"
DOUBAN_MOBILE_URL = "https://m.douban.com/movie/subject/{subject_id}/"
DOUBAN_REXXAR_URL = "https://m.douban.com/rexxar/api/v2/movie/{subject_id}"
MIKAN_SEARCH_URL = "https://mikanime.tv/Home/Search"
TMDB_API_BASE = "https://api.tmdb.org"
TMDB_TOKEN_ENVS = ("X_CUE_TMDB_TOKEN", "TMDB_READ_ACCESS_TOKEN")
TMDB_TOKEN_SETTING = "tmdb_read_access_token_encrypted"
TMDB_LOCALE_VERSION = 6


def _board_title_with_count(title: str, count: int) -> str:
    return _BOARD_TOP_RE.sub(f"TOP {count}", str(title or ""))


DESKTOP_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
MOBILE_BROWSER_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1"
)
_CJK_RE = re.compile(r"[\u3400-\u9fff]")
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_HTML_TAG_RE = re.compile(r"<[^>]+>")

ANILIST_IMAGE_PATH_RE = re.compile(
    r"^(?:cover/(?:large|medium|small)/[A-Za-z0-9_-]+\.(?:jpg|jpeg|png|webp)|"
    r"banner/[A-Za-z0-9_-]+\.(?:jpg|jpeg|png|webp))$"
)
DOUBAN_IMAGE_PATH_RE = re.compile(
    r"^view/photo/[a-z0-9_]+/public/[A-Za-z0-9_-]+\.(?:jpg|jpeg|png|webp)$",
    re.I,
)
SIMKL_IMAGE_TOKEN_RE = re.compile(r"^\d{1,8}/[A-Za-z0-9_-]{1,80}$")

FEATURED_GROUP_ORDER = ("movie", "tv", "anime")
FEATURED_GROUPS = (
    {
        "id": "movie",
        "name": "电影推荐",
        "source": "simkl",
        "default_category": "movie_trending",
        "target": "movie",
        "theme": "movie",
    },
    {
        "id": "tv",
        "name": "剧集推荐",
        "source": "simkl",
        "default_category": "tv_trending",
        "target": "tv",
        "theme": "tv",
    },
    {
        "id": "anime",
        "name": "动画推荐",
        "source": "anilist",
        "default_category": "anime_trending",
        "target": "anime",
        "theme": "anime",
    },
    {
        "id": "douban",
        "name": "豆瓣推荐",
        "source": "douban",
        "default_category": "douban_nowplaying",
        "target": "",
        "theme": "douban",
        "fixed_count": 6,
    },
    {
        "id": "douban_annual",
        "name": "2026年度豆瓣电影榜单",
        "lines": ["2026年度", "豆瓣电影榜单"],
        "source": "douban",
        "default_category": "douban_annual_chinese",
        "target": "",
        "theme": "douban-annual",
        "fixed_count": 3,
    },
    {
        "id": "mikan",
        "name": "Mikan追番",
        "source": "mikan",
        "default_category": "",
        "target": "anime",
        "theme": "mikan",
        "kind": "mikan",
    },
)

# Simkl's genre pages. Animation is deliberately omitted from both movie and
# TV lists because it has its own top-level group on X_Cue.
SIMKL_MOVIE_GENRES = (
    ("action", "动作"),
    ("adventure", "冒险"),
    ("comedy", "喜剧"),
    ("crime", "犯罪"),
    ("documentary", "纪录"),
    ("drama", "剧情"),
    ("family", "家庭"),
    ("fantasy", "奇幻"),
    ("history", "历史"),
    ("horror", "恐怖"),
    ("music", "音乐"),
    ("mystery", "悬疑"),
    ("romance", "爱情"),
    ("science-fiction", "科幻"),
    ("thriller", "惊悚"),
    ("war", "战争"),
    ("western", "西部"),
)
SIMKL_TV_GENRES = (
    ("action", "动作"),
    ("adventure", "冒险"),
    ("comedy", "喜剧"),
    ("crime", "犯罪"),
    ("drama", "剧情"),
    ("family", "家庭"),
    ("fantasy", "奇幻"),
    ("history", "历史"),
    ("horror", "恐怖"),
    ("mystery", "悬疑"),
    ("romance", "爱情"),
    ("science-fiction", "科幻"),
    ("thriller", "惊悚"),
    ("war", "战争"),
    ("western", "西部"),
)

ANILIST_GENRES = (
    "Action",
    "Adventure",
    "Comedy",
    "Drama",
    "Fantasy",
    "Romance",
    "Sci-Fi",
    "Slice of Life",
    "Mystery",
    "Supernatural",
    "Sports",
    "Music",
    "Horror",
    "Psychological",
    "Mecha",
    "Mahou Shoujo",
    "Thriller",
    "Ecchi",
)

DOUBAN_GENRES = (
    ("剧情", "drama"),
    ("喜剧", "comedy"),
    ("动作", "action"),
    ("爱情", "romance"),
    ("科幻", "sci_fi"),
    ("动画", "animation"),
    ("悬疑", "mystery"),
    ("惊悚", "thriller"),
    ("恐怖", "horror"),
    ("纪录片", "documentary"),
    ("短片", "short"),
    ("情色", "erotic"),
    ("音乐", "music"),
    ("歌舞", "musical"),
    ("家庭", "family"),
    ("儿童", "children"),
    ("传记", "biography"),
    ("历史", "history"),
    ("战争", "war"),
    ("犯罪", "crime"),
    ("西部", "western"),
    ("奇幻", "fantasy"),
    ("冒险", "adventure"),
    ("灾难", "disaster"),
    ("武侠", "wuxia"),
    ("古装", "costume"),
    ("运动", "sports"),
    ("黑色电影", "film_noir"),
)

DOUBAN_TV_GENRES = (
    ("国产剧", "mainland_tv"),
    ("美剧", "us_tv"),
    ("英剧", "uk_tv"),
    ("韩剧", "korean_tv"),
    ("日剧", "japanese_tv"),
    ("港剧", "hongkong_tv"),
    ("纪录片", "documentary_tv"),
)

DOUBAN_FIXED_CATEGORIES = (
    ("douban_nowplaying", "正在热映", "nowplaying"),
    ("douban_movie_hot", "热门电影", "new_movie"),
    ("douban_movie_top", "豆瓣高分", "new_movie_top"),
    ("douban_movie_hidden", "冷门佳片", "new_movie_hidden"),
    ("douban_tv_hot", "热门剧集", "new_tv"),
    ("douban_variety_hot", "热门综艺", "search_tv_variety"),
)

DOUBAN_ANNUAL_COLLECTIONS = (
    ("19394", "评分最高华语电影", "douban_annual_chinese"),
    ("19395", "评分最高外语电影", "douban_annual_foreign"),
    ("19396", "冷门佳片", "douban_annual_hidden"),
    ("19398", "评分最高韩国电影", "douban_annual_korea"),
    ("19397", "评分最高日本电影", "douban_annual_japan"),
    ("19399", "评分最高喜剧片", "douban_annual_comedy"),
    ("19400", "评分最高爱情片", "douban_annual_romance"),
    ("19401", "评分最高恐怖片", "douban_annual_horror"),
    ("19402", "评分最高动画片", "douban_annual_animation"),
    ("19403", "评分最高纪录片", "douban_annual_documentary"),
    ("19404", "上映10周年电影", "douban_annual_10th"),
    ("19405", "上映20周年电影", "douban_annual_20th"),
    ("19406", "上映30周年电影", "douban_annual_30th"),
    ("19407", "上映40周年电影", "douban_annual_40th"),
    ("19408", "上映50周年电影", "douban_annual_50th"),
    ("19409", "2027最值得期待华语电影", "douban_annual_next_chinese"),
    ("19410", "2027最值得期待外语电影", "douban_annual_next_foreign"),
)

DOUBAN_ANNUAL_EXTRA_COLLECTIONS = (
    ("19412", "评分最高华语剧集", "douban_annual_chinese_tv", "tv", "剧集"),
    ("19413", "评分最高英美新剧", "douban_annual_new_english_tv", "tv", "剧集"),
    ("19414", "评分最高英美续订剧", "douban_annual_returning_english_tv", "tv", "剧集"),
    ("19415", "评分最高韩国剧集", "douban_annual_korean_tv", "tv", "剧集"),
    ("19416", "评分最高日本剧集", "douban_annual_japanese_tv", "tv", "剧集"),
    ("19417", "最受关注综艺", "douban_annual_variety", "tv", "综艺"),
    ("19418", "评分最高动画剧集", "douban_annual_animation_tv", "tv", "动画"),
    ("19419", "评分最高大陆微短剧", "douban_annual_short_tv", "tv", "短剧"),
    ("19420", "评分最高纪录剧集", "douban_annual_documentary_tv", "tv", "纪录片"),
    ("19421", "2027最值得期待剧集", "douban_annual_next_tv", "tv", "剧集"),
)


def _genre_slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").casefold()).strip("_") or "genre"


def _genre_category_id(group: str, slug: str) -> str:
    return f"{group}_genre_{_genre_slug(slug)}"


FEATURED_CATEGORY_ORDER = (
    "movie_trending",
    "movie_anticipated",
    "movie_top",
    *(_genre_category_id("movie", slug) for slug, _ in SIMKL_MOVIE_GENRES),
    "tv_trending",
    "tv_popular",
    "tv_top",
    *(_genre_category_id("tv", slug) for slug, _ in SIMKL_TV_GENRES),
    "anime_trending",
    "anime_season",
    "anime_top",
    *(_genre_category_id("anime", name) for name in ANILIST_GENRES),
    *(category_id for category_id, _, _ in DOUBAN_FIXED_CATEGORIES),
    *(_genre_category_id("douban", slug) for _, slug in DOUBAN_GENRES),
    *(category_id for _, _, category_id in DOUBAN_ANNUAL_COLLECTIONS),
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


_GENRE_LABELS = {
    "Action": "动作",
    "Adventure": "冒险",
    "Comedy": "喜剧",
    "Drama": "剧情",
    "Ecchi": "福利",
    "Fantasy": "奇幻",
    "Horror": "恐怖",
    "Mahou Shoujo": "魔法少女",
    "Mecha": "机甲",
    "Music": "音乐",
    "Mystery": "悬疑",
    "Psychological": "心理",
    "Romance": "恋爱",
    "Sci-Fi": "科幻",
    "Slice of Life": "日常",
    "Sports": "运动",
    "Supernatural": "超自然",
    "Thriller": "惊悚",
}

_ANILIST_STATUS_LABELS = {
    "FINISHED": "已完结",
    "RELEASING": "连载中",
    "NOT_YET_RELEASED": "未播出",
    "CANCELLED": "已取消",
    "HIATUS": "休载中",
}

_ANILIST_SOURCE_LABELS = {
    "ORIGINAL": "原创",
    "MANGA": "漫画",
    "LIGHT_NOVEL": "轻小说",
    "VISUAL_NOVEL": "视觉小说",
    "VIDEO_GAME": "游戏",
    "NOVEL": "小说",
    "ONE_SHOT": "单篇",
    "WEB_NOVEL": "网络小说",
}

_SIMKL_STATUS_LABELS = {
    "airing": "连载中",
    "continuing": "连载中",
    "ongoing": "连载中",
    "returning series": "连载中",
    "ended": "已完结",
    "completed": "已完结",
    "upcoming": "未播出",
    "planned": "计划中",
    "in production": "制作中",
    "canceled": "已取消",
    "cancelled": "已取消",
}

_TMDB_MOVIE_GENRES = {
    12: "冒险",
    14: "奇幻",
    16: "动画",
    18: "剧情",
    27: "恐怖",
    28: "动作",
    35: "喜剧",
    36: "历史",
    37: "西部",
    53: "惊悚",
    80: "犯罪",
    99: "纪录",
    878: "科幻",
    9648: "悬疑",
    10402: "音乐",
    10749: "爱情",
    10751: "家庭",
    10752: "战争",
    10770: "电视电影",
}

_TMDB_TV_GENRES = {
    16: "动画",
    18: "剧情",
    35: "喜剧",
    37: "西部",
    80: "犯罪",
    99: "纪录",
    9648: "悬疑",
    10751: "家庭",
    10759: "动作冒险",
    10762: "儿童",
    10763: "新闻",
    10764: "真人秀",
    10765: "科幻奇幻",
    10766: "肥皂剧",
    10767: "脱口秀",
    10768: "战争政治",
}


def _genre_labels(genres) -> list[str]:
    return [_GENRE_LABELS.get(str(value), str(value)) for value in (genres or []) if str(value).strip()]


def _minutes_value(value) -> int | None:
    text = str(value or "")
    hours = re.search(r"(\d+)\s*(?:h|hr|hrs|hour|hours|小时)", text, re.I)
    minutes = re.search(r"(\d+)\s*(?:m|min|mins|minute|minutes|分钟?)", text, re.I)
    if hours or minutes:
        total = (int(hours.group(1)) * 60 if hours else 0) + (int(minutes.group(1)) if minutes else 0)
        return total or None
    match = re.search(r"\d+", text)
    return int(match.group(0)) if match else None


_CN_NUMERALS = {
    "零": 0,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


def _cn_number(value) -> int | None:
    text = str(value or "").strip()
    if text.isdigit():
        return int(text)
    if not text or any(char not in _CN_NUMERALS and char not in "十百" for char in text):
        return None
    total = 0
    current = 0
    for char in text:
        if char in _CN_NUMERALS:
            current = _CN_NUMERALS[char]
        elif char == "十":
            total += (current or 1) * 10
            current = 0
        elif char == "百":
            total += (current or 1) * 100
            current = 0
    return total + current or None


def _season_number(text) -> int | None:
    value = str(text or "").casefold()
    patterns = (
        r"season\s*(\d+)",
        r"(\d+)(?:st|nd|rd|th)\s*season",
        r"第\s*([0-9一二三四五六七八九十百]+)\s*[季期]",
    )
    for pattern in patterns:
        match = re.search(pattern, value)
        if match:
            number = int(match.group(1)) if match.group(1).isdigit() else _cn_number(match.group(1))
            if number:
                return number
    match = re.search(r"(?:^|\s)(\d{1,2})\s*$", value)
    if match:
        return int(match.group(1))
    roman = re.search(r"\b(ii|iii|iv|v|vi)\s*$", value)
    if roman:
        return {"ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6}[roman.group(1)]
    return None


def _search_text(value) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", str(value or ""))).strip()


def _has_cjk(text) -> bool:
    return bool(_CJK_RE.search(str(text or "")))


def _title_key(text) -> str:
    value = str(text or "").casefold()
    value = re.sub(r"\b(the|a|an)\b", " ", value)
    return re.sub(r"[^0-9a-z\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]+", "", value)


def _year_from_value(value) -> int | None:
    match = re.search(r"(19|20)\d{2}", str(value or ""))
    return int(match.group(0)) if match else None


def _rm_text(value) -> str:
    return _clean_text(value, limit=0)


def _media_item(media: dict, rank: int, airing: dict | None = None) -> dict:
    display, original = _choose_anilist_title(media)
    titles = media.get("title") or {}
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
    studios = []
    for studio in (media.get("studios") or {}).get("nodes") or []:
        name = str((studio or {}).get("name") or "").strip()
        if name:
            studios.append(name)
    search_titles = []
    for value in (
        (titles.get("romaji") if isinstance(titles, dict) else ""),
        (titles.get("english") if isinstance(titles, dict) else ""),
        (titles.get("native") if isinstance(titles, dict) else ""),
    ):
        value = str(value or "").strip()
        if value and value not in search_titles:
            search_titles.append(value)
    english_title = str((titles.get("english") if isinstance(titles, dict) else "") or "").strip()
    return {
        "id": media.get("id"),
        "title": display,
        "original_title": original,
        "english_title": english_title,
        "search_query": english_title or original,
        "native_title": str((titles.get("native") if isinstance(titles, dict) else "") or ""),
        "search_titles": search_titles,
        "year": int(year) if isinstance(year, (int, float)) else None,
        "format": fmt,
        "format_label": _format_label(fmt),
        "rating": rating,
        "genres": [str(value) for value in (media.get("genres") or [])[:4]],
        "genre_labels": _genre_labels((media.get("genres") or [])[:4]),
        "overview": _clean_text(media.get("description") or "", limit=1600),
        "overview_lang": "en",
        "poster": f"/api/featured/image/anilist/{cover_rel}" if cover_rel else "",
        "banner": f"/api/featured/image/anilist/{banner_rel}" if banner_rel else "",
        "rank": rank,
        "episode": episode,
        "episodes_total": int(media.get("episodes") or 0) or None,
        "duration_minutes": _minutes_value(media.get("duration")),
        "status": str(media.get("status") or ""),
        "status_label": _ANILIST_STATUS_LABELS.get(str(media.get("status") or ""), ""),
        "source_material": str(media.get("source") or ""),
        "source_material_label": _ANILIST_SOURCE_LABELS.get(str(media.get("source") or ""), ""),
        "studio": " / ".join(studios[:3]),
        "country": str(media.get("countryOfOrigin") or ""),
        "popularity": int(media.get("popularity") or 0) or None,
        "favourites": int(media.get("favourites") or 0) or None,
        "votes": None,
        "site_url": str(media.get("siteUrl") or ""),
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


def douban_image_rel(url) -> str:
    if not url:
        return ""
    parsed = urlsplit(str(url))
    if parsed.scheme not in ("http", "https") or not (parsed.hostname or "").lower().endswith("doubanio.com"):
        return ""
    rel = parsed.path.lstrip("/")
    return rel if DOUBAN_IMAGE_PATH_RE.fullmatch(rel) else ""


def valid_douban_image_rel(rel: str) -> bool:
    return bool(DOUBAN_IMAGE_PATH_RE.fullmatch(str(rel or "")))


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


def fetch_douban_image(rel: str, limit: int = 8 * 1024 * 1024) -> bytes:
    if not valid_douban_image_rel(rel):
        raise FeaturedError("豆瓣图片地址不受信任")
    for host in ("img9.doubanio.com", "img3.doubanio.com", "img1.doubanio.com", "img2.doubanio.com"):
        try:
            return _fetch_fixed_image(
                f"https://{host}/{rel}",
                limit,
                headers={
                    "User-Agent": DESKTOP_BROWSER_UA,
                    "Referer": "https://movie.douban.com/",
                },
            )
        except Exception:
            continue
    raise FeaturedError("豆瓣图片暂时无法获取")


def _fetch_fixed_image(url: str, limit: int, headers: dict | None = None) -> bytes:
    request_headers = {"User-Agent": USER_AGENT, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"}
    if headers:
        request_headers.update(headers)
    with httpx.Client(
        timeout=httpx.Timeout(15.0, connect=8.0),
        follow_redirects=False,
        headers=request_headers,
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
    # Bump when the per-item payload shape changes so today's cached payload is
    # replaced instead of being served without the new fields.
    CACHE_VERSION = 7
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
                "id": "anime_trending",
                "name": "近期热门",
                "group": "anime",
                "kind": "ranking",
                "subtitle": "AniList 全站正在升温",
                "board_title": f"近期热门动画 TOP {FEATURED_TOP_LIMIT}",
                "eyebrow": "ANILIST TRENDING",
                "query": "sort: [TRENDING_DESC]",
                "per_page": FEATURED_LIMIT,
                "limit": FEATURED_TOP_LIMIT,
            },
            {
                "id": "anime_season",
                "name": "当季新番",
                "group": "anime",
                "kind": "ranking",
                "subtitle": f"{year} {season_label}新番",
                "board_title": f"当季新番 TOP {FEATURED_TOP_LIMIT}",
                "eyebrow": "ANILIST DAILY",
                "query": f"season: {season}, seasonYear: {year}, sort: [POPULARITY_DESC]",
                "per_page": FEATURED_LIMIT,
                "limit": FEATURED_TOP_LIMIT,
            },
            {
                "id": "anime_top",
                "name": "高分动画",
                "group": "anime",
                "kind": "ranking",
                "subtitle": "高人气口碑之作",
                "board_title": f"高分动画 TOP {FEATURED_TOP_LIMIT}",
                "eyebrow": "ANILIST TOP RATED",
                "query": "sort: [SCORE_DESC]",
                "per_page": FEATURED_LIMIT,
                "limit": FEATURED_TOP_LIMIT,
                "popularity_min": 20000,
            },
        ]
        for genre in ANILIST_GENRES:
            label = _genre_labels([genre])[0]
            specs.append(
                {
                    "id": _genre_category_id("anime", genre),
                    "name": label,
                    "group": "anime",
                    "kind": "ranking",
                    "subtitle": f"AniList {label}类型",
                    "board_title": f"{label}动画 TOP {FEATURED_LIMIT}",
                    "eyebrow": "ANILIST GENRE",
                    "query": f"genre: {json.dumps(genre)}, sort: [POPULARITY_DESC]",
                    "per_page": FEATURED_LIMIT,
                }
            )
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
                    "board_title": _board_title_with_count(spec["board_title"], len(items)),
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
                if len(items) >= FEATURED_LIMIT:
                    break
            return items

        target = min(FEATURED_TOP_LIMIT, int(spec.get("limit") or FEATURED_LIMIT))
        per_page = max(1, min(FEATURED_LIMIT, int(spec.get("per_page") or FEATURED_LIMIT)))
        popularity_min = int(spec.get("popularity_min") or 0)
        items = []
        seen_ids = set()
        # AniList caps Page.perPage at 50; the first three fixed boards need two pages.
        for page_number in range(1, 13):
            query = (
                "query { Page(page: %d, perPage: %d) { media(type: ANIME, isAdult: false, %s) { %s } } }"
                % (page_number, per_page, spec["query"], ANILIST_MEDIA_FIELDS)
            )
            page = self._post(client, query)
            rows = [row for row in (page.get("media") or []) if isinstance(row, dict)]
            if not rows:
                break
            new_rows = 0
            for row in rows:
                media_id = row.get("id")
                if media_id in seen_ids:
                    continue
                seen_ids.add(media_id)
                new_rows += 1
                if popularity_min and (
                    int(row.get("popularity") or 0) < popularity_min or row.get("format") == "MUSIC"
                ):
                    continue
                item = _media_item(row, len(items) + 1)
                if not item.get("poster"):
                    continue
                items.append(item)
                if len(items) >= target:
                    return items
            if len(rows) < per_page or new_rows == 0:
                break
        return items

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
  duration
  status
  source
  averageScore
  popularity
  favourites
  genres
  isAdult
  countryOfOrigin
  coverImage { extraLarge large }
  bannerImage
  siteUrl
  studios(isMain: true) { nodes { name } }
  nextAiringEpisode { episode airingAt }
"""


class SimklFeatured(DailyFeaturedSource):
    source_id = "simkl"
    display_name = "Simkl"
    cache_key = "featured_simkl_cache_v1"

    def _fetch_categories(self, client, now: datetime):
        site_specs = [
            {
                "id": "movie_trending",
                "group": "movie",
                "kind": "movie",
                "path": "/movies/all/popular-today/",
                "name": "热门电影",
                "subtitle": "Simkl 今日全站热度",
                "board_title": f"热门电影 TOP {FEATURED_TOP_LIMIT}",
                "eyebrow": "SIMKL TRENDING",
                "genre_label": "",
                "limit": FEATURED_TOP_LIMIT,
            },
            {
                "id": "movie_anticipated",
                "group": "movie",
                "kind": "movie",
                "path": "/movies/new/most-anticipated/",
                "name": "最受期待",
                "subtitle": "Simkl 影迷最期待的待映新片",
                "board_title": f"最受期待电影 TOP {FEATURED_TOP_LIMIT}",
                "eyebrow": "SIMKL MOST ANTICIPATED",
                "genre_label": "",
                "limit": FEATURED_TOP_LIMIT,
            },
            {
                "id": "movie_top",
                "group": "movie",
                "kind": "movie",
                "path": "/movies/all/top-rated/all-years/",
                "name": "高分电影",
                "subtitle": "Simkl 全年代 Top Rated",
                "board_title": f"高分电影 TOP {FEATURED_TOP_LIMIT}",
                "eyebrow": "SIMKL TOP RATED",
                "genre_label": "",
                "limit": FEATURED_TOP_LIMIT,
            },
        ]
        for slug, label in SIMKL_MOVIE_GENRES:
            site_specs.append(
                {
                    "id": _genre_category_id("movie", slug),
                    "group": "movie",
                    "kind": "movie",
                    "path": f"/movies/{slug}/",
                    "name": label,
                    "subtitle": f"Simkl {label}电影",
                    "board_title": f"{label}电影 TOP {FEATURED_LIMIT}",
                    "eyebrow": "SIMKL GENRE",
                    "genre_label": label,
                    "limit": FEATURED_LIMIT,
                }
            )
        site_specs.extend(
            [
                {
                    "id": "tv_trending",
                    "group": "tv",
                    "kind": "tv",
                    "path": "/tv/all/popular-today/",
                    "name": "热门剧集",
                    "subtitle": "Simkl 今日全站热度",
                    "board_title": f"热门剧集 TOP {FEATURED_TOP_LIMIT}",
                    "eyebrow": "SIMKL TRENDING",
                    "genre_label": "",
                    "limit": FEATURED_TOP_LIMIT,
                },
                {
                    "id": "tv_popular",
                    "group": "tv",
                    "kind": "tv",
                    "path": "/tv/all/this-year/",
                    "name": "今年热门",
                    "subtitle": "Simkl 今年人气剧集",
                    "board_title": f"今年热门剧集 TOP {FEATURED_TOP_LIMIT}",
                    "eyebrow": "SIMKL THIS YEAR",
                    "genre_label": "",
                    "limit": FEATURED_TOP_LIMIT,
                },
                {
                    "id": "tv_top",
                    "group": "tv",
                    "kind": "tv",
                    "path": "/tv/all/top-rated/all-years/",
                    "name": "高分剧集",
                    "subtitle": "Simkl 全年代 Top Rated",
                    "board_title": f"高分剧集 TOP {FEATURED_TOP_LIMIT}",
                    "eyebrow": "SIMKL TOP RATED",
                    "genre_label": "",
                    "limit": FEATURED_TOP_LIMIT,
                },
            ]
        )
        for slug, label in SIMKL_TV_GENRES:
            site_specs.append(
                {
                    "id": _genre_category_id("tv", slug),
                    "group": "tv",
                    "kind": "tv",
                    "path": f"/tv/{slug}/",
                    "name": label,
                    "subtitle": f"Simkl {label}剧集",
                    "board_title": f"{label}剧集 TOP {FEATURED_LIMIT}",
                    "eyebrow": "SIMKL GENRE",
                    "genre_label": label,
                    "limit": FEATURED_LIMIT,
                }
            )

        def load_site(spec):
            try:
                return spec, self._fetch_simkl_site_items(
                    client,
                    spec["path"],
                    spec["kind"],
                    spec.get("genre_label", ""),
                    spec.get("limit", FEATURED_LIMIT),
                )
            except Exception:
                return spec, []

        site_items = {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            for spec, items in pool.map(load_site, site_specs):
                if items:
                    site_items[spec["id"]] = items
        for required in (
            "movie_trending",
            "movie_anticipated",
            "movie_top",
            "tv_trending",
            "tv_popular",
            "tv_top",
        ):
            if not site_items.get(required):
                raise FeaturedError(f"Simkl 榜单为空：{required}")

        categories = []
        for spec in site_specs:
            if spec["id"] not in site_items:
                continue
            categories.append(
                self._make_category(
                    spec["id"],
                    spec["name"],
                    spec["group"],
                    spec["subtitle"],
                    spec["board_title"],
                    spec["eyebrow"],
                    site_items[spec["id"]],
                )
            )
        return categories

    def _make_category(self, category_id, name, group, subtitle, board_title, eyebrow, items):
        return {
            "id": category_id,
            "name": name,
            "group": group,
            "kind": "ranking",
            "subtitle": subtitle,
            "board_title": _board_title_with_count(board_title, len(items)),
            "eyebrow": eyebrow,
            "source": self.source_id,
            "items": items,
        }

    @staticmethod
    def _fetch_simkl_site_items(
        client, path: str, kind: str, genre_label: str = "", limit: int = FEATURED_LIMIT
    ) -> list[dict]:
        response = client.get(
            f"https://simkl.com{path}",
            headers={
                "User-Agent": DESKTOP_BROWSER_UA,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        response.raise_for_status()
        return SimklFeatured._parse_simkl_site_items(response.text, kind, genre_label)[:limit]

    @staticmethod
    def _parse_simkl_site_items(text: str, kind: str, genre_label: str = "") -> list[dict]:
        pattern = re.compile(
            r'<table\b(?=[^>]*class="[^"]*rightPostersContainer[^"]*")'
            r'(?=[^>]*id="c(\d+)")[^>]*>(.*?)</table>',
            re.S | re.I,
        )
        poster_pattern = re.compile(r"simkl\.in/posters/(\d{1,8}/[A-Za-z0-9_-]{1,80})_m\.jpg", re.I)
        results = []
        seen = set()
        for match in pattern.finditer(text):
            card_id, block = match.group(1), match.group(2)
            link = re.search(r'<a[^>]+href="/(movies|tv)/(\d+)/[^"]+"', block, re.I)
            if not link or link.group(1).casefold() != ("movies" if kind == "movie" else "tv"):
                continue
            item_id = link.group(2)
            if item_id in seen:
                continue
            title_match = re.search(
                r'<div[^>]*class="[^"]*SimklTVPosterAltText[^"]*"[^>]*>(.*?)</div>',
                block,
                re.S | re.I,
            )
            if title_match:
                title = _clean_text(title_match.group(1))
            else:
                alt_match = re.search(r'<img[^>]+alt="([^"]*)"', block, re.I)
                title = _clean_text(alt_match.group(1)) if alt_match else ""
            if not title:
                continue
            poster_match = poster_pattern.search(block)
            poster_token = poster_match.group(1) if poster_match else ""
            poster_url = (
                f"/api/featured/image/simkl/poster/{poster_token}"
                if valid_simkl_image_token(poster_token)
                else ""
            )
            rating = None
            ratings_block = re.search(
                r'<div[^>]*class="[^"]*SimklTVPosterRatings[^"]*"[^>]*>(.*?)</div>',
                block,
                re.S | re.I,
            )
            if ratings_block:
                numbers = re.findall(r">\s*(\d+(?:\.\d+)?)\s*<", ratings_block.group(1))
                if numbers:
                    rating = round(float(numbers[-1]), 1)
            results.append(
                {
                    "id": card_id or item_id,
                    "title": title,
                    "original_title": title,
                    "english_title": title,
                    "native_title": "",
                    "search_titles": [title],
                    "search_query": title,
                    "year": None,
                    "format": kind,
                    "format_label": "电影" if kind == "movie" else "剧集",
                    "rating": rating,
                    "genres": [],
                    "genre_labels": [genre_label] if genre_label else [],
                    "overview": "",
                    "overview_lang": "en",
                    "poster": poster_url,
                    "banner": "",
                    "rank": len(results) + 1,
                    "episode": 0,
                    "episodes_total": None,
                    "duration_minutes": None,
                    "status": "",
                    "status_label": "",
                    "source_material": "",
                    "source_material_label": "",
                    "studio": "",
                    "country": "",
                    "popularity": None,
                    "favourites": None,
                    "votes": None,
                    "airing_at": 0,
                    "runtime": "",
                    "source": "simkl",
                    "site_url": f"https://simkl.com/{link.group(1)}/{item_id}/",
                }
            )
            seen.add(item_id)
        return results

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
        return [
            self._simkl_item(row, kind, index + 1)
            for index, (_, _, row) in enumerate(scored[:FEATURED_LIMIT])
        ]

    def _simkl_item(self, row: dict, kind: str, rank: int) -> dict:
        rating, votes = _simkl_rating(row)
        title = str(row.get("title") or "").strip()
        poster = str(row.get("poster") or "").strip()
        fanart = str(row.get("fanart") or "").strip()
        poster_url = f"/api/featured/image/simkl/poster/{poster}" if valid_simkl_image_token(poster) else ""
        banner_url = f"/api/featured/image/simkl/fanart/{fanart}" if valid_simkl_image_token(fanart) else ""
        runtime = _rm_text(row.get("runtime"))
        genres = [str(value) for value in (row.get("genres") or []) if str(value).strip()]
        status = str(row.get("status") or "").strip()
        return {
            "id": (row.get("ids") or {}).get("simkl_id") or row.get("url") or title,
            "title": title,
            "original_title": title,
            "english_title": title,
            "native_title": "",
            "search_titles": [title],
            "search_query": title,
            "year": _year_from_value(row.get("release_date")),
            "format": kind,
            "format_label": "电影" if kind == "movie" else "剧集",
            "rating": rating,
            "genres": genres,
            "genre_labels": _genre_labels(genres),
            "overview": _clean_text(row.get("overview") or "", limit=1600),
            "overview_lang": "en",
            "poster": poster_url,
            "banner": banner_url,
            "rank": rank,
            "episode": 0,
            "episodes_total": int(row.get("total_episodes") or 0) or None,
            "duration_minutes": _minutes_value(runtime),
            "status": status,
            "status_label": _SIMKL_STATUS_LABELS.get(status.casefold(), status),
            "source_material": "",
            "source_material_label": "",
            "studio": str(row.get("network") or "").strip(),
            "country": str(row.get("country") or "").strip(),
            "popularity": None,
            "favourites": None,
            "votes": votes or None,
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


class DoubanFeatured(DailyFeaturedSource):
    """Daily Douban charts, genre rankings and the 2026 annual movie lists."""

    source_id = "douban"
    display_name = "豆瓣"
    cache_key = "featured_douban_cache_v1"
    CACHE_VERSION = 2
    NEW_SEARCH_URL = "https://movie.douban.com/j/new_search_subjects"
    SEARCH_URL = "https://movie.douban.com/j/search_subjects"
    NOWPLAYING_URL = "https://movie.douban.com/cinema/nowplaying/"
    COLLECTION_ITEMS_URL = "https://m.douban.com/rexxar/api/v2/subject_collection/{collection_id}/items"

    def _new_client(self):
        return httpx.Client(
            timeout=httpx.Timeout(20.0, connect=8.0),
            follow_redirects=True,
            headers={
                "User-Agent": DESKTOP_BROWSER_UA,
                "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9",
                "Referer": "https://movie.douban.com/",
            },
        )

    def _make_category(self, category_id, name, group, subtitle, board_title, eyebrow, items):
        return {
            "id": category_id,
            "name": name,
            "group": group,
            "kind": "ranking",
            "subtitle": subtitle,
            "board_title": _board_title_with_count(board_title, len(items)),
            "eyebrow": eyebrow,
            "source": self.source_id,
            "items": items,
        }

    def _item(
        self,
        *,
        subject_id,
        title,
        rank,
        kind="movie",
        format_label="电影",
        rating=None,
        votes=0,
        cover="",
        year=None,
        genres=None,
        directors=None,
        actors=None,
        region="",
        overview="",
        duration=None,
        site_url="",
        episodes_total=None,
    ):
        try:
            rating_value = round(float(rating), 1) if rating not in (None, "") else None
        except (TypeError, ValueError):
            rating_value = None
        if rating_value is not None and rating_value <= 0:
            rating_value = None
        try:
            vote_count = int(votes or 0)
        except (TypeError, ValueError):
            vote_count = 0
        genre_list = [str(value).strip() for value in (genres or []) if str(value).strip()]
        director_list = [str(value).strip() for value in (directors or []) if str(value).strip()]
        actor_list = [str(value).strip() for value in (actors or []) if str(value).strip()]
        poster_rel = douban_image_rel(cover)
        subject = str(subject_id or title or "").strip()
        return {
            "id": subject,
            "title": title,
            "original_title": title,
            "english_title": title,
            "native_title": "",
            "search_titles": [title],
            "search_query": title,
            "year": _year_from_value(year),
            "format": kind,
            "format_label": format_label,
            "rating": rating_value,
            "votes": vote_count or None,
            "genres": genre_list,
            "genre_labels": _genre_labels(genre_list),
            "overview": _clean_text(overview, limit=1600),
            "overview_lang": "zh",
            "poster": f"/api/featured/image/douban/{poster_rel}" if poster_rel else "",
            "banner": "",
            "rank": rank,
            "episode": 0,
            "episodes_total": int(episodes_total or 0) or None,
            "duration_minutes": _minutes_value(duration),
            "status": "",
            "status_label": "",
            "source_material": "",
            "source_material_label": "",
            "studio": "",
            "country": region,
            "directors": director_list,
            "actors": actor_list,
            "popularity": None,
            "favourites": None,
            "airing_at": 0,
            "runtime": str(duration or ""),
            "source": self.source_id,
            "site_url": site_url or f"https://movie.douban.com/subject/{subject}/",
        }

    def _item_from_search(self, row, rank, *, kind="movie", format_label="电影", genre=""):
        episodes_match = re.search(r"(\d+)\s*集", str(row.get("episodes_info") or ""))
        return self._item(
            subject_id=row.get("id"),
            title=str(row.get("title") or "").strip(),
            rank=rank,
            kind=kind,
            format_label=format_label,
            rating=row.get("rate") or row.get("rating"),
            votes=row.get("votes") or row.get("vote_count") or 0,
            cover=row.get("cover") or row.get("cover_url") or "",
            year=row.get("year"),
            genres=[genre] if genre else [],
            directors=row.get("directors") or [],
            actors=row.get("casts") or [],
            episodes_total=int(episodes_match.group(1)) if episodes_match else None,
            site_url=str(row.get("url") or ""),
        )

    def _item_from_nowplaying(self, card, rank):
        attrs = card.attrs
        image = card.select_one("img[src]")
        director_text = str(attrs.get("data-director") or "")
        actors_text = str(attrs.get("data-actors") or "")
        return self._item(
            subject_id=attrs.get("data-subject") or card.get("id"),
            title=str(attrs.get("data-title") or "").strip(),
            rank=rank,
            rating=attrs.get("data-score"),
            votes=attrs.get("data-votecount"),
            cover=image.get("src") if image else "",
            year=attrs.get("data-release"),
            directors=re.split(r"\s+", director_text) if director_text else [],
            actors=[value.strip() for value in actors_text.split("/") if value.strip()],
            region=str(attrs.get("data-region") or ""),
            duration=attrs.get("data-duration"),
        )

    def _item_from_annual(self, row, rank, kind="movie", format_label="电影"):
        rating = row.get("rating") or {}
        subtitle_parts = [
            value.strip() for value in str(row.get("card_subtitle") or "").split("/") if value.strip()
        ]
        year = subtitle_parts[0] if len(subtitle_parts) > 0 else None
        region = subtitle_parts[1] if len(subtitle_parts) > 1 else ""
        genres = re.split(r"\s+", subtitle_parts[2]) if len(subtitle_parts) > 2 else []
        directors = re.split(r"\s*/\s*|\s+", subtitle_parts[3]) if len(subtitle_parts) > 3 else []
        actors = re.split(r"\s*/\s*", subtitle_parts[4]) if len(subtitle_parts) > 4 else []
        return self._item(
            subject_id=row.get("id"),
            title=str(row.get("title") or "").strip(),
            rank=rank,
            kind=kind,
            format_label=format_label,
            rating=rating.get("value") if isinstance(rating, dict) else None,
            votes=rating.get("count") if isinstance(rating, dict) else 0,
            cover=row.get("cover_url") or row.get("cover") or "",
            year=year,
            genres=genres,
            directors=directors,
            actors=actors,
            region=region,
            overview=row.get("description") or "",
            site_url=str(row.get("url") or ""),
        )

    def _fetch_new_search(self, client, tags, limit):
        response = client.get(
            self.NEW_SEARCH_URL,
            params={"sort": "U", "range": "0,10", "tags": tags, "start": 0, "limit": limit},
        )
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("data") if isinstance(payload, dict) else None
        return rows if isinstance(rows, list) else []

    def _fetch_search(self, client, kind, tag, limit):
        response = client.get(
            self.SEARCH_URL,
            params={"type": kind, "tag": tag, "page_limit": limit, "page_start": 0},
        )
        response.raise_for_status()
        payload = response.json()
        rows = payload.get("subjects") if isinstance(payload, dict) else None
        return rows if isinstance(rows, list) else []

    def _fetch_annual_categories(self, client):
        categories = []
        try:
            client.get("https://m.douban.com/subject_collection/19394")
        except Exception:
            return categories
        collection_specs = [
            (collection_id, name, category_id, "movie", "电影")
            for collection_id, name, category_id in DOUBAN_ANNUAL_COLLECTIONS
        ] + list(DOUBAN_ANNUAL_EXTRA_COLLECTIONS)
        for collection_id, name, category_id, kind, format_label in collection_specs:
            try:
                response = client.get(
                    self.COLLECTION_ITEMS_URL.format(collection_id=collection_id),
                    params={
                        "for_mobile": 1,
                        "start": 0,
                        "count": 20,
                        "ck": client.cookies.get("ck") or "",
                    },
                    headers={"Referer": f"https://m.douban.com/subject_collection/{collection_id}"},
                )
                response.raise_for_status()
                payload = response.json()
                rows = payload.get("subject_collection_items") if isinstance(payload, dict) else None
                items = [
                    self._item_from_annual(
                        row,
                        index + 1,
                        kind="tv" if str(row.get("type") or "").lower() in ("tv", "show", "variety") else kind,
                        format_label=format_label,
                    )
                    for index, row in enumerate(rows or [])
                    if isinstance(row, dict) and str(row.get("title") or "").strip()
                ]
            except Exception:
                items = []
            if items:
                categories.append(
                    self._make_category(
                        category_id,
                        name,
                        "douban_annual",
                        "豆瓣2026年度电影榜单",
                        f"豆瓣2026{name} TOP 10",
                        "DOUBAN 2026",
                        items,
                    )
                )
        return categories

    def _fetch_categories(self, client, now: datetime):
        categories = []
        try:
            response = client.get(self.NOWPLAYING_URL)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            items = [
                self._item_from_nowplaying(card, index + 1)
                for index, card in enumerate(soup.select("#nowplaying .list-item"))
                if str(card.attrs.get("data-title") or "").strip()
            ]
            if items:
                categories.append(
                    self._make_category(
                        "douban_nowplaying",
                        "正在热映",
                        "douban",
                        "豆瓣实时在映影片",
                        "豆瓣正在热映 TOP 100",
                        "DOUBAN NOW PLAYING",
                        items,
                    )
                )
        except Exception:
            pass

        for category_id, name, mode in DOUBAN_FIXED_CATEGORIES:
            if mode == "nowplaying":
                continue
            try:
                if mode == "new_movie":
                    rows = self._fetch_new_search(client, "电影", 100)
                    kind, format_label, board, eyebrow = "movie", "电影", "豆瓣热门电影 TOP 100", "DOUBAN DAILY"
                elif mode == "new_movie_top":
                    rows = self._fetch_new_search(client, "电影,豆瓣高分", 100)
                    kind, format_label, board, eyebrow = "movie", "电影", "豆瓣高分电影 TOP 100", "DOUBAN DAILY"
                elif mode == "new_movie_hidden":
                    rows = self._fetch_new_search(client, "电影,冷门佳片", 100)
                    kind, format_label, board, eyebrow = "movie", "电影", "豆瓣冷门佳片 TOP 100", "DOUBAN DAILY"
                elif mode == "new_tv":
                    rows = self._fetch_new_search(client, "电视剧", 100)
                    kind, format_label, board, eyebrow = "tv", "剧集", "豆瓣热门剧集 TOP 100", "DOUBAN DAILY"
                elif mode == "search_tv_variety":
                    rows = self._fetch_search(client, "tv", "综艺", 100)
                    kind, format_label, board, eyebrow = "tv", "综艺", "豆瓣热门综艺 TOP 100", "DOUBAN DAILY"
                else:
                    continue
                items = [
                    self._item_from_search(row, index + 1, kind=kind, format_label=format_label)
                    for index, row in enumerate(rows)
                    if isinstance(row, dict) and str(row.get("title") or "").strip()
                ]
            except Exception:
                items = []
            if items:
                categories.append(
                    self._make_category(
                        category_id,
                        name,
                        "douban",
                        "豆瓣每日榜单",
                        board,
                        eyebrow,
                        items,
                    )
                )

        for tag, slug in DOUBAN_GENRES:
            try:
                rows = self._fetch_search(client, "movie", tag, 50)
                items = [
                    self._item_from_search(row, index + 1, kind="movie", format_label="电影", genre=tag)
                    for index, row in enumerate(rows)
                    if isinstance(row, dict) and str(row.get("title") or "").strip()
                ]
            except Exception:
                items = []
            if items:
                categories.append(
                    self._make_category(
                        _genre_category_id("douban", slug),
                        tag,
                        "douban",
                        "豆瓣分类排行榜",
                        f"豆瓣{tag} TOP 50",
                        "DOUBAN GENRE",
                        items,
                    )
                )

        for tag, slug in DOUBAN_TV_GENRES:
            try:
                rows = self._fetch_search(client, "tv", tag, 50)
                items = [
                    self._item_from_search(
                        row,
                        index + 1,
                        kind="tv",
                        format_label="纪录片" if tag == "纪录片" else "剧集",
                        genre=tag,
                    )
                    for index, row in enumerate(rows)
                    if isinstance(row, dict) and str(row.get("title") or "").strip()
                ]
            except Exception:
                items = []
            if items:
                categories.append(
                    self._make_category(
                        _genre_category_id("douban", slug),
                        tag,
                        "douban",
                        "豆瓣剧集排行榜",
                        f"豆瓣{tag} TOP 50",
                        "DOUBAN TV",
                        items,
                    )
                )

        categories.extend(self._fetch_annual_categories(client))
        return categories


class FeaturedLocalizer:
    """Supplement ranked entries with Chinese metadata from public pages.

    Ranking and poster data remain owned by AniList/Simkl. Only titles and
    synopses are localized. Entries are cached by source id for 30 days, with
    a shorter retry window for incomplete matches.
    """

    CACHE_KEY = "featured_zh_cache_v1"
    CACHE_VERSION = 2
    SUCCESS_TTL = 30 * 86400
    FAILURE_TTL = 7 * 86400
    REQUEST_INTERVAL = 0.5
    ENRICH_WORKERS = 4
    DOUBAN_EMPTY_LIMIT = 6
    DOUBAN_BACKOFF = 30 * 60

    def __init__(self, store, client_factory=None, clock=None, request_interval=None, tmdb_token=None):
        self.store = store
        self._client_factory = client_factory or self._new_client
        self._clock = clock or _now_shanghai
        self._request_interval = self.REQUEST_INTERVAL if request_interval is None else max(0.0, request_interval)
        self._tmdb_token = ""
        self._tmdb_token_source = "none"
        if tmdb_token is not None:
            value = str(tmdb_token or "").strip()
            self._tmdb_token = value
            self._tmdb_token_source = "explicit" if value else "none"
        else:
            self._tmdb_token, self._tmdb_token_source = self._resolve_tmdb_token()
        self._lock = threading.RLock()
        self._entries = self._load_cache()
        self._douban_backoff_until = 0.0
        self._douban_empty_streak = 0
        self._bg_lock = threading.RLock()
        self._bg_running = False
        self._bg_rerun = False
        self._bg_items: dict[str, dict] = {}
        self._bg_started_at = 0.0
        self._bg_finished_at = 0.0

    def _local_tmdb_token(self) -> str:
        try:
            return str(self.store.get_secret_setting(TMDB_TOKEN_SETTING, "") or "").strip()
        except Exception:
            return ""

    @staticmethod
    def _env_tmdb_token() -> str:
        for name in TMDB_TOKEN_ENVS:
            value = os.environ.get(name, "").strip()
            if value:
                return value
        return ""

    def _resolve_tmdb_token(self) -> tuple[str, str]:
        local = self._local_tmdb_token()
        if local:
            return local, "local"
        env = self._env_tmdb_token()
        if env:
            return env, "env"
        return "", "none"

    def public_config(self) -> dict:
        with self._lock:
            return {
                "configured": bool(self._tmdb_token),
                "source": self._tmdb_token_source,
                "has_local": bool(self._local_tmdb_token()),
                "env_available": bool(self._env_tmdb_token()),
            }

    def set_local_tmdb_token(self, token: str) -> dict:
        value = str(token or "").strip()
        if value and (
            len(value) < 10
            or len(value) > 4096
            or any(ch.isspace() or ord(ch) < 32 for ch in value)
        ):
            raise ValueError("TMDB 令牌格式不正确，请粘贴完整的 v4 Read Access Token 或 v3 API Key")
        probe = ""
        warning = ""
        if value:
            probe = self._probe_tmdb_token(value)
            if probe == "invalid":
                raise ValueError("TMDB 令牌无效或已失效，未保存")
            if probe == "unreachable":
                warning = "已保存，但暂时无法连接 TMDB 验证；稍后会自动重试"
        self.store.set_secret_setting(TMDB_TOKEN_SETTING, value)
        resolved, source = self._resolve_tmdb_token()
        with self._lock:
            changed = resolved != self._tmdb_token
            self._tmdb_token = resolved
            self._tmdb_token_source = source
            cleared = 0
            # 用户主动保存令牌时，重新尝试没有完整 TMDB 中文资料的条目。
            if resolved and (value or changed):
                stale = [
                    key
                    for key, entry in self._entries.items()
                    if not (
                        entry.get("tmdb_id")
                        and _has_cjk(entry.get("title"))
                        and _has_cjk(entry.get("overview"))
                    )
                ]
                for key in stale:
                    self._entries.pop(key, None)
                cleared = len(stale)
                if cleared:
                    self._save_cache()
        return {
            "changed": changed,
            "cleared": cleared,
            "warning": warning,
            "verified": (not value) or probe == "valid",
        }

    def _new_client(self):
        return httpx.Client(
            timeout=httpx.Timeout(12.0, connect=6.0),
            follow_redirects=True,
            headers={
                "User-Agent": DESKTOP_BROWSER_UA,
                "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            },
        )

    def _load_cache(self) -> dict:
        try:
            raw = self.store.get_setting(self.CACHE_KEY, "")
            if not raw:
                return {}
            value = json.loads(raw)
            if isinstance(value, dict) and value.get("version") == self.CACHE_VERSION:
                entries = value.get("entries")
                if isinstance(entries, dict):
                    return entries
        except (TypeError, ValueError):
            pass
        return {}

    def _save_cache(self):
        value = {"version": self.CACHE_VERSION, "entries": self._entries}
        with contextlib.suppress(Exception):
            self.store.set_setting(self.CACHE_KEY, json.dumps(value, ensure_ascii=False))

    @staticmethod
    def _key(item: dict) -> str:
        source = str(item.get("source") or "")
        ident = item.get("id")
        if ident is None:
            ident = f"{item.get('original_title') or item.get('title')}:{item.get('year') or ''}"
        return f"{source}:{ident}"

    def _entry_fresh(self, entry: dict | None, now_ts: float) -> bool:
        if not entry:
            return False
        # Once a TMDB token is added, earlier Mikan/Douban-only entries should
        # be revisited so the better localization can take effect immediately.
        if self._tmdb_token and not entry.get("tmdb_attempted"):
            return False
        if (
            self._tmdb_token
            and entry.get("tmdb_attempted")
            and int(entry.get("tmdb_locale_version") or 0) < TMDB_LOCALE_VERSION
        ):
            return False
        try:
            age = now_ts - float(entry.get("fetched_at") or 0)
        except (TypeError, ValueError):
            return False
        ttl = self.SUCCESS_TTL if entry.get("ok") else self.FAILURE_TTL
        return 0 <= age < ttl

    def _apply_entry(self, item: dict, entry: dict):
        title = str(entry.get("title") or "").strip()
        if title and _has_cjk(title):
            item["title"] = title
            item["localized_title"] = True
        overview = str(entry.get("overview") or "").strip()
        if overview:
            item["overview"] = overview
            item["overview_lang"] = "zh"
        if entry.get("genres") and (item.get("source") == "simkl" or not item.get("genre_labels")):
            item["genre_labels"] = list(entry["genres"])
        if not item.get("episodes_total") and entry.get("episodes_total"):
            item["episodes_total"] = entry["episodes_total"]
        if not item.get("duration_minutes") and entry.get("duration_minutes"):
            item["duration_minutes"] = entry["duration_minutes"]
        if not item.get("year") and entry.get("year"):
            item["year"] = entry["year"]
        for field in (
            "region",
            "directors",
            "actors",
            "douban_rating",
            "douban_id",
            "douban_url",
            "mikan_id",
            "mikan_url",
            "tmdb_id",
            "tmdb_url",
            "tmdb_rating",
            "tmdb_votes",
        ):
            if entry.get(field):
                item[field] = entry[field]
        if entry.get("region") and not item.get("country"):
            item["country"] = entry["region"]
        item["localized"] = bool(overview or item.get("localized_title"))
        item["localization_sources"] = list(entry.get("sources") or [])

    def apply(self, items) -> list[dict]:
        with self._lock:
            entries = dict(self._entries)
        result = []
        for original in items or []:
            item = dict(original)
            item.setdefault("overview_lang", "zh" if _has_cjk(item.get("overview")) else "en")
            item.setdefault("genre_labels", _genre_labels(item.get("genres") or []))
            entry = entries.get(self._key(item))
            if entry:
                self._apply_entry(item, entry)
            result.append(item)
        return result

    def status(self, items) -> dict:
        now_ts = self._clock().timestamp()
        with self._lock:
            entries = dict(self._entries)
            running = self._bg_running
            started_at = self._bg_started_at
            finished_at = self._bg_finished_at
        with self._bg_lock:
            queued = len(self._bg_items)
        unique = {}
        for item in items or []:
            unique.setdefault(self._key(item), item)
        zh_titles = zh_overviews = pending = failed = 0
        failed_items = []
        pending_items = []
        for key, item in unique.items():
            entry = entries.get(key)
            title = (entry or {}).get("title") or item.get("title")
            overview = (entry or {}).get("overview") or item.get("overview")
            if _has_cjk(title):
                zh_titles += 1
            if _has_cjk(overview):
                zh_overviews += 1
            if not self._entry_fresh(entry, now_ts):
                pending += 1
                if len(pending_items) < 8:
                    pending_items.append(
                        {
                            "title": str(title or "")[:120],
                            "source": str(item.get("source") or "")[:40],
                        }
                    )
            if entry and not entry.get("ok"):
                failed += 1
                if len(failed_items) < 8:
                    failed_items.append(
                        {
                            "title": str(title or "")[:120],
                            "source": str(item.get("source") or "")[:40],
                            "error": str(entry.get("error") or "补全失败")[:120],
                        }
                    )
        return {
            "total": len(unique),
            "zh_titles": zh_titles,
            "zh_overviews": zh_overviews,
            "pending": pending,
            "running": running,
            "queued": queued,
            "failed": failed,
            "failed_items": failed_items,
            "pending_items": pending_items,
            "background_started_at": started_at,
            "background_finished_at": finished_at,
            "tmdb_configured": bool(self._tmdb_token),
            "token_source": self._tmdb_token_source,
        }

    def reset_entries(self, mode: str = "failed") -> int:
        """Drop cached work items so the next localizer pass fetches them again."""
        now_ts = self._clock().timestamp()
        with self._lock:
            if mode == "failed":
                keys = [key for key, entry in self._entries.items() if not entry.get("ok")]
            elif mode == "pending":
                keys = [
                    key
                    for key, entry in self._entries.items()
                    if not entry.get("ok") or not self._entry_fresh(entry, now_ts)
                ]
            else:
                raise ValueError("不支持的本地化队列操作")
            for key in keys:
                self._entries.pop(key, None)
            if keys:
                self._save_cache()
        return len(keys)

    def start_background(self, items) -> bool:
        now_ts = self._clock().timestamp()
        with self._lock:
            pending = {
                self._key(item): item
                for item in (items or [])
                if not self._entry_fresh(self._entries.get(self._key(item)), now_ts)
            }
        if not pending:
            return False
        with self._bg_lock:
            self._bg_items.update(pending)
            if self._bg_running:
                self._bg_rerun = True
                return False
            self._bg_running = True
            self._bg_started_at = self._clock().timestamp()
            self._bg_finished_at = 0.0
        threading.Thread(
            target=self._background_run,
            name="cinebridge-featured-zh",
            daemon=True,
        ).start()
        return True

    def _background_run(self):
        try:
            while True:
                with self._bg_lock:
                    items = list(self._bg_items.values())
                    self._bg_items = {}
                    self._bg_rerun = False
                if items:
                    with contextlib.suppress(Exception):
                        self.enrich_many(items)
                with self._bg_lock:
                    if not self._bg_items and not self._bg_rerun:
                        self._bg_running = False
                        return
        finally:
            with self._bg_lock:
                self._bg_running = False
                self._bg_finished_at = self._clock().timestamp()

    def enrich_many(self, items, client=None) -> int:
        unique: dict[str, dict] = {}
        for item in items or []:
            unique.setdefault(self._key(item), item)
        if not unique:
            return 0
        now_ts = self._clock().timestamp()
        with self._lock:
            pending = [
                (key, item)
                for key, item in unique.items()
                if not self._entry_fresh(self._entries.get(key), now_ts)
            ]
        if not pending:
            return 0
        owned = client is None
        if owned and len(pending) >= 20:
            return self._enrich_many_parallel(pending)
        if owned:
            client = self._client_factory()
        processed = 0
        try:
            for index, (key, item) in enumerate(pending):
                now_ts = self._clock().timestamp()
                with self._lock:
                    if self._entry_fresh(self._entries.get(key), now_ts):
                        continue
                try:
                    entry = self._fetch_metadata(client, item)
                except Exception as exc:  # noqa: BLE001 - one bad page must not stop the queue
                    entry = {"ok": False, "error": type(exc).__name__}
                entry["fetched_at"] = int(self._clock().timestamp())
                with self._lock:
                    self._entries[key] = entry
                    self._save_cache()
                processed += 1
                if self._request_interval and index < len(pending) - 1:
                    time.sleep(self._request_interval)
        finally:
            if owned:
                with contextlib.suppress(Exception):
                    client.close()
        return processed

    def _enrich_many_parallel(self, pending) -> int:
        thread_local = threading.local()
        clients = []
        clients_lock = threading.Lock()

        def worker_client():
            current = getattr(thread_local, "client", None)
            if current is None:
                current = self._client_factory()
                thread_local.client = current
                with clients_lock:
                    clients.append(current)
            return current

        def process(pair) -> int:
            key, item = pair
            now_ts = self._clock().timestamp()
            with self._lock:
                if self._entry_fresh(self._entries.get(key), now_ts):
                    return 0
            try:
                entry = self._fetch_metadata(worker_client(), item)
            except Exception as exc:  # noqa: BLE001 - one bad page must not stop the queue
                entry = {"ok": False, "error": type(exc).__name__}
            entry["fetched_at"] = int(self._clock().timestamp())
            with self._lock:
                self._entries[key] = entry
                self._save_cache()
            if self._request_interval:
                time.sleep(min(self._request_interval, 0.15))
            return 1

        processed = 0
        try:
            with ThreadPoolExecutor(max_workers=min(self.ENRICH_WORKERS, len(pending))) as pool:
                for count in pool.map(process, pending):
                    processed += count
        finally:
            for client in clients:
                with contextlib.suppress(Exception):
                    client.close()
        return processed

    def _tmdb_get(self, client, path: str, params: dict | None = None) -> dict:
        return self._tmdb_request(client, self._tmdb_token, path, params)

    @staticmethod
    def _tmdb_request(client, token: str, path: str, params: dict | None = None) -> dict:
        query = dict(params or {})
        headers = {"Accept": "application/json"}
        if "." in token:
            headers["Authorization"] = f"Bearer {token}"
        else:
            query["api_key"] = token
        response = client.get(TMDB_API_BASE + path, params=query, headers=headers)
        response.raise_for_status()
        payload = response.json()
        return payload if isinstance(payload, dict) else {}

    def _probe_tmdb_token(self, token: str) -> str:
        client = self._client_factory()
        try:
            self._tmdb_request(client, token, "/3/configuration")
            return "valid"
        except httpx.HTTPStatusError as exc:
            return "invalid" if exc.response.status_code in (401, 403) else "unreachable"
        except Exception:
            return "unreachable"
        finally:
            with contextlib.suppress(Exception):
                client.close()

    def detail_metadata(self, item: dict) -> dict:
        if not self._tmdb_token:
            return {}
        client = self._client_factory()
        try:
            return self._tmdb_lookup(client, item, with_details=True)
        except Exception:
            return {}
        finally:
            with contextlib.suppress(Exception):
                client.close()

    def _tmdb_lookup(self, client, item: dict, with_details: bool = False) -> dict:
        if not self._tmdb_token:
            return {}
        source = str(item.get("source") or "")
        fmt = str(item.get("format") or "").lower()
        if source == "simkl":
            media_types = ["movie" if fmt == "movie" else "tv"]
        elif fmt == "movie":
            media_types = ["movie"]
        elif fmt == "tv":
            media_types = ["tv"]
        else:
            media_types = ["tv", "movie"]
        source_zh = str(item.get("title") or "").strip() if _has_cjk(item.get("title")) else ""
        queries = self._candidate_queries(item, source_zh)
        seen = set()
        for query in queries[:3]:
            key = _title_key(query)
            if not key or key in seen:
                continue
            seen.add(key)
            for media_type in media_types:
                best: dict = {}
                localized_rows: dict[str, list[dict]] = {}
                for language in ("zh-CN", "zh-TW", "zh-HK"):
                    try:
                        payload = self._tmdb_get(
                            client,
                            f"/3/search/{media_type}",
                            {
                                "query": query,
                                "language": language,
                                "include_adult": "false",
                            },
                        )
                    except Exception:
                        continue
                    rows = payload.get("results") if isinstance(payload.get("results"), list) else []
                    localized_rows[language] = rows
                    picked = self._pick_tmdb_result(rows, item, media_type)
                    if not picked:
                        # zh-CN 都找不到候选时，换繁体语言不会得到新的候选集。
                        if language == "zh-CN":
                            break
                        continue
                    for field, value in picked.items():
                        if value and not best.get(field):
                            best[field] = value
                    # 已拿到完整中文标题与简介时，不再请求繁体中文兜底。
                    if _has_cjk(best.get("title")) and _has_cjk(best.get("overview")):
                        break
                if (
                    localized_rows.get("zh-CN")
                    and not (_has_cjk(best.get("title")) and _has_cjk(best.get("overview")))
                ):
                    # 中文标题/原名与 TMDB 的本地化标题不一致时，用英文标题确认 TMDB ID，
                    # 再从已取得的中文搜索结果中取回同一条目的中文标题与简介。
                    try:
                        payload = self._tmdb_get(
                            client,
                            f"/3/search/{media_type}",
                            {
                                "query": query,
                                "language": "en-US",
                                "include_adult": "false",
                            },
                        )
                    except Exception:
                        payload = {}
                    rows = payload.get("results") if isinstance(payload.get("results"), list) else []
                    picked = self._pick_tmdb_result(rows, item, media_type)
                    target_id = picked.get("tmdb_id") if picked else None
                    if target_id:
                        for language in ("zh-CN", "zh-TW", "zh-HK"):
                            target_row = next(
                                (
                                    row
                                    for row in localized_rows.get(language, [])
                                    if isinstance(row, dict) and row.get("id") == target_id
                                ),
                                None,
                            )
                            if target_row is None:
                                continue
                            localized = self._tmdb_row_result(target_row, media_type)
                            for field, value in localized.items():
                                if value and (field in ("title", "overview") or not best.get(field)):
                                    best[field] = value
                if best:
                    if with_details:
                        details = self._tmdb_details(
                            client, best.get("tmdb_id"), best.get("tmdb_media_type") or media_type
                        )
                        for field, value in details.items():
                            if value and not best.get(field):
                                best[field] = value
                    return best
        return {}

    def _pick_tmdb_result(self, rows: list[dict], item: dict, media_type: str) -> dict:
        expected_titles = []
        for value in (
            item.get("title"),
            item.get("original_title"),
            item.get("english_title"),
            item.get("native_title"),
            *(item.get("search_titles") or []),
        ):
            value = str(value or "").strip()
            if value:
                expected_titles.append(value)
        expected_year = _year_from_value(item.get("year"))
        best = None
        best_score = 0
        for row in rows:
            localized_title = str(row.get("name" if media_type == "tv" else "title") or "").strip()
            original_title = str(row.get("original_name" if media_type == "tv" else "original_title") or "").strip()
            overview = _clean_text(row.get("overview") or "", limit=1600)
            row_keys = {
                key
                for key in (_title_key(localized_title), _title_key(original_title))
                if key
            }
            score = 0
            for expected in expected_titles:
                expected_key = _title_key(expected)
                if not expected_key:
                    continue
                if expected_key in row_keys:
                    score = max(score, 120)
                for row_key in row_keys:
                    if expected_key in row_key or row_key in expected_key:
                        if min(len(expected_key), len(row_key)) >= 3:
                            score = max(score, 70 if min(len(expected_key), len(row_key)) >= 5 else 45)
            release = row.get("first_air_date" if media_type == "tv" else "release_date")
            row_year = _year_from_value(release)
            if expected_year and row_year:
                difference = abs(expected_year - row_year)
                if media_type == "movie":
                    if difference == 0:
                        score += 45
                    elif difference <= 1:
                        score += 25
                    elif difference >= 3:
                        score -= 35
                else:
                    # Simkl/AniList may point at a later season while TMDB's
                    # first_air_date belongs to season one.
                    if difference == 0:
                        score += 30
                    elif difference <= 2:
                        score += 10
                    elif difference >= 8:
                        score -= 15
            if score >= 60 and score > best_score:
                best_score = score
                best = row
        if not best:
            return {}
        return self._tmdb_row_result(best, media_type)

    @staticmethod
    def _tmdb_row_result(best: dict, media_type: str) -> dict:
        genre_map = _TMDB_TV_GENRES if media_type == "tv" else _TMDB_MOVIE_GENRES
        genre_labels = []
        for value in best.get("genre_ids") or []:
            label = genre_map.get(int(value)) if isinstance(value, (int, float)) else None
            if label:
                genre_labels.append(label)
        localized_title = str(best.get("name" if media_type == "tv" else "title") or "").strip()
        original_title = str(best.get("original_name" if media_type == "tv" else "original_title") or "").strip()
        overview = _clean_text(best.get("overview") or "", limit=1600)
        result = {
            "tmdb_id": best.get("id"),
            "tmdb_media_type": media_type,
            "tmdb_url": f"https://www.themoviedb.org/{media_type}/{best.get('id')}",
            "tmdb_rating": round(float(best.get("vote_average") or 0), 1) or None,
            "tmdb_votes": int(best.get("vote_count") or 0) or None,
        }
        release_year = _year_from_value(
            best.get("first_air_date" if media_type == "tv" else "release_date")
        )
        if release_year:
            result["year"] = release_year
        if _has_cjk(localized_title):
            result["title"] = localized_title
        if _has_cjk(overview):
            result["overview"] = overview
        if genre_labels:
            result["genres"] = genre_labels
        if original_title:
            result["tmdb_original_title"] = original_title
        return result

    def _tmdb_details(self, client, tmdb_id, media_type: str) -> dict:
        if not tmdb_id or media_type not in ("movie", "tv"):
            return {}
        try:
            payload = self._tmdb_get(
                client,
                f"/3/{media_type}/{tmdb_id}",
                {"language": "zh-CN", "append_to_response": "credits"},
            )
        except Exception:
            return {}
        if not isinstance(payload, dict):
            return {}
        result: dict = {}
        year = _year_from_value(
            payload.get("first_air_date" if media_type == "tv" else "release_date")
        )
        if year:
            result["year"] = year
        runtime = payload.get("runtime")
        if not runtime and media_type == "tv":
            episodes_runtime = payload.get("episode_run_time") or []
            runtime = episodes_runtime[0] if episodes_runtime else None
        if runtime:
            result["duration_minutes"] = _minutes_value(runtime)
        if media_type == "tv" and payload.get("number_of_episodes"):
            result["episodes_total"] = int(payload.get("number_of_episodes") or 0)
        genres = [
            str(value.get("name") or "").strip()
            for value in payload.get("genres") or []
            if isinstance(value, dict) and str(value.get("name") or "").strip()
        ]
        if genres:
            result["genres"] = genres
        countries = [
            str(value.get("name") or "").strip()
            for value in payload.get("production_countries") or []
            if isinstance(value, dict) and str(value.get("name") or "").strip()
        ]
        if not countries:
            countries = [str(value).strip() for value in payload.get("origin_country") or [] if str(value).strip()]
        if countries:
            result["region"] = " / ".join(countries[:2])
        credits = payload.get("credits") or {}
        directors = [
            str(member.get("name") or "").strip()
            for member in credits.get("crew") or []
            if isinstance(member, dict)
            and str(member.get("job") or "").casefold() == "director"
            and str(member.get("name") or "").strip()
        ]
        if directors:
            result["directors"] = directors[:5]
        actors = [
            str(member.get("name") or "").strip()
            for member in credits.get("cast") or []
            if isinstance(member, dict) and str(member.get("name") or "").strip()
        ]
        if actors:
            result["actors"] = actors[:8]
        if _has_cjk(payload.get("title") or payload.get("name")):
            result["title"] = str(payload.get("title") or payload.get("name"))
        if _has_cjk(payload.get("overview")):
            result["overview"] = _clean_text(payload.get("overview"), limit=1600)
        return result

    def _fetch_metadata(self, client, item: dict) -> dict:
        source = str(item.get("source") or "")
        fmt = str(item.get("format") or "")
        expected_type = ""
        if source == "simkl":
            expected_type = "movie" if fmt.lower() == "movie" else "tv"
        elif source == "anilist":
            expected_type = "movie" if fmt.upper() == "MOVIE" else "tv" if fmt.upper() == "TV" else ""

        entry: dict = {"ok": False, "sources": []}
        zh_title = str(item.get("title") or "").strip() if _has_cjk(item.get("title")) else ""
        if source == "anilist" and not zh_title:
            mikan = self._mikan_lookup(client, item)
            if mikan:
                zh_title = mikan["title"]
                entry["title"] = zh_title
                entry["mikan_id"] = mikan["id"]
                entry["mikan_url"] = f"https://mikanime.tv/Home/Bangumi/{mikan['id']}"
                entry["sources"].append("mikan")

        if self._tmdb_token:
            tmdb = self._tmdb_lookup(client, item)
            if tmdb:
                # AniList's Mikan title is usually season-specific; keep it.
                # Simkl has no Chinese title of its own, so TMDB wins there.
                if tmdb.get("title") and (source != "anilist" or not zh_title):
                    entry["title"] = tmdb["title"]
                    zh_title = tmdb["title"]
                if tmdb.get("overview"):
                    entry["overview"] = tmdb["overview"]
                for field in (
                    "genres",
                    "year",
                    "region",
                    "directors",
                    "actors",
                    "episodes_total",
                    "duration_minutes",
                    "tmdb_id",
                    "tmdb_media_type",
                    "tmdb_url",
                    "tmdb_rating",
                    "tmdb_votes",
                    "tmdb_original_title",
                ):
                    if tmdb.get(field) and not entry.get(field):
                        entry[field] = tmdb[field]
                entry["sources"].append("tmdb")

        has_zh_title = bool(zh_title or _has_cjk(entry.get("title")) or _has_cjk(item.get("title")))
        if not (entry.get("overview") and has_zh_title):
            for query in self._douban_queries(item, zh_title):
                try:
                    rows = self._douban_suggest(client, query)
                except Exception:
                    rows = []
                ranked = self._rank_douban(rows, item, query)
                if not ranked:
                    ranked = self._douban_single_fallback(rows, item, expected_type)
                for candidate in ranked[:3]:
                    detail = self._douban_detail(client, candidate, expected_type)
                    if not detail:
                        continue
                    # Keep an already resolved title/overview (Mikan or TMDB),
                    # and only borrow the fields that are still missing.
                    if detail.get("title") and not entry.get("title"):
                        entry["title"] = detail["title"]
                    if detail.get("overview") and not entry.get("overview"):
                        entry["overview"] = detail["overview"]
                    for field in (
                        "genres",
                        "region",
                        "directors",
                        "actors",
                        "douban_rating",
                        "douban_id",
                        "douban_url",
                        "episodes_total",
                        "duration_minutes",
                    ):
                        if detail.get(field) and not entry.get(field):
                            entry[field] = detail[field]
                    entry["sources"].append("douban")
                    break
                if entry.get("douban_id"):
                    break
        entry["ok"] = bool(entry.get("overview"))
        entry["tmdb_attempted"] = bool(self._tmdb_token)
        entry["tmdb_locale_version"] = TMDB_LOCALE_VERSION if self._tmdb_token else 0
        return entry

    def _mikan_lookup(self, client, item: dict) -> dict | None:
        queries = []
        for value in (
            item.get("original_title"),
            item.get("native_title"),
            item.get("english_title"),
        ):
            value = str(value or "").strip()
            if value and value not in queries:
                queries.append(value)
        for query in queries[:3]:
            variants = []
            cleaned = _search_text(query)
            if cleaned:
                variants.append(cleaned)
            if query not in variants:
                variants.append(query)
            for search_query in variants:
                try:
                    response = client.get(MIKAN_SEARCH_URL, params={"searchStr": search_query})
                    response.raise_for_status()
                except Exception:
                    continue
                results = self._parse_mikan_results(response.text)
                if results:
                    return self._pick_mikan_result(item, results)
        return None

    @staticmethod
    def _parse_mikan_results(text: str) -> list[dict]:
        pattern = re.compile(r'<a[^>]+href="/Home/Bangumi/(\d+)"[^>]*>(.*?)</a>', re.S | re.I)
        results = []
        seen = set()
        for match in pattern.finditer(text):
            if match.group(1) in seen:
                continue
            title_match = re.search(
                r'<div[^>]*class="[^"]*an-text[^"]*"[^>]*title="([^"]+)"',
                match.group(2),
                re.I,
            )
            if not title_match:
                continue
            title = _clean_text(title_match.group(1))
            if title and _has_cjk(title):
                seen.add(match.group(1))
                results.append({"id": match.group(1), "title": title})
        return results

    @staticmethod
    def _parse_mikan_search(text: str) -> dict | None:
        results = FeaturedLocalizer._parse_mikan_results(text)
        return results[0] if results else None

    @staticmethod
    def _pick_mikan_result(item: dict, results: list[dict]) -> dict:
        source_titles = [
            item.get("original_title"),
            item.get("english_title"),
            item.get("native_title"),
            item.get("title"),
            *(item.get("search_titles") or []),
        ]
        source_season = next(
            (number for value in source_titles if (number := _season_number(value))),
            None,
        )
        best = results[0]
        best_score = -10**9
        for index, result in enumerate(results):
            score = max(0, 50 - index * 10)
            result_season = _season_number(result.get("title"))
            if source_season:
                if result_season == source_season:
                    score += 200
                elif result_season is None:
                    score -= 40
                else:
                    score -= 150
            elif result_season and result_season > 1:
                score -= 60
            elif result_season == 1:
                score -= 5
            if score > best_score:
                best = result
                best_score = score
        return best

    def _candidate_queries(self, item: dict, zh_title: str) -> list[str]:
        values = []
        if zh_title:
            values.append(zh_title)
        if str(item.get("source") or "") == "simkl":
            values.extend([item.get("original_title"), item.get("title")])
        else:
            values.extend(
                [
                    item.get("original_title"),
                    item.get("native_title"),
                    item.get("english_title"),
                    item.get("title"),
                ]
            )
            values.extend(item.get("search_titles") or [])
        result = []
        seen = set()
        for value in values:
            value = str(value or "").strip()
            key = _title_key(value)
            if value and key and key not in seen:
                seen.add(key)
                result.append(value)
        return result

    def _douban_queries(self, item: dict, zh_title: str) -> list[str]:
        values = list(self._candidate_queries(item, zh_title))
        extras = []
        for value in values:
            for separator in (" - ", " – ", " — "):
                if separator not in value:
                    continue
                head = value.split(separator, 1)[0].strip()
                if len(head) >= 3:
                    extras.append(head)
            match = re.match(r"(.+?)\s+(?:season|series)\s+\d+\b", value, re.I)
            if match:
                head = match.group(1).strip()
                if len(head) >= 3:
                    extras.append(head)
        result = []
        seen = set()
        for value in [*values, *extras]:
            text = str(value or "").strip()
            key = _title_key(text)
            if text and key and key not in seen:
                seen.add(key)
                result.append(text)
            if len(result) >= 8:
                break
        return result

    def _douban_suggest(self, client, query: str) -> list[dict]:
        now_ts = self._clock().timestamp()
        with self._lock:
            if now_ts < self._douban_backoff_until:
                return []
        response = client.get(DOUBAN_SUGGEST_URL, params={"q": query})
        response.raise_for_status()
        rows = response.json()
        result = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
        with self._lock:
            if result:
                self._douban_empty_streak = 0
            else:
                self._douban_empty_streak += 1
                if self._douban_empty_streak >= self.DOUBAN_EMPTY_LIMIT:
                    self._douban_backoff_until = now_ts + self.DOUBAN_BACKOFF
        return result

    def _rank_douban(self, rows: list[dict], item: dict, query: str = "") -> list[dict]:
        expected_titles = []
        for value in (
            item.get("title"),
            item.get("original_title"),
            item.get("english_title"),
            item.get("native_title"),
            *(item.get("search_titles") or []),
        ):
            value = str(value or "").strip()
            if value:
                expected_titles.append(value)
        if str(query or "").strip():
            expected_titles.append(str(query).strip())
        expected_year = _year_from_value(item.get("year"))
        scored = []
        for row in rows:
            if not re.fullmatch(r"\d{1,12}", str(row.get("id") or "")):
                continue
            sub_title = str(row.get("sub_title") or "")
            row_title = str(row.get("title") or "")
            row_keys = {key for key in (_title_key(sub_title), _title_key(row_title)) if key}
            score = 0
            for expected in expected_titles:
                expected_key = _title_key(expected)
                if not expected_key:
                    continue
                if expected_key in row_keys:
                    score = max(score, 120)
                for row_key in row_keys:
                    if expected_key in row_key or row_key in expected_key:
                        if min(len(expected_key), len(row_key)) >= 3:
                            score = max(score, 70 if min(len(expected_key), len(row_key)) >= 5 else 45)
            row_year = _year_from_value(row.get("year"))
            if expected_year and row_year:
                difference = abs(expected_year - row_year)
                if difference == 0:
                    score += 45
                elif difference <= 1:
                    score += 25
                elif difference >= 3:
                    score -= 25
            if score >= 60:
                scored.append((score, row))
        scored.sort(key=lambda value: value[0], reverse=True)
        return [row for _score, row in scored]

    @staticmethod
    def _douban_single_fallback(rows: list[dict], item: dict, expected_type: str) -> list[dict]:
        if len(rows) != 1:
            return []
        row = rows[0]
        if not re.fullmatch(r"\d{1,12}", str(row.get("id") or "")):
            return []
        if not _has_cjk(row.get("title")):
            return []
        if expected_type == "movie" and str(row.get("type") or "").strip().lower() not in ("movie", ""):
            return []
        expected_year = _year_from_value(item.get("year"))
        row_year = _year_from_value(row.get("year"))
        if expected_year and row_year and expected_year == row_year:
            return [row]
        return []

    def _douban_detail(self, client, candidate: dict, expected_type: str) -> dict | None:
        subject_id = str(candidate.get("id") or "")
        if not re.fullmatch(r"\d{1,12}", subject_id):
            return None
        subject = None
        try:
            response = client.get(DOUBAN_ABSTRACT_URL, params={"subject_id": subject_id})
            response.raise_for_status()
            payload = response.json()
            subject = payload.get("subject") if isinstance(payload, dict) else None
            if isinstance(subject, dict) and subject.get("r"):
                subject = None
        except Exception:
            subject = None
        subtype = str((subject or {}).get("subtype") or "")
        if expected_type == "movie" and subtype and subtype != "Movie":
            return None
        if expected_type == "tv" and subtype and subtype != "TV":
            return None

        mobile = {}
        try:
            response = client.get(
                DOUBAN_MOBILE_URL.format(subject_id=subject_id),
                headers={"User-Agent": MOBILE_BROWSER_UA, "Referer": "https://m.douban.com/"},
            )
            response.raise_for_status()
            mobile = self._parse_douban_mobile(response.text)
        except Exception:
            mobile = {}

        title = str(candidate.get("title") or mobile.get("title") or "").strip()
        overview = str(mobile.get("overview") or "").strip()
        rexxar = {}
        if not overview:
            rexxar = self._douban_rexxar(client, subject_id)
            title = title or str(rexxar.get("title") or "").strip()
            overview = str(rexxar.get("intro") or "").strip()
        if not title and not overview:
            return None
        result = {
            "title": title,
            "overview": overview,
            "douban_id": subject_id,
            "douban_url": f"https://movie.douban.com/subject/{subject_id}/",
        }
        if subject:
            result["genres"] = [str(value) for value in (subject.get("types") or []) if str(value).strip()]
            result["region"] = str(subject.get("region") or "")
            result["directors"] = [str(value) for value in (subject.get("directors") or [])[:5]]
            result["actors"] = [str(value) for value in (subject.get("actors") or [])[:8]]
            rating = str(subject.get("rate") or "").strip()
            result["douban_rating"] = rating or None
            result["episodes_total"] = int(subject.get("episodes_count") or 0) or None
            result["duration_minutes"] = _minutes_value(subject.get("duration"))
        elif rexxar:
            if rexxar.get("genres"):
                result["genres"] = list(rexxar["genres"])
            if rexxar.get("countries"):
                result["region"] = str(rexxar["countries"][0])
            if rexxar.get("directors"):
                result["directors"] = list(rexxar["directors"])
            if rexxar.get("actors"):
                result["actors"] = list(rexxar["actors"])
            if rexxar.get("rating"):
                result["douban_rating"] = str(rexxar["rating"])
            if rexxar.get("episodes_total"):
                result["episodes_total"] = rexxar["episodes_total"]
            duration = next((value for value in rexxar.get("durations") or [] if value), "")
            if duration:
                result["duration_minutes"] = _minutes_value(duration)
        return result

    @staticmethod
    def _douban_rexxar(client, subject_id: str) -> dict:
        try:
            response = client.get(
                DOUBAN_REXXAR_URL.format(subject_id=subject_id),
                headers={
                    "User-Agent": MOBILE_BROWSER_UA,
                    "Accept": "application/json",
                    "Referer": "https://m.douban.com/",
                },
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return {}
        if not isinstance(payload, dict):
            return {}
        directors = [
            str(item.get("name") or "").strip()
            for item in payload.get("directors") or []
            if isinstance(item, dict) and str(item.get("name") or "").strip()
        ]
        actors = [
            str(item.get("name") or "").strip()
            for item in payload.get("actors") or []
            if isinstance(item, dict) and str(item.get("name") or "").strip()
        ]
        duration_values = []
        for item in payload.get("durations") or []:
            value = str(item or "").strip()
            if value:
                duration_values.append(value)
        try:
            episodes_total = int(payload.get("episodes_count") or 0) or None
        except (TypeError, ValueError):
            episodes_total = None
        rating_payload = payload.get("rating") if isinstance(payload.get("rating"), dict) else {}
        rating = rating_payload.get("value")
        return {
            "title": str(payload.get("title") or "").strip(),
            "intro": _clean_text(payload.get("intro") or "", limit=1600),
            "genres": [str(value) for value in (payload.get("genres") or []) if str(value).strip()],
            "countries": [str(value) for value in (payload.get("countries") or []) if str(value).strip()],
            "directors": directors[:5],
            "actors": actors[:8],
            "rating": rating,
            "episodes_total": episodes_total,
            "durations": duration_values,
        }

    @staticmethod
    def _parse_douban_mobile(text: str) -> dict:
        overview = ""
        section = re.search(
            r'<section[^>]*class="[^"]*subject-intro[^"]*"[^>]*>(.*?)</section>',
            text,
            re.S | re.I,
        )
        if section:
            body = re.search(
                r'<div[^>]*class="[^"]*bd[^"]*"[^>]*>(.*?)</div>',
                section.group(1),
                re.S | re.I,
            )
            if body:
                overview = _clean_text(body.group(1), limit=0)
        if not overview:
            meta = re.search(
                r'<meta[^>]+name="description"[^>]+content="([^"]*)"',
                text,
                re.I,
            )
            if meta:
                overview = _clean_text(meta.group(1))
                overview = re.sub(r"^[^：:]{1,80}简介[：:]\s*", "", overview).strip()
        title = ""
        heading = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', text, re.I)
        if heading:
            title = _clean_text(heading.group(1))
            title = re.sub(r"\s+-\s+(电影|电视剧|综艺|纪录片|动画).*$", "", title).strip()
        return {"overview": overview, "title": title}


class FeaturedHub:
    """Merge the two reachable public sources into one daily category feed."""

    def __init__(
        self,
        store,
        clock=None,
        anilist=None,
        simkl=None,
        douban=None,
        localizer=None,
        auto_enrich=True,
    ):
        self._clock = clock or _now_shanghai
        self.anilist = anilist or AniListFeatured(store, clock=self._clock)
        self.simkl = simkl or SimklFeatured(store, clock=self._clock)
        self.douban = douban or DoubanFeatured(store, clock=self._clock)
        self.localizer = localizer if localizer is not None else FeaturedLocalizer(store, clock=self._clock)
        self.auto_enrich = bool(auto_enrich)
        self._douban_refresh_lock = threading.Lock()

    def _refresh_douban_bg(self):
        if not self._douban_refresh_lock.acquire(blocking=False):
            return
        try:
            with contextlib.suppress(Exception):
                self.douban.get_payload()
        finally:
            self._douban_refresh_lock.release()

    def refresh_if_due(self):
        for source in (self.anilist, self.simkl):
            with contextlib.suppress(Exception):
                source.refresh_if_due()
        threading.Thread(
            target=self._refresh_douban_bg,
            daemon=True,
            name="x-cue-douban-featured",
        ).start()
        if self.auto_enrich:
            with contextlib.suppress(Exception):
                self.get_payload(include_douban=False)

    def localization_action(self, mode: str = "failed") -> dict:
        """Clear failed/stale localization entries and immediately re-queue them."""
        target = "pending" if mode == "pending" else "failed"
        cleared = self.localizer.reset_entries(target)
        payload = self.get_payload()
        return {
            "ok": True,
            "mode": target,
            "cleared": cleared,
            "localization": payload.get("localization") or {},
        }

    def get_payload(self, force: bool = False, group: str | None = None, include_douban: bool | None = None):
        anilist = self.anilist.get_payload(force=force)
        simkl = self.simkl.get_payload(force=force)
        if include_douban is None:
            include_douban = group is None or group in ("douban", "douban_annual")
        douban = (
            self.douban.get_payload(force=force)
            if include_douban
            else {"categories": [], "date": "", "updated_at": 0, "stale": False, "error": ""}
        )
        source_categories = (
            list(anilist.get("categories") or [])
            + list(simkl.get("categories") or [])
            + list(douban.get("categories") or [])
        )
        if self.auto_enrich:
            with contextlib.suppress(Exception):
                self.localizer.start_background(
                    [
                        item
                        for category in source_categories
                        for item in (category.get("items") or [])
                    ]
                )
        selected_categories = [
            category
            for category in source_categories
            if not group or category.get("group") == group
        ]
        categories = []
        for category in selected_categories:
            localized = dict(category)
            localized["items"] = self.localizer.apply(category.get("items") or [])
            categories.append(localized)
        order = {name: index for index, name in enumerate(FEATURED_CATEGORY_ORDER)}
        categories.sort(key=lambda category: order.get(category.get("id"), len(order)))
        errors = [value for value in (anilist.get("error"), simkl.get("error"), douban.get("error")) if value]
        dates = [value for value in (anilist.get("date"), simkl.get("date"), douban.get("date")) if value]
        payload = {
            "source": "anilist+simkl+douban",
            "categories": categories,
            "groups": [dict(group) for group in FEATURED_GROUPS],
            "date": max(dates) if dates else "",
            "today": self._clock().date().isoformat(),
            "updated_at": max(
                int(anilist.get("updated_at") or 0),
                int(simkl.get("updated_at") or 0),
                int(douban.get("updated_at") or 0),
            ),
            "stale": bool(anilist.get("stale") or simkl.get("stale") or douban.get("stale")),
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
                "douban": {
                    "name": "豆瓣",
                    "date": douban.get("date") or "",
                    "updated_at": douban.get("updated_at") or 0,
                    "stale": bool(douban.get("stale")),
                    "error": douban.get("error") or "",
                },
            },
        }
        with contextlib.suppress(Exception):
            payload["localization"] = self.localizer.status(
                [item for category in categories for item in (category.get("items") or [])]
            )
        return payload
