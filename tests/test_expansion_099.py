from __future__ import annotations

from datetime import datetime
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from cinebridge import app as app_mod
from cinebridge import featured as featured_mod
from cinebridge.app import create_app
from cinebridge.connectors import ProwlarrSource
from cinebridge.core import Store
from cinebridge.featured import DoubanFeatured, FeaturedLocalizer


def test_prowlarr_probe_reports_enabled_indexers_and_keeps_key_private():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/indexer"
        assert request.headers["X-Api-Key"] == "prowlarr-secret"
        return httpx.Response(
            200,
            json=[
                {"name": "Indexer A", "enable": True},
                {"name": "Indexer B", "enable": False},
                {"name": "Indexer C", "enable": True},
            ],
        )

    source = ProwlarrSource(
        {"url": "http://prowlarr.local:9696/api/v1", "token": "prowlarr-secret"},
        httpx.Client(transport=httpx.MockTransport(handler)),
    )
    info = source.probe()
    assert info["base_url"] == "http://prowlarr.local:9696"
    assert info["enabled_indexers"] == 2
    assert info["total_indexers"] == 3
    assert info["indexers"] == ["Indexer A", "Indexer C"]


def test_prowlarr_one_click_connect_saves_and_reuses_stored_key(tmp_path, monkeypatch):
    seen = []

    class FakeProwlarrSource:
        def __init__(self, config):
            self.config = dict(config)
            seen.append(dict(config))

        def probe(self):
            return {
                "ok": True,
                "base_url": self.config["url"],
                "enabled_indexers": 4,
                "total_indexers": 5,
                "indexers": ["A", "B"],
            }

        def close(self):
            pass

    monkeypatch.setattr(app_mod, "ProwlarrSource", FakeProwlarrSource)
    app = create_app(tmp_path, worker=False)
    client = TestClient(app)
    response = client.post(
        "/api/prowlarr/connect",
        json={
            "url": "http://192.168.1.2:9696/",
            "token": "top-secret-prowlarr-key",
            "name": "书房 Prowlarr",
        },
    )
    assert response.status_code == 200
    assert "top-secret-prowlarr-key" not in response.text
    body = response.json()
    assert body["probe"]["enabled_indexers"] == 4
    assert body["connection"]["name"] == "书房 Prowlarr"
    assert "token" not in body["connection"].get("config", {})
    saved = app.state.store.connection(body["connection"]["id"], private=True)
    assert saved["config"]["token"] == "top-secret-prowlarr-key"

    updated = client.post(
        "/api/prowlarr/connect",
        json={
            "url": "http://192.168.1.2:9696",
            "token": "",
            "name": "书房 Prowlarr",
            "connection_id": body["connection"]["id"],
        },
    )
    assert updated.status_code == 200
    assert seen[-1]["token"] == "top-secret-prowlarr-key"
    assert len(client.get("/api/connections").json()) == 1


def test_localization_queue_status_and_retry_can_requeue_items(tmp_path):
    localizer = FeaturedLocalizer(
        Store(tmp_path),
        tmdb_token="",
        request_interval=0,
    )
    now = int(localizer._clock().timestamp())
    localizer._entries = {
        "simkl:1": {"ok": False, "error": "HTTPStatusError", "fetched_at": now},
        "simkl:2": {"ok": True, "fetched_at": 0},
    }
    items = [
        {"source": "simkl", "id": 1, "title": "失败影片"},
        {"source": "simkl", "id": 2, "title": "过期影片"},
        {"source": "simkl", "id": 3, "title": "待处理影片"},
    ]
    status = localizer.status(items)
    assert status["total"] == 3
    assert status["pending"] == 2
    assert status["failed"] == 1
    assert status["failed_items"][0]["title"] == "失败影片"
    assert localizer.reset_entries("failed") == 1
    assert "simkl:1" not in localizer._entries
    assert localizer.reset_entries("pending") == 1
    assert "simkl:2" not in localizer._entries


def test_background_status_and_localization_retry_api(tmp_path, monkeypatch):
    app = create_app(tmp_path, worker=False)
    client = TestClient(app)
    playlist = app.state.store.create_custom_playlist("最受期待")
    app.state.store.add_custom_playlist_item(
        playlist["id"], "Dune", 2024, monitor=True
    )
    monkeypatch.setattr(
        app.state.engine.featured,
        "get_payload",
        lambda *args, **kwargs: {
            "localization": {
                "total": 12,
                "pending": 3,
                "failed": 1,
                "zh_titles": 9,
                "zh_overviews": 7,
                "failed_items": [{"title": "测试影片", "error": "HTTPStatusError"}],
            }
        },
    )
    monkeypatch.setattr(
        app.state.engine.featured,
        "localization_action",
        lambda mode: {
            "ok": True,
            "mode": mode,
            "cleared": 2,
            "localization": {"total": 12, "pending": 4, "failed": 0},
        },
    )
    background = client.get("/api/cue/background")
    assert background.status_code == 200
    body = background.json()
    assert body["localization"]["pending"] == 3
    assert body["monitors"]["total"] == 1
    assert body["monitors"]["counts"]["waiting"] == 1
    assert body["tasks"]["total"] == 0
    retry = client.post("/api/cue/localization/retry", json={"mode": "pending"})
    assert retry.status_code == 200
    assert retry.json()["cleared"] == 2
    assert retry.json()["mode"] == "pending"


def test_custom_playlist_reorder_validation_and_api(tmp_path):
    store = Store(tmp_path)
    playlist = store.create_custom_playlist("排序测试")
    entries = [
        store.add_custom_playlist_item(playlist["id"], f"影片 {index}", 2020 + index)
        for index in range(3)
    ]
    ids = [entry["id"] for entry in entries]
    reordered = store.reorder_custom_playlist_items(playlist["id"], list(reversed(ids)))
    assert [item["id"] for item in reordered["items"]] == list(reversed(ids))
    assert [item["title"] for item in reordered["items"]] == ["影片 2", "影片 1", "影片 0"]

    app = create_app(tmp_path, worker=False)
    client = TestClient(app)
    api_reordered = client.post(
        f"/api/playlists/{playlist['id']}/order",
        json={"item_ids": [ids[1], ids[0], ids[2]]},
    )
    assert api_reordered.status_code == 200
    assert [item["id"] for item in api_reordered.json()["items"]] == [ids[1], ids[0], ids[2]]
    invalid = client.post(
        f"/api/playlists/{playlist['id']}/order",
        json={"item_ids": [ids[0], ids[2]]},
    )
    assert invalid.status_code == 400
    assert [item["id"] for item in client.get("/api/playlists").json()[0]["items"]] == [
        ids[1],
        ids[0],
        ids[2],
    ]


def test_batch_download_actions_cancel_queued_and_retry_failed(tmp_path):
    app = create_app(tmp_path, worker=False)
    client = TestClient(app)
    store = app.state.store
    queued = store.enqueue(
        "排队影片",
        "magnet:?xt=urn:btih:" + "11" * 20,
        "connection",
        "/Movies",
    )
    failed = store.enqueue(
        "失败影片",
        "magnet:?xt=urn:btih:" + "22" * 20,
        "connection",
        "/Movies",
    )
    store.update_task(failed["id"], status="failed", message="测试失败")
    assert client.post("/api/tasks/cancel-queued").json()["cancelled"] == 1
    assert store.task(queued["id"])["status"] == "cancelled"
    assert client.post("/api/tasks/retry-failed").json()["retried"] == 1
    assert store.task(failed["id"])["status"] == "queued"


def test_douban_tv_region_categories_are_added(tmp_path, monkeypatch):
    source = DoubanFeatured(Store(tmp_path))

    class Client:
        def get(self, url, **kwargs):
            if url == source.NOWPLAYING_URL:
                return httpx.Response(200, text="<html></html>")
            raise AssertionError(url)

    def fake_search(client, kind, tag, limit):
        if kind != "tv":
            return []
        return [
            {
                "id": f"tv-{tag}",
                "title": f"{tag}代表剧",
                "rate": "8.8",
                "cover": "",
                "year": "2026",
            }
        ]

    monkeypatch.setattr(source, "_fetch_search", fake_search)
    monkeypatch.setattr(source, "_fetch_new_search", lambda *args, **kwargs: [])
    monkeypatch.setattr(source, "_fetch_annual_categories", lambda client: [])
    categories = source._fetch_categories(Client(), datetime(2026, 12, 31))
    names = {category["name"] for category in categories}
    for expected in ("国产剧", "美剧", "英剧", "韩剧", "日剧", "港剧", "纪录片"):
        assert expected in names
    category = next(item for item in categories if item["name"] == "国产剧")
    assert category["items"][0]["format"] == "tv"
    assert category["items"][0]["format_label"] == "剧集"
    assert "国产剧" in category["board_title"]


def test_douban_annual_tv_collections_keep_tv_format(tmp_path, monkeypatch):
    source = DoubanFeatured(Store(tmp_path))
    monkeypatch.setattr(featured_mod, "DOUBAN_ANNUAL_COLLECTIONS", ())
    monkeypatch.setattr(
        featured_mod,
        "DOUBAN_ANNUAL_EXTRA_COLLECTIONS",
        (
            ("19412", "评分最高华语剧集", "douban_annual_chinese_tv", "tv", "剧集"),
            ("19417", "最受关注综艺", "douban_annual_variety", "tv", "综艺"),
        ),
    )

    class Client:
        cookies = {"ck": "test"}

        def get(self, url, **kwargs):
            if url.endswith("/items"):
                collection_id = url.split("/")[-2]
                return httpx.Response(
                    200,
                    json={
                        "subject_collection_items": [
                            {
                                "id": f"subject-{collection_id}",
                                "title": f"年度剧集 {collection_id}",
                                "type": "tv",
                                "cover_url": "",
                                "card_subtitle": "2026 / 中国大陆 / 剧情 / 导演甲 / 演员甲",
                                "rating": {"value": 9.1, "count": 1000},
                            }
                        ]
                    },
                    request=httpx.Request("GET", url),
                )
            return httpx.Response(200, text="ok")

    categories = source._fetch_annual_categories(Client())
    assert [category["id"] for category in categories] == [
        "douban_annual_chinese_tv",
        "douban_annual_variety",
    ]
    assert categories[0]["items"][0]["format"] == "tv"
    assert categories[0]["items"][0]["format_label"] == "剧集"
    assert categories[1]["items"][0]["format_label"] == "综艺"
    assert categories[1]["group"] == "douban_annual"


def test_background_dashboard_lives_in_brand_popover_and_detail_dialog():
    root = Path(__file__).resolve().parents[1]
    html = (root / "cinebridge" / "static" / "index.html").read_text(encoding="utf-8")
    app_js = (root / "cinebridge" / "static" / "app.js").read_text(encoding="utf-8")
    assert 'id="brand-status-popover"' in html
    assert 'id="background-detail-dialog"' in html
    assert 'id="background-detail-body"' in html
    assert 'id="background-jobs-section"' not in app_js
    assert 'brandLink.addEventListener("click"' in app_js
    assert "openBackgroundJobDetail();" in app_js
    assert 'action === "close-background-detail"' in app_js
