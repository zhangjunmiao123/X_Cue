from __future__ import annotations

import base64
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from cinebridge import app as app_mod
from cinebridge.app import create_app
from cinebridge.core import Store
from cinebridge.featured import (
    ANILIST_GENRES,
    FEATURED_LIMIT,
    FEATURED_TOP_LIMIT,
    AniListFeatured,
    FeaturedHub,
    SIMKL_MOVIE_GENRES,
    SIMKL_TV_GENRES,
    SimklFeatured,
    _genre_category_id,
    _simkl_image_url,
    anilist_image_rel,
    valid_anilist_image_rel,
    valid_simkl_image_token,
)


SH = ZoneInfo("Asia/Shanghai")


class Clock:
    def __init__(self, value):
        self.value = value

    def __call__(self):
        return self.value


def _media(
    media_id,
    romaji,
    *,
    english="",
    native="",
    synonyms=None,
    score=80,
    popularity=50000,
    fmt="TV",
    description="<p>A <b>test</b> overview.</p>",
    adult=False,
):
    return {
        "id": media_id,
        "title": {"romaji": romaji, "english": english, "native": native or romaji},
        "synonyms": synonyms or [],
        "description": description,
        "startDate": {"year": 2026, "month": 10, "day": 1},
        "season": "FALL",
        "seasonYear": 2026,
        "format": fmt,
        "episodes": 12,
        "status": "RELEASING",
        "averageScore": score,
        "popularity": popularity,
        "genres": ["Action", "Fantasy"],
        "isAdult": adult,
        "coverImage": {
            "extraLarge": f"https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx{media_id}-abc.jpg"
        },
        "bannerImage": f"https://s4.anilist.co/file/anilistcdn/media/anime/banner/{media_id}-abc.jpg",
        "siteUrl": f"https://anilist.co/anime/{media_id}",
        "nextAiringEpisode": {"episode": 4, "airingAt": 1_800_000_000},
    }


def test_anilist_categories_genres_and_cache(tmp_path):
    clock = Clock(datetime(2026, 12, 30, 7, 0, tzinfo=SH))
    queries = []

    def handler(request: httpx.Request) -> httpx.Response:
        query = json.loads(request.content.decode("utf-8"))["query"]
        queries.append(query)
        if "airingSchedules" in query:
            now_ts = int(clock().timestamp())
            schedules = [
                {
                    "airingAt": now_ts + 3600,
                    "episode": 3,
                    "media": _media(1, "Scheduled A", synonyms=["排期甲"]),
                },
                {
                    "airingAt": now_ts + 7200,
                    "episode": 4,
                    "media": _media(1, "Scheduled A", synonyms=["排期甲"]),
                },
                {
                    "airingAt": now_ts + 2 * 86400,
                    "episode": 7,
                    "media": _media(2, "Scheduled B", synonyms=["排期乙"]),
                },
                {
                    "airingAt": now_ts + 10 * 86400,
                    "episode": 1,
                    "media": _media(3, "Too Far", synonyms=["排期丙"]),
                },
                {
                    "airingAt": now_ts + 3 * 3600,
                    "episode": 2,
                    "media": _media(4, "Adult Entry", adult=True),
                },
            ]
            return httpx.Response(200, json={"data": {"Page": {"airingSchedules": schedules}}})
        if "season:" in query:
            rows = [
                _media(
                    20,
                    "Kimetsu no Yaiba",
                    english="Demon Slayer",
                    synonyms=["鬼滅の刃-兄妹の絆-", "鬼灭之刃"],
                    score=82,
                    popularity=90000,
                )
            ]
        elif "SCORE_DESC" in query:
            rows = [
                _media(10, "Score High", english="English Score", synonyms=["高分作品"], score=92, popularity=50000),
                _media(11, "Too Obscure", score=95, popularity=100),
                _media(12, "Music Video", score=99, popularity=60000, fmt="MUSIC"),
            ]
        elif "format: MOVIE" in query:
            rows = [_media(30, "Anime Film", synonyms=["动画电影"], fmt="MOVIE")]
        elif "genre:" in query:
            rows = [_media(40, "Genre Pick", synonyms=["类型作品"])]
        else:
            rows = [_media(50, "Trending Pick", synonyms=["趋势作品"])]
        return httpx.Response(200, json={"data": {"Page": {"media": rows}}})

    source = AniListFeatured(
        Store(tmp_path),
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
        clock=clock,
    )
    payload = source.get_payload()

    assert payload["source"] == "anilist"
    assert payload["stale"] is False
    assert payload["error"] == ""
    assert [category["id"] for category in payload["categories"]] == [
        "anime_trending",
        "anime_season",
        "anime_top",
        *[_genre_category_id("anime", name) for name in ANILIST_GENRES],
    ]

    season = payload["categories"][1]["items"][0]
    assert season["title"] == "鬼灭之刃"
    assert season["original_title"] == "Kimetsu no Yaiba"
    assert season["search_query"] == "Demon Slayer"
    assert season["poster"] == "/api/featured/image/anilist/cover/large/bx20-abc.jpg"
    assert season["overview"] == "A test overview."

    top_items = payload["categories"][2]["items"]
    assert [item["title"] for item in top_items] == ["高分作品"]
    assert [item["title"] for item in payload["categories"][3]["items"]] == ["类型作品"]
    assert any("season: FALL, seasonYear: 2026" in query for query in queries)
    assert not any("airingSchedules" in query for query in queries)

    calls = len(queries)
    source.get_payload()
    assert len(queries) == calls

    clock.value = clock.value + timedelta(days=1)
    source.get_payload()
    assert len(queries) > calls


def test_anilist_keeps_stale_cache_and_backs_off_on_failure(tmp_path):
    clock = Clock(datetime(2026, 12, 30, 7, 0, tzinfo=SH))
    failing = {"value": False}
    calls = {"value": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["value"] += 1
        if failing["value"]:
            raise httpx.ConnectError("offline", request=request)
        query = json.loads(request.content.decode("utf-8"))["query"]
        if "airingSchedules" in query:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "Page": {
                            "airingSchedules": [
                                {
                                    "airingAt": int(clock().timestamp()) + 3600,
                                    "episode": 2,
                                    "media": _media(1, "Cached Show"),
                                }
                            ]
                        }
                    }
                },
            )
        return httpx.Response(
            200,
            json={"data": {"Page": {"media": [_media(1, "Cached Show", synonyms=["缓存作品"])]}}},
        )

    source = AniListFeatured(
        Store(tmp_path),
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
        clock=clock,
    )
    first = source.get_payload()
    assert first["categories"][0]["items"][0]["title"] == "缓存作品"
    clock.value = clock.value + timedelta(days=1)
    failing["value"] = True
    stale = source.get_payload()
    assert stale["stale"] is True
    assert stale["categories"] == first["categories"]
    assert "暂时无法更新" in stale["error"]
    after_failure = calls["value"]

    source.get_payload()
    assert calls["value"] == after_failure


def test_simkl_movie_tv_fixed_top_and_genre_categories(tmp_path):
    clock = Clock(datetime(2026, 12, 30, 7, 0, tzinfo=SH))
    requested_paths = []

    def media_row(media_id, title, rating, votes, kind):
        return {
            "title": title,
            "url": f"/{kind}/{media_id}/{title.lower().replace(' ', '-')}",
            "poster": f"11/{title.lower().replace(' ', '')}",
            "fanart": f"22/{title.lower().replace(' ', '')}",
            "ids": {"simkl_id": media_id},
            "release_date": "12/16/2026",
            "overview": f"<p>{title} overview</p>",
            "ratings": {"imdb": {"rating": rating, "votes": votes}},
        }

    movies = [
        media_row(1, "Film One", 8.5, 1000, "movies"),
        media_row(2, "Film Low Votes", 9.3, 100, "movies"),
        media_row(3, "Film Three", 7.0, 2000, "movies"),
    ]
    series = [
        media_row(4, "Show One", 8.8, 5000, "tv"),
        media_row(5, "Show Two", 7.4, 3000, "tv"),
    ]

    def site_card(kind, index):
        namespace = "movies" if kind == "movie" else "tv"
        return f"""
          <table border="0" cellspacing="0" cellpadding="0" class="rightPostersContainer" id="c{index}">
            <tr><td><div class="SimklTVPosterImgLarge">
              <div class="SimklTVPosterImage">
                <a href="/{namespace}/{index}/site-{index}">
                  <img src="//simkl.in/posters/11/abc{index}_m.jpg" alt="Site {index}" />
                </a>
              </div>
              <div class="SimklTVPosterAltText">Site {index}</div>
            </div></td></tr>
            <tr><td><div class="SimklTVPosterRatings">
              <span>Vote</span> <span class="">{8 + (index % 10) / 10:.1f}</span>
            </div></td></tr>
          </table>"""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.simkl.com" and request.url.path.startswith("/movies/trending"):
            return httpx.Response(200, json=movies)
        if request.url.host == "api.simkl.com" and request.url.path.startswith("/tv/trending"):
            return httpx.Response(200, json=series)
        if request.url.host == "simkl.com":
            requested_paths.append(request.url.path)
            kind = "tv" if request.url.path.startswith("/tv/") else "movie"
            return httpx.Response(
                200,
                text="<html><body>" + "".join(site_card(kind, index) for index in range(1, 21)) + "</body></html>",
            )
        return httpx.Response(404, json={})

    source = SimklFeatured(
        Store(tmp_path),
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
        clock=clock,
    )
    payload = source.get_payload()
    assert [category["id"] for category in payload["categories"]] == [
        "movie_trending",
        "movie_anticipated",
        "movie_top",
        *[_genre_category_id("movie", slug) for slug, _ in SIMKL_MOVIE_GENRES],
        "tv_trending",
        "tv_popular",
        "tv_top",
        *[_genre_category_id("tv", slug) for slug, _ in SIMKL_TV_GENRES],
    ]
    assert "/movies/all/popular-today/" in requested_paths
    assert "/movies/new/most-anticipated/" in requested_paths
    assert "/movies/all/top-rated/all-years/" in requested_paths
    assert "/tv/all/popular-today/" in requested_paths
    assert "/tv/all/this-year/" in requested_paths
    assert "/movies/action/" in requested_paths
    first = payload["categories"][0]["items"][0]
    assert first["title"] == "Site 1"
    assert first["search_query"] == "Site 1"
    assert first["poster"].startswith("/api/featured/image/simkl/poster/11/abc1")
    assert first["overview"] == ""
    assert first["rating"] == 8.1
    site_item = payload["categories"][2]["items"][0]
    assert site_item["title"] == "Site 1"
    assert site_item["search_query"] == "Site 1"
    assert site_item["overview"] == ""
    assert site_item["poster"].startswith("/api/featured/image/simkl/poster/11/abc1")


class StaticSource:
    def __init__(self, source_id, categories, *, stale=False):
        self.source_id = source_id
        self.categories = categories
        self.stale = stale
        self.refreshed = False
        self.force_calls = []

    def get_payload(self, force=False, group=None):
        self.force_calls.append(force)
        return {
            "source": self.source_id,
            "categories": self.categories,
            "date": "2026-12-30",
            "today": "2026-12-30",
            "updated_at": 123,
            "stale": self.stale,
            "error": "",
        }

    def refresh_if_due(self):
        self.refreshed = True


def test_featured_hub_merges_sources_in_display_order(tmp_path):
    anilist = StaticSource("anilist", [{"id": "anime_season"}, {"id": "anime_trending"}])
    simkl = StaticSource("simkl", [{"id": "tv_trending"}, {"id": "movie_trending"}])
    hub = FeaturedHub(
        Store(tmp_path),
        clock=Clock(datetime(2026, 12, 30, 7, 0, tzinfo=SH)),
        anilist=anilist,
        simkl=simkl,
        douban=StaticSource("douban", []),
        auto_enrich=False,
    )
    payload = hub.get_payload()
    assert [category["id"] for category in payload["categories"]] == [
        "movie_trending",
        "tv_trending",
        "anime_trending",
        "anime_season",
    ]
    assert [group["name"] for group in payload["groups"]] == [
        "电影推荐",
        "剧集推荐",
        "动画推荐",
        "豆瓣推荐",
        "2026年度豆瓣电影榜单",
        "Mikan追番",
    ]
    assert payload["sources"]["anilist"]["name"] == "AniList"
    assert payload["sources"]["simkl"]["name"] == "Simkl"
    hub.refresh_if_due()
    assert anilist.refreshed and simkl.refreshed


def test_featured_api_and_local_image_cache(tmp_path, monkeypatch):
    app = create_app(tmp_path, worker=False, use_default_source=False)
    client = TestClient(app)

    fake_featured = StaticSource(
        "anilist",
        [{"id": "anime_season", "name": "当季新番", "items": []}],
    )
    app.state.engine.featured = fake_featured
    response = client.get("/api/cue/featured")
    assert response.status_code == 200
    assert response.json()["categories"][0]["id"] == "anime_season"
    forced = client.get("/api/cue/featured?force=1")
    assert forced.status_code == 200
    assert fake_featured.force_calls[-1] is True

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    calls = {"anilist": 0, "simkl": 0}

    def fake_anilist(rel, limit=8 * 1024 * 1024):
        calls["anilist"] += 1
        return png

    def fake_simkl(kind, token, limit=8 * 1024 * 1024):
        calls["simkl"] += 1
        return png

    monkeypatch.setattr(app_mod, "fetch_anilist_image", fake_anilist)
    monkeypatch.setattr(app_mod, "fetch_simkl_image", fake_simkl)

    first = client.get("/api/featured/image/anilist/cover/large/bx1-abc.jpg")
    assert first.status_code == 200
    assert first.headers["content-type"].startswith("image/png")
    second = client.get("/api/featured/image/anilist/cover/large/bx1-abc.jpg")
    assert second.status_code == 200
    assert calls["anilist"] == 1

    simkl = client.get("/api/featured/image/simkl/poster/21/abc")
    assert simkl.status_code == 200
    assert calls["simkl"] == 1
    assert client.get("/api/featured/image/anilist/evil/x.jpg").status_code == 404
    assert client.get("/api/featured/image/simkl/other/21/abc").status_code == 404


def test_featured_client_image_helpers_validate_hosts():
    assert valid_anilist_image_rel("cover/large/bx1-abc.jpg")
    assert valid_anilist_image_rel("banner/1-abc.jpg")
    assert not valid_anilist_image_rel("../cover.jpg")
    assert valid_simkl_image_token("21/210233471139faa798")
    assert not valid_simkl_image_token("../21/a")
    assert _simkl_image_url("poster", "21/abc") == "https://simkl.in/posters/21/abc_m.jpg"
    assert _simkl_image_url("fanart", "21/abc") == "https://simkl.in/fanart/21/abc_m.jpg"
    with pytest.raises(ValueError):
        _simkl_image_url("poster", "../21/a")
    assert (
        anilist_image_rel(
            "https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx1-abc.jpg"
        )
        == "cover/large/bx1-abc.jpg"
    )
    assert anilist_image_rel("https://example.com/cover/large/bx1-abc.jpg") == ""


def test_frontend_contains_featured_and_mikan_surfaces():
    root = Path(__file__).resolve().parents[1]
    js = (root / "cinebridge" / "static" / "app.js").read_text(encoding="utf-8")
    css = (root / "cinebridge" / "static" / "style.css").read_text(encoding="utf-8")
    html = (root / "cinebridge" / "static" / "index.html").read_text(encoding="utf-8")
    for marker in (
        'action === "featured-category"',
        'action === "featured-group"',
        "renderFeaturedMainTabsHtml",
        "data-main-group",
        "renderMikanBrowseHtml",
        "mikan-follow",
        "mikan-browse",
        "mikan-season-select",
        "downloadDialog",
        "confirm-download",
        "renderDownloadConfirmDialog",
        "settings-tmdb-form",
        "settings-tmdb-token",
        "/api/cue/tmdb-token",
        "clear-tmdb-token",
        "topbar-main-tabs",
        "featured-genre-select",
        "switchFeaturedCategory",
        "openSettingsDialogFromOverlay",
        "confirm-mikan-follow-only",
        "/api/mikan/bangumi/",
        "mikan-subgroup-select",
        "state.searchTarget",
        'action === "focus-featured"',
        "renderFeaturedBoardHtml",
        "featured-synopsis",
        "renderMikanDrawerHtml",
        'id="mikan-add-form"',
        "mikan-global-auto",
        '/api/cue/featured',
    ):
        assert marker in js
    for marker in (
        ".featured-layout",
        ".featured-board",
        ".featured-backdrop",
        ".mikan-card",
        ".featured-main-tabs",
        ".featured-group-glow",
        ".mikan-browse",
        ".download-confirm-dialog",
        "--synopsis-lines",
        ".featured-synopsis-wrap",
        ".topbar-main-tabs-wrap",
        ".featured-genre-select",
        ".download-subgroup-select",
    ):
        assert marker in css
    assert 'id="open-mikan-btn"' in html
    assert 'id="mikan-count"' in html
    assert "电影精选" not in js
    assert "FEATURED_FILMS" not in js
    assert "featured-empty" in css
    assert "items.slice(0, 10)" not in js
    assert "Mikan 追番 →" not in js
    assert "open-featured-detail" in js
    assert "featured-detail-dialog" in html
    assert 'id="featured-detail-dialog"' in html
    assert 'id="download-dialog"' in html
    assert "overflow-y: auto" in css
    assert "nth-child(n + 7)" not in css


def test_featured_top_boards_use_100_and_genres_50(tmp_path):
    clock = Clock(datetime(2026, 12, 30, 7, 0, tzinfo=SH))
    per_pages = []

    def anilist_handler(request: httpx.Request) -> httpx.Response:
        query = json.loads(request.content.decode("utf-8"))["query"]
        match = re.search(r"perPage: (\d+)", query)
        per_pages.append(int(match.group(1)))
        page = int(re.search(r"Page\(page: (\d+)", query).group(1))
        start = 1000 + (page - 1) * 50
        rows = [_media(start + index, f"Show {start + index}") for index in range(50)]
        return httpx.Response(200, json={"data": {"Page": {"media": rows}}})

    anilist = AniListFeatured(
        Store(tmp_path / "anilist"),
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(anilist_handler)),
        clock=clock,
    )
    payload = anilist.get_payload()
    assert len(payload["categories"]) == 3 + len(ANILIST_GENRES)
    assert FEATURED_TOP_LIMIT == 100
    assert all(len(category["items"]) == FEATURED_TOP_LIMIT for category in payload["categories"][:3])
    assert all(len(category["items"]) == FEATURED_LIMIT for category in payload["categories"][3:])
    assert all(value == FEATURED_LIMIT for value in per_pages)
    assert all(
        f"TOP {FEATURED_TOP_LIMIT}" in category["board_title"] for category in payload["categories"][:3]
    )
    assert all(
        f"TOP {FEATURED_LIMIT}" in category["board_title"] for category in payload["categories"][3:]
    )

    cards = "".join(
        f"""
        <table class="rightPostersContainer" id="c{index}">
          <tr><td><div class="SimklTVPosterImage">
            <a href="/movies/{index}/site-{index}">
              <img src="//simkl.in/posters/11/abc{index}_m.jpg" alt="Site {index}" />
            </a>
          </div><div class="SimklTVPosterAltText">Site {index}</div></td></tr>
        </table>"""
        for index in range(1, 121)
    )
    client = httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text=cards))
    )
    items = SimklFeatured._fetch_simkl_site_items(client, "/movies/new/new/", "movie")
    assert len(items) == FEATURED_LIMIT
    top_items = SimklFeatured._fetch_simkl_site_items(
        client, "/movies/new/most-anticipated/", "movie", limit=FEATURED_TOP_LIMIT
    )
    assert len(top_items) == FEATURED_TOP_LIMIT
