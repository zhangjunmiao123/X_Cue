from fastapi.testclient import TestClient

from cinebridge.app import create_app
from cinebridge.core import Store
from cinebridge.engine import Engine


def test_custom_playlists_store_crud_and_validation(tmp_path):
    store = Store(tmp_path)
    first = store.create_custom_playlist("  周末  必看  ")
    second = store.create_custom_playlist("科幻")
    assert first["name"] == "周末 必看"
    assert first["items"] == []

    item = store.add_custom_playlist_item(
        first["id"],
        "  Dune   Part Two  ",
        2024,
        "/api/featured/image/simkl/poster/dune.jpg",
        "  Dune   Part Two  ",
    )
    assert item["title"] == "Dune Part Two"
    saved_item = store.custom_playlist(first["id"])["items"][0]
    assert saved_item["year"] == 2024
    assert saved_item["query"] == "Dune Part Two"
    assert [entry["name"] for entry in store.custom_playlists()] == ["周末 必看", "科幻"]

    for year, poster in ((1800, ""), (None, "https://evil.example/poster.jpg"), (None, "/api/../secret")):
        try:
            store.add_custom_playlist_item(second["id"], "另存", year, poster)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid playlist item should be rejected")
    try:
        store.add_custom_playlist_item(first["id"], "Dune Part Two", 2024)
    except ValueError as exc:
        assert "已在片单中" in str(exc)
    else:
        raise AssertionError("duplicate item should be rejected")

    renamed = store.rename_custom_playlist(second["id"], "科幻精选")
    assert renamed["name"] == "科幻精选"
    try:
        store.rename_custom_playlist(first["id"], "科幻精选")
    except ValueError as exc:
        assert "同名" in str(exc)
    else:
        raise AssertionError("duplicate playlist names should be rejected")

    store.remove_custom_playlist_item(first["id"], item["id"])
    assert store.custom_playlist(first["id"])["items"] == []
    store.delete_custom_playlist(first["id"])
    assert store.custom_playlist(first["id"]) is None
    assert [entry["name"] for entry in store.custom_playlists()] == ["科幻精选"]


def test_custom_playlists_api_and_state(tmp_path):
    app = create_app(tmp_path, worker=False)
    client = TestClient(app)

    created = client.post("/api/playlists", json={"name": "我的收藏"})
    assert created.status_code == 200
    playlist = created.json()
    assert playlist["name"] == "我的收藏"
    assert client.post("/api/playlists", json={"name": "我的收藏"}).status_code == 400
    assert client.post("/api/playlists", json={"name": "   "}).status_code == 400
    assert client.post("/api/playlists", json={"name": "x" * 41}).status_code == 422

    added = client.post(
        f"/api/playlists/{playlist['id']}/items",
        json={
            "title": "流浪地球 2",
            "year": 2023,
            "poster": "/static/posters/wanderingearth2.jpg",
            "query": "The Wandering Earth II",
        },
    )
    assert added.status_code == 200
    item_id = added.json()["id"]
    saved_playlist = client.get("/api/playlists").json()[0]
    assert saved_playlist["items"][0]["title"] == "流浪地球 2"
    assert saved_playlist["items"][0]["query"] == "The Wandering Earth II"

    state = client.get("/api/cue/state").json()
    assert state["playlists"][0]["id"] == playlist["id"]
    assert state["playlists"][0]["items"][0]["poster"].startswith("/static/posters/")

    assert client.post(f"/api/playlists/{playlist['id']}", json={"name": "稍后再看"}).json()["name"] == "稍后再看"
    assert client.delete(f"/api/playlists/{playlist['id']}/items/{item_id}").status_code == 200
    assert client.delete(f"/api/playlists/{playlist['id']}").json() == {"ok": True}
    assert client.get("/api/playlists").json() == []
    assert client.delete(f"/api/playlists/{playlist['id']}").status_code == 400


def test_custom_playlists_are_read_only_in_demo_mode(tmp_path):
    app = create_app(tmp_path, worker=False, demo_mode=True)
    client = TestClient(app)
    assert client.get("/api/playlists").json() == []
    assert client.get("/api/cue/state").json()["playlists"] == []
    assert client.post("/api/playlists", json={"name": "演示"}).status_code == 403


def test_custom_playlist_monitor_and_engine_find_source(tmp_path):
    store = Store(tmp_path)
    playlist = store.create_custom_playlist("最受期待")
    item = store.add_custom_playlist_item(
        playlist["id"], "Dune", 2024, query="Dune", monitor=True
    )
    assert item["monitor"] is True
    assert item["status"] == "waiting"
    toggled = store.set_custom_playlist_item_monitor(
        playlist["id"], item["id"], monitor=True, auto_download=True
    )
    assert toggled["auto_download"] is True
    assert store.set_custom_playlist_item_monitor(
        playlist["id"], item["id"], monitor=False
    )["status"] == ""

    store.set_custom_playlist_item_monitor(playlist["id"], item["id"], monitor=True)
    engine = Engine(store)
    resource = store.cache_resource(
        {
            "title": "Dune",
            "name": "Dune.2024.1080p.BluRay.x264",
            "year": 2024,
            "resolution": 1080,
            "size": 8 * 1024**3,
            "magnet": "magnet:?xt=urn:btih:" + "7a" * 20,
            "format": "magnet",
        },
        "test",
    )
    engine.search = lambda query, alternates=None, force=False: {"items": [resource], "errors": []}
    engine.resolve = lambda rid: resource["magnet"]
    engine.search_waiting()
    saved = store.custom_playlist(playlist["id"])["items"][0]
    assert saved["status"] == "ready"
    assert saved["best_resolution"] == 1080
    assert saved["best_magnet"].startswith("magnet:?xt=urn:btih:")
