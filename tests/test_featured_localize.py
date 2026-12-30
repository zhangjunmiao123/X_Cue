from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from cinebridge.app import create_app
from cinebridge.core import Store
from cinebridge.featured import (
    FeaturedHub,
    FeaturedLocalizer,
    TMDB_TOKEN_SETTING,
    _media_item,
    _minutes_value,
    _season_number,
    _title_key,
)


SH = ZoneInfo("Asia/Shanghai")


class Clock:
    def __init__(self, value):
        self.value = value

    def __call__(self):
        return self.value


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def _simkl_item():
    return {
        "id": 1,
        "source": "simkl",
        "format": "movie",
        "title": "Dune: Part Three",
        "original_title": "Dune: Part Three",
        "english_title": "Dune: Part Three",
        "native_title": "",
        "search_titles": ["Dune: Part Three"],
        "year": 2026,
        "overview": "An English overview.",
        "overview_lang": "en",
        "genres": [],
        "genre_labels": [],
    }


def test_localizer_prefers_tmdb_chinese_metadata(tmp_path):
    requests = []
    clock = Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH))

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.url.host == "api.tmdb.org"
        assert request.url.path == "/3/search/movie"
        assert request.headers["authorization"] == "Bearer eyJtest.token.value"
        assert request.url.params["language"] == "zh-CN"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": 693134,
                        "title": "沙丘3",
                        "original_title": "Dune: Part Three",
                        "overview": "保罗·厄崔迪面对统治带来的代价。",
                        "release_date": "2026-12-18",
                        "genre_ids": [18, 878],
                        "vote_average": 7.8,
                        "vote_count": 1234,
                    }
                ]
            },
        )

    store = Store(tmp_path)
    localizer = FeaturedLocalizer(
        store,
        client_factory=lambda: _client(handler),
        clock=clock,
        request_interval=0.0,
        tmdb_token="eyJtest.token.value",
    )
    item = _simkl_item()
    assert localizer.enrich_many([item]) == 1
    assert len([request for request in requests if request.url.path == "/3/search/movie"]) == 1

    localized = localizer.apply([item])[0]
    assert localized["title"] == "沙丘3"
    assert localized["overview"] == "保罗·厄崔迪面对统治带来的代价。"
    assert localized["overview_lang"] == "zh"
    assert localized["tmdb_rating"] == 7.8
    assert localized["tmdb_votes"] == 1234
    assert localized["tmdb_url"] == "https://www.themoviedb.org/movie/693134"
    assert localized["localization_sources"] == ["tmdb"]
    assert localizer.status([item])["zh_overviews"] == 1

    # A second localizer on the same store reuses the cache and never calls TMDB.
    second = FeaturedLocalizer(
        store,
        client_factory=lambda: (_ for _ in ()).throw(AssertionError("cache miss")),
        clock=clock,
        request_interval=0.0,
        tmdb_token="eyJtest.token.value",
    )
    assert second.enrich_many([item]) == 0
    assert second.apply([item])[0]["title"] == "沙丘3"


def test_localizer_reads_tmdb_token_from_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("TMDB_READ_ACCESS_TOKEN", "env-token")
    localizer = FeaturedLocalizer(
        Store(tmp_path),
        clock=Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH)),
        tmdb_token=None,
    )
    assert localizer._tmdb_token == "env-token"
    assert localizer.status([])["tmdb_configured"] is True


def test_localizer_falls_back_to_douban_when_tmdb_is_not_configured(tmp_path):
    seen = []
    clock = Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH))

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.url.path))
        if request.url.host == "movie.douban.com" and request.url.path == "/j/subject_suggest":
            assert request.url.params["q"] == "Dune: Part Three"
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "36787273",
                        "title": "沙丘3",
                        "sub_title": "Dune: Part Three",
                        "year": "2026",
                    }
                ],
            )
        if request.url.host == "movie.douban.com" and request.url.path == "/j/subject_abstract":
            return httpx.Response(
                200,
                json={
                    "r": 0,
                    "subject": {
                        "subtype": "Movie",
                        "types": ["科幻", "冒险"],
                        "region": "美国",
                        "directors": ["丹尼斯·维伦纽瓦"],
                        "actors": ["提莫西·查拉梅"],
                        "rate": "8.6",
                        "episodes_count": "",
                        "duration": "150分钟",
                    },
                },
            )
        if request.url.host == "m.douban.com" and request.url.path == "/movie/subject/36787273/":
            return httpx.Response(
                200,
                text=(
                    '<html><head><meta property="og:title" content="沙丘3 - 电影" /></head>'
                    '<body><section class="subject-intro"><h2>剧情简介</h2><div class="bd">'
                    "<p>保罗面对新的危机。<br/>第二段。</p></div></section></body></html>"
                ),
            )
        raise AssertionError(f"unexpected request: {request.url}")

    localizer = FeaturedLocalizer(
        Store(tmp_path),
        client_factory=lambda: _client(handler),
        clock=clock,
        request_interval=0.0,
        tmdb_token="",
    )
    item = _simkl_item()
    assert localizer.enrich_many([item]) == 1
    localized = localizer.apply([item])[0]
    assert localized["title"] == "沙丘3"
    assert localized["overview"] == "保罗面对新的危机。 第二段。"
    assert localized["douban_rating"] == "8.6"
    assert localized["genre_labels"] == ["科幻", "冒险"]
    assert localized["localization_sources"] == ["douban"]
    assert ("m.douban.com", "/movie/subject/36787273/") in seen


def test_localizer_uses_mikan_title_before_douban_overview(tmp_path):
    clock = Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "mikanime.tv":
            assert request.url.params["searchStr"] == "Seitokai ni mo Ana wa Aru"
            return httpx.Response(
                200,
                text=(
                    '<ul class="list-inline an-ul"><li><a href="/Home/Bangumi/4064">'
                    '<div class="an-info"><div class="an-info-group">'
                    '<div class="an-text" title="&#x5B66;&#x751F;&#x4F1A;&#x4E5F;&#x6709;&#x6D1E;&#xFF01;">'
                    "学生会也有洞！</div></div></div></a></li></ul>"
                ),
            )
        if request.url.host == "movie.douban.com" and request.url.path == "/j/subject_suggest":
            assert request.url.params["q"] == "学生会也有洞！"
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "37193332",
                        "title": "学生会也有洞！",
                        "sub_title": "生徒会にも穴はある!",
                        "year": "2026",
                    }
                ],
            )
        if request.url.host == "movie.douban.com" and request.url.path == "/j/subject_abstract":
            return httpx.Response(
                200,
                json={
                    "r": 0,
                    "subject": {
                        "subtype": "TV",
                        "types": ["喜剧", "日常"],
                        "region": "日本",
                        "directors": [],
                        "actors": [],
                        "rate": "8.4",
                        "episodes_count": "12",
                        "duration": "24分钟",
                    },
                },
            )
        if request.url.host == "m.douban.com" and request.url.path == "/movie/subject/37193332/":
            return httpx.Response(
                200,
                text=(
                    '<html><head><meta property="og:title" content="学生会也有洞！ - 电视剧" /></head>'
                    '<body><section class="subject-intro"><h2>剧集简介</h2><div class="bd">'
                    "<p>藤成学园的学生会来了一位新成员。</p></div></section></body></html>"
                ),
            )
        raise AssertionError(f"unexpected request: {request.url}")

    localizer = FeaturedLocalizer(
        Store(tmp_path),
        client_factory=lambda: _client(handler),
        clock=clock,
        request_interval=0.0,
        tmdb_token="",
    )
    item = {
        "id": 191656,
        "source": "anilist",
        "format": "TV",
        "title": "Even the Student Council Has Its Holes!",
        "original_title": "Seitokai ni mo Ana wa Aru!",
        "english_title": "Even the Student Council Has Its Holes!",
        "native_title": "生徒会にも穴はある！",
        "search_titles": ["Seitokai ni mo Ana wa Aru!", "Even the Student Council Has Its Holes!"],
        "year": 2026,
        "overview": "An English overview.",
        "overview_lang": "en",
        "genres": ["Comedy"],
        "genre_labels": ["喜剧"],
    }
    assert localizer.enrich_many([item]) == 1
    localized = localizer.apply([item])[0]
    assert localized["title"] == "学生会也有洞！"
    assert localized["overview"] == "藤成学园的学生会来了一位新成员。"
    assert localized["mikan_id"] == "4064"
    assert localized["localization_sources"] == ["mikan", "douban"]


def test_mikan_lookup_prefers_the_matching_season(tmp_path):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "mikanime.tv"
        seen.append(request.url.params["searchStr"])
        return httpx.Response(
            200,
            text=(
                '<ul class="list-inline an-ul">'
                '<li><a href="/Home/Bangumi/4120"><div class="an-text" title="赛博朋克：边缘行者 2">x</div></a></li>'
                '<li><a href="/Home/Bangumi/2804"><div class="an-text" title="赛博朋克：边缘行者">y</div></a></li>'
                "</ul>"
            ),
        )

    localizer = FeaturedLocalizer(
        Store(tmp_path),
        client_factory=lambda: _client(handler),
        clock=Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH)),
        request_interval=0.0,
        tmdb_token="",
    )
    client = localizer._client_factory()
    try:
        found = localizer._mikan_lookup(
            client,
            {
                "source": "anilist",
                "title": "Cyberpunk: Edgerunners 2",
                "original_title": "Cyberpunk: Edgerunners 2",
                "english_title": "Cyberpunk: Edgerunners 2",
                "native_title": "",
                "search_titles": ["Cyberpunk: Edgerunners 2"],
            },
        )
    finally:
        client.close()
    assert seen == ["Cyberpunk Edgerunners 2"]
    assert found == {"id": "4120", "title": "赛博朋克：边缘行者 2"}


def test_featured_minutes_and_season_parsing():
    assert _minutes_value("2h 23m") == 143
    assert _minutes_value("150分钟") == 150
    assert _minutes_value("24 min") == 24
    assert _minutes_value(28) == 28
    assert _season_number("Kusuriya no Hitorigoto 3rd Season") == 3
    assert _season_number("药屋少女的呢喃 第三季") == 3
    assert _season_number("Mob Psycho 100 III") == 3
    assert _season_number("ONE PIECE") is None


def test_tmdb_media_type_falls_back_for_ambiguous_anime_format(tmp_path):
    clock = Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH))
    paths = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "mikanime.tv":
            return httpx.Response(200, text="<html></html>")
        assert request.url.host == "api.tmdb.org"
        if request.url.path.startswith("/3/search/"):
            paths.append(request.url.path)
        if request.url.path == "/3/search/tv":
            return httpx.Response(200, json={"results": []})
        if request.url.path == "/3/search/movie":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 42,
                            "title": "动画电影",
                            "original_title": "Anime Special",
                            "overview": "一段中文简介。",
                            "release_date": "2026-01-01",
                            "vote_average": 7.0,
                            "vote_count": 10,
                        }
                    ]
                },
            )
        raise AssertionError(f"unexpected path: {request.url.path}")

    localizer = FeaturedLocalizer(
        Store(tmp_path),
        client_factory=lambda: _client(handler),
        clock=clock,
        request_interval=0.0,
        tmdb_token="eyJtest.token.value",
    )
    item = {
        "id": 5,
        "source": "anilist",
        "format": "OVA",
        "title": "Anime Special",
        "original_title": "Anime Special",
        "english_title": "Anime Special",
        "native_title": "",
        "search_titles": ["Anime Special"],
        "year": 2026,
        "overview": "English overview.",
    }
    assert localizer.enrich_many([item]) == 1
    assert paths == ["/3/search/tv", "/3/search/movie"]
    assert localizer.apply([item])[0]["title"] == "动画电影"


def test_hub_applies_cached_zh_metadata_without_starting_a_worker(tmp_path):
    store = Store(tmp_path)
    clock = Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH))
    store.set_setting(
        "featured_zh_cache_v1",
        json.dumps(
            {
                "version": 2,
                "entries": {
                    "simkl:1": {
                        "title": "沙丘3",
                        "overview": "保罗·厄崔迪的中文简介。",
                        "sources": ["tmdb"],
                        "ok": True,
                        "fetched_at": int(clock().timestamp()),
                    }
                },
            },
            ensure_ascii=False,
        ),
    )

    class StaticSource:
        def __init__(self, source_id, categories):
            self.source_id = source_id
            self.categories = categories

        def get_payload(self, force=False):
            return {
                "source": self.source_id,
                "categories": self.categories,
                "date": "2026-12-30",
                "today": "2026-12-30",
                "updated_at": 123,
                "stale": False,
                "error": "",
            }

        def refresh_if_due(self):
            pass

    item = _simkl_item()
    hub = FeaturedHub(
        store,
        clock=clock,
        anilist=StaticSource("anilist", []),
        simkl=StaticSource(
            "simkl",
            [
                {
                    "id": "movie_trending",
                    "name": "热门电影",
                    "source": "simkl",
                    "items": [item],
                }
            ],
        ),
        douban=StaticSource("douban", []),
        auto_enrich=False,
    )
    payload = hub.get_payload()
    localized = payload["categories"][0]["items"][0]
    assert localized["title"] == "沙丘3"
    assert localized["overview"] == "保罗·厄崔迪的中文简介。"
    assert payload["localization"]["zh_titles"] == 1
    assert payload["localization"]["zh_overviews"] == 1


def test_featured_overview_keeps_more_than_240_characters():
    description = "A long synopsis sentence. " * 80
    item = _media_item(
        {
            "id": 1,
            "title": {"romaji": "Long Show", "english": "Long Show", "native": "ロングショー"},
            "synonyms": [],
            "description": description,
            "startDate": {"year": 2026},
            "format": "TV",
            "episodes": 12,
            "status": "RELEASING",
            "averageScore": 80,
            "popularity": 50000,
            "genres": ["Drama"],
            "coverImage": {},
            "bannerImage": "",
            "siteUrl": "https://anilist.co/anime/1",
            "studios": {"nodes": [{"name": "Studio A"}]},
        },
        1,
    )
    assert len(item["overview"]) > 240
    assert item["studio"] == "Studio A"
    assert item["episode"] == 0


def test_tmdb_token_setting_is_encrypted_and_local_token_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("TMDB_READ_ACCESS_TOKEN", "env-token")
    store = Store(tmp_path)
    localizer = FeaturedLocalizer(
        store,
        clock=Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH)),
        tmdb_token=None,
    )
    assert localizer._tmdb_token == "env-token"
    assert localizer.public_config()["source"] == "env"
    monkeypatch.setattr(localizer, "_probe_tmdb_token", lambda token: "valid")

    token = "eyJlocal.token.value"
    result = localizer.set_local_tmdb_token(token)
    assert result["changed"] is True
    assert result["verified"] is True
    assert localizer._tmdb_token == token
    assert localizer.public_config() == {
        "configured": True,
        "source": "local",
        "has_local": True,
        "env_available": True,
    }
    raw = store.get_setting(TMDB_TOKEN_SETTING, "")
    assert raw and token not in raw
    assert store.get_secret_setting(TMDB_TOKEN_SETTING) == token

    cleared = localizer.set_local_tmdb_token("")
    assert cleared["changed"] is True
    assert localizer._tmdb_token == "env-token"
    assert localizer.public_config()["source"] == "env"
    assert localizer.public_config()["has_local"] is False
    assert store.get_secret_setting(TMDB_TOKEN_SETTING) == ""


def test_tmdb_token_probe_supports_v4_bearer_and_v3_api_key(tmp_path):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"images": {}})

    localizer = FeaturedLocalizer(
        Store(tmp_path),
        client_factory=lambda: _client(handler),
        tmdb_token="",
        request_interval=0.0,
    )
    assert localizer._probe_tmdb_token("eyJv4.token.value") == "valid"
    assert seen[-1].url.path == "/3/configuration"
    assert seen[-1].headers["authorization"] == "Bearer eyJv4.token.value"
    assert "api_key" not in seen[-1].url.params

    v3_key = "a" * 32
    assert localizer._probe_tmdb_token(v3_key) == "valid"
    assert seen[-1].url.params["api_key"] == v3_key
    assert "authorization" not in seen[-1].headers


def test_tmdb_token_api_stores_secret_without_echo_and_clears_to_env(tmp_path, monkeypatch):
    monkeypatch.setenv("TMDB_READ_ACCESS_TOKEN", "env-token")
    app = create_app(tmp_path, worker=False, use_default_source=False)
    localizer = app.state.engine.featured.localizer
    monkeypatch.setattr(localizer, "_probe_tmdb_token", lambda token: "valid")
    monkeypatch.setattr(
        app.state.engine.featured,
        "get_payload",
        lambda force=False: {"localization": localizer.status([])},
    )
    client = TestClient(app)

    bad = client.post("/api/cue/tmdb-token", json={"token": "short"})
    assert bad.status_code == 400
    assert localizer.public_config()["source"] == "env"

    token = "eyJlocal.token.value"
    saved = client.post("/api/cue/tmdb-token", json={"token": token})
    assert saved.status_code == 200
    assert saved.json()["ok"] is True
    assert token not in saved.text
    assert saved.json()["tmdb"]["source"] == "local"
    assert localizer._tmdb_token == token
    assert token not in app.state.store.get_setting(TMDB_TOKEN_SETTING, "")

    state = client.get("/api/cue/state")
    assert state.status_code == 200
    assert token not in state.text
    assert state.json()["tmdb"]["source"] == "local"
    assert state.json()["tmdb"]["has_local"] is True

    cleared = client.post("/api/cue/tmdb-token", json={"token": ""})
    assert cleared.status_code == 200
    assert cleared.json()["tmdb"]["source"] == "env"
    assert localizer._tmdb_token == "env-token"


def test_tmdb_token_probe_rejects_invalid_and_falls_back_offline(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"status_message": "Invalid API key"})

    localizer = FeaturedLocalizer(
        Store(tmp_path),
        client_factory=lambda: _client(handler),
        tmdb_token="",
        request_interval=0.0,
    )
    with pytest.raises(ValueError, match="无效"):
        localizer.set_local_tmdb_token("eyJinvalid.token.value")
    assert localizer.public_config()["configured"] is False
    assert localizer.public_config()["has_local"] is False

    def offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    offline_localizer = FeaturedLocalizer(
        Store(tmp_path / "offline"),
        client_factory=lambda: _client(offline),
        tmdb_token="",
        request_interval=0.0,
    )
    saved = offline_localizer.set_local_tmdb_token("eyJoffline.token.value")
    assert saved["verified"] is False
    assert "暂时无法连接 TMDB" in saved["warning"]
    assert offline_localizer.public_config()["source"] == "local"


def test_tmdb_locale_falls_back_to_traditional_chinese_when_simplified_is_incomplete(tmp_path):
    clock = Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH))
    languages = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/3/search/movie"
        language = request.url.params["language"]
        languages.append(language)
        row = {
            "id": 693134,
            "title": "Dune: Part Three",
            "original_title": "Dune: Part Three",
            "overview": "English overview.",
            "release_date": "2026-12-18",
            "vote_average": 7.8,
            "vote_count": 1234,
        }
        if language == "zh-TW":
            row.update(
                {
                    "title": "沙丘：第三部",
                    "overview": "保羅踏上第三部旅程。",
                }
            )
        return httpx.Response(200, json={"results": [row]})

    localizer = FeaturedLocalizer(
        Store(tmp_path),
        client_factory=lambda: _client(handler),
        clock=clock,
        request_interval=0.0,
        tmdb_token="eyJtest.token.value",
    )
    assert localizer.enrich_many([_simkl_item()]) == 1
    assert languages == ["zh-CN", "zh-TW"]
    localized = localizer.apply([_simkl_item()])[0]
    assert localized["title"] == "沙丘：第三部"
    assert localized["overview"] == "保羅踏上第三部旅程。"


def test_tmdb_uses_english_search_to_match_localized_result_id(tmp_path):
    clock = Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH))
    languages = []

    def handler(request: httpx.Request) -> httpx.Response:
        language = request.url.params["language"]
        if request.url.path.startswith("/3/search/"):
            languages.append(language)
        if language == "en-US":
            row = {
                "id": 7,
                "name": "The Are Murders",
                "original_name": "Åre morden",
                "overview": "English overview.",
                "first_air_date": "2025-01-01",
                "vote_average": 7.5,
                "vote_count": 321,
            }
        else:
            row = {
                "id": 7,
                "name": "奥斯陆谋杀案",
                "original_name": "Åre morden",
                "overview": "奥斯陆发生的一起谋杀案。",
                "first_air_date": "2025-01-01",
                "vote_average": 7.5,
                "vote_count": 321,
            }
        return httpx.Response(200, json={"results": [row]})

    localizer = FeaturedLocalizer(
        Store(tmp_path),
        client_factory=lambda: _client(handler),
        clock=clock,
        request_interval=0.0,
        tmdb_token="eyJtest.token.value",
    )
    item = {
        "id": 77,
        "source": "simkl",
        "format": "tv",
        "title": "The Are Murders",
        "original_title": "The Are Murders",
        "english_title": "The Are Murders",
        "native_title": "",
        "search_titles": ["The Are Murders"],
        "year": 2025,
    }
    assert localizer.enrich_many([item]) == 1
    assert languages == ["zh-CN", "en-US"]
    localized = localizer.apply([item])[0]
    assert localized["title"] == "奥斯陆谋杀案"
    assert localized["overview"] == "奥斯陆发生的一起谋杀案。"


def test_title_key_preserves_japanese_kana():
    assert _title_key("となりのトトロ") == "となりのトトロ"


def test_douban_single_result_with_year_fills_translated_title(tmp_path):
    clock = Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "movie.douban.com" and request.url.path == "/j/subject_suggest":
            assert request.url.params["q"] == "Proxies"
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "37854570",
                        "title": "以他人之名",
                        "sub_title": "En nombre de otro",
                        "year": "2026",
                        "type": "movie",
                    }
                ],
            )
        if request.url.host == "movie.douban.com" and request.url.path == "/j/subject_abstract":
            return httpx.Response(
                200,
                json={
                    "r": 0,
                    "subject": {
                        "subtype": "Movie",
                        "types": ["剧情", "惊悚"],
                        "region": "西班牙",
                        "directors": ["导演甲"],
                        "actors": ["演员甲"],
                        "rate": "7.1",
                        "episodes_count": "",
                        "duration": "112分钟",
                    },
                },
            )
        if request.url.host == "m.douban.com" and request.url.path == "/movie/subject/37854570/":
            return httpx.Response(200, text="<html>security verification</html>")
        if request.url.host == "m.douban.com" and request.url.path == "/rexxar/api/v2/movie/37854570":
            return httpx.Response(
                200,
                json={
                    "title": "以他人之名",
                    "intro": "一个关于身份与谎言的故事。",
                    "genres": ["剧情", "惊悚"],
                    "countries": ["西班牙"],
                    "rating": {"value": 7.1},
                    "durations": ["112分钟"],
                    "actors": [{"name": "演员甲"}],
                    "directors": [{"name": "导演甲"}],
                },
            )
        raise AssertionError(f"unexpected request: {request.url}")

    localizer = FeaturedLocalizer(
        Store(tmp_path),
        client_factory=lambda: _client(handler),
        clock=clock,
        request_interval=0.0,
        tmdb_token="",
    )
    item = {
        "id": 99,
        "source": "simkl",
        "format": "movie",
        "title": "Proxies",
        "original_title": "Proxies",
        "english_title": "Proxies",
        "native_title": "",
        "search_titles": ["Proxies"],
        "year": 2026,
    }
    assert localizer.enrich_many([item]) == 1
    localized = localizer.apply([item])[0]
    assert localized["title"] == "以他人之名"
    assert localized["overview"] == "一个关于身份与谎言的故事。"
    assert localized["localization_sources"] == ["douban"]


def test_douban_dash_prefix_query_matches_english_subtitle(tmp_path):
    clock = Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH))
    queries = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "movie.douban.com" and request.url.path == "/j/subject_suggest":
            query = request.url.params["q"]
            queries.append(query)
            if query != "Maxton Hall":
                return httpx.Response(200, json=[])
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "36864592",
                        "title": "贵族高中：我们之间的鸿沟 第一季",
                        "sub_title": "Maxton Hall - Die Welt zwischen uns",
                        "year": "2024",
                        "type": "movie",
                    }
                ],
            )
        if request.url.host == "movie.douban.com" and request.url.path == "/j/subject_abstract":
            return httpx.Response(
                200,
                json={
                    "r": 0,
                    "subject": {
                        "subtype": "TV",
                        "types": ["剧情", "爱情"],
                        "region": "德国",
                        "directors": [],
                        "actors": [],
                        "rate": "7.5",
                        "episodes_count": "6",
                        "duration": "50分钟",
                    },
                },
            )
        if request.url.host == "m.douban.com" and request.url.path == "/movie/subject/36864592/":
            return httpx.Response(
                200,
                text=(
                    '<html><head><meta property="og:title" content="贵族高中：我们之间的鸿沟 - 电视剧" /></head>'
                    '<body><section class="subject-intro"><h2>剧情简介</h2>'
                    '<div class="bd"><p>一所贵族高中里的青春故事。</p></div></section></body></html>'
                ),
            )
        raise AssertionError(f"unexpected request: {request.url}")

    localizer = FeaturedLocalizer(
        Store(tmp_path),
        client_factory=lambda: _client(handler),
        clock=clock,
        request_interval=0.0,
        tmdb_token="",
    )
    item = {
        "id": 100,
        "source": "simkl",
        "format": "tv",
        "title": "Maxton Hall - The World Between Us",
        "original_title": "Maxton Hall - The World Between Us",
        "english_title": "Maxton Hall - The World Between Us",
        "native_title": "",
        "search_titles": ["Maxton Hall - The World Between Us"],
        "year": 2024,
    }
    assert localizer.enrich_many([item]) == 1
    assert "Maxton Hall" in queries
    localized = localizer.apply([item])[0]
    assert localized["title"] == "贵族高中：我们之间的鸿沟 第一季"
    assert localized["overview"] == "一所贵族高中里的青春故事。"


def test_localizer_parallel_batch_completes_large_queue(tmp_path):
    clock = Clock(datetime(2026, 12, 30, 10, 0, tzinfo=SH))

    def handler(request: httpx.Request) -> httpx.Response:
        query = request.url.params["query"]
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": 1000 + int(query.rsplit(" ", 1)[-1]),
                        "title": f"中文 {query}",
                        "original_title": query,
                        "overview": f"{query} 的中文简介。",
                        "release_date": "2026-01-01",
                        "vote_average": 7.8,
                        "vote_count": 100,
                    }
                ]
            },
        )

    localizer = FeaturedLocalizer(
        Store(tmp_path),
        client_factory=lambda: _client(handler),
        clock=clock,
        request_interval=0.0,
        tmdb_token="eyJtest.token.value",
    )
    items = []
    for index in range(25):
        item = _simkl_item()
        item.update(
            {
                "id": index,
                "title": f"Batch Show {index}",
                "original_title": f"Batch Show {index}",
                "english_title": f"Batch Show {index}",
                "search_titles": [f"Batch Show {index}"],
            }
        )
        items.append(item)
    assert localizer.enrich_many(items) == 25
    localized = localizer.apply(items)
    assert all("中文" in item["title"] for item in localized)
    assert all("中文简介" in item["overview"] for item in localized)
