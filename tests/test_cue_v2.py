"""X_Cue consumer-first tests: setup, magnet mode, adapters and diagnostics."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from cinebridge import app as app_mod
from cinebridge.app import create_app, extract_douban_user_id
from cinebridge.core import Store
from cinebridge.engine import Engine

SAMPLE_MAGNET = "magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567&dn=Dune.2024.2160p"


def test_extract_douban_user_id():
    assert extract_douban_user_id("https://www.douban.com/people/12345678/") == "12345678"
    assert extract_douban_user_id("https://m.douban.com/people/demo_2026/?from=app") == "demo_2026"
    assert extract_douban_user_id("12345678") == "12345678"
    assert extract_douban_user_id("@demo-film/") == "demo-film"
    with pytest.raises(ValueError):
        extract_douban_user_id("https://example.com/not-douban")


def test_cue_first_run_and_magnet_mode(tmp_path):
    client = TestClient(create_app(tmp_path, worker=False))
    r = client.get("/api/cue/state")
    assert r.status_code == 200
    st = r.json()
    assert st["setup_done"] is False
    assert st["has_xunlei"] is False

    # Switch to magnet-only mode (no NAS, no 115)
    r2 = client.post("/api/cue/mode", json={"mode": "magnet", "setup_done": True})
    assert r2.status_code == 200
    st2 = r2.json()
    assert st2["setup_done"] is True
    assert st2["mode"] == "magnet"
    assert st2["has_xunlei"] is False


def test_cue_douban_url_bind_and_unbind(tmp_path, monkeypatch):
    app = create_app(tmp_path, worker=False)
    monkeypatch.setattr(app.state.engine, "sync", lambda sid: None)
    client = TestClient(app)

    r = client.post(
        "/api/cue/douban",
        json={"input": "https://www.douban.com/people/24681357/", "enabled": True},
    )
    assert r.status_code == 200
    sub = r.json()["subscription"]
    assert sub["user_id"] == "24681357"
    assert sub["enabled"] is True

    # Switching to another Douban user replaces cleanly
    r2 = client.post("/api/cue/douban", json={"input": "99887766", "enabled": True})
    assert r2.status_code == 200
    assert r2.json()["subscription"]["user_id"] == "99887766"
    assert len(client.get("/api/subscriptions").json()) == 1

    # Unbind
    r3 = client.delete("/api/cue/douban")
    assert r3.status_code == 200
    assert client.get("/api/cue/state").json()["douban"] is None



def test_engine_magnet_mode_caches_best_magnet(tmp_path):
    store = Store(tmp_path)
    store.set_setting("mode", "magnet")
    sub = store.save_subscription(
        {
            "name": "豆瓣想看",
            "user_id": "12345",
            "statuses": ["wish"],
            "auto_download": False,
            "import_history": True,
            "enabled": True,
        }
    )
    store.cache_resource(
        {
            "title": "Dune",
            "name": "Dune.2024.2160p.WEB-DL.mkv",
            "year": 2024,
            "resolution": 2160,
            "magnet": SAMPLE_MAGNET,
            "size": 10_000_000_000,
            "format": "magnet",
        },
        "import",
    )
    engine = Engine(store)
    engine.ingest(sub["id"], [{"subject_id": "3541415", "title": "Dune", "year": 2024}])
    engine.search_waiting()

    wl = store.watchlist()
    assert len(wl) == 1
    assert wl[0]["status"] == "ready_magnet"
    assert wl[0]["best_magnet"] == SAMPLE_MAGNET
    assert wl[0]["best_resolution"] == 2160


def test_env_source_bootstrap(tmp_path, monkeypatch):
    monkeypatch.setenv("CUE_SOURCE_URL", "https://gateway.example.com")
    monkeypatch.setenv("CUE_SOURCE_KIND", "gateway")
    monkeypatch.setenv("CUE_SOURCE_TOKEN", "top-secret-token-xyz")
    client = TestClient(create_app(tmp_path, worker=False))
    st = client.get("/api/cue/state").json()
    assert len(st["sources"]) == 1
    assert st["sources"][0]["id"] == "env-source"
    assert st["sources"][0]["has_token"] is True
    assert "top-secret-token-xyz" not in json.dumps(st)


def test_package_data_includes_all_static_posters():
    import fnmatch
    import tomllib
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    cfg = tomllib.loads((root / "pyproject.toml").read_text())
    pkg_data = cfg["tool"]["setuptools"]["package-data"]["cinebridge"]
    assert "static/posters/*" in pkg_data

    pkg_dir = root / "cinebridge"
    poster_files = sorted((pkg_dir / "static" / "posters").glob("*.jpg"))
    assert len(poster_files) >= 11

    for poster in poster_files:
        rel = poster.relative_to(pkg_dir).as_posix()
        # setuptools package-data '*' does not cross '/' boundaries
        matched = any(
            rel.count("/") == pat.count("/") and fnmatch.fnmatch(rel, pat)
            for pat in pkg_data
        )
        assert matched, f"{rel} not covered by package-data {pkg_data}"


def test_batch_cache_ttl_cleanup_and_preserve_imports(tmp_path):
    import time

    store = Store(tmp_path)
    imp = store.cache_resource(
        {"title": "My Import", "name": "My.Import.2160p", "magnet": SAMPLE_MAGNET, "size": 1, "format": "magnet"},
        "import",
    )
    batch = store.cache_resources(
        [
            {"title": f"Film {i}", "name": f"Film.{i}.1080p", "ref": f"ref-{i}", "size": i, "format": "torrent"}
            for i in range(50)
        ],
        "gw-1",
    )
    assert len(batch) == 50
    with store.db() as db:
        assert db.execute("SELECT COUNT(*) FROM resources").fetchone()[0] == 51
        old_ts = time.time() - 90000
        db.execute("UPDATE resources SET created=?", (old_ts,))

    removed = store.cleanup_resources(max_age=86400)
    assert removed == 50
    assert store.resource(imp["id"]) is not None
    with store.db() as db:
        assert db.execute("SELECT COUNT(*) FROM resources").fetchone()[0] == 1


def test_search_memory_cache_and_resolve_magnet_writeback(tmp_path, monkeypatch):
    store = Store(tmp_path)
    c = store.save_connection(
        {"name": "GW", "kind": "gateway", "config": {"url": "https://gateway.example", "token": "tok"}}
    )
    search_calls = []
    resolve_calls = []

    class FakeGateway:
        def __init__(self, cfg):
            self.http = type("H", (), {"close": lambda self: None})()

        def search(self, q):
            search_calls.append(q)
            return [
                {
                    "title": "沙丘2",
                    "name": "Dune.Part.Two.2024.2160p",
                    "year": 2024,
                    "resolution": 2160,
                    "size": 12345,
                    "torrent_bytes": 100,
                    "format": "torrent",
                    "ref": "ref-dune2",
                }
            ]

        def resolve(self, item):
            resolve_calls.append(item["ref"])
            return SAMPLE_MAGNET

    engine = Engine(store)
    monkeypatch.setattr(engine, "source", lambda conn: FakeGateway(conn["config"]))

    r1 = engine.search("沙丘2")
    r2 = engine.search("  沙丘2  ")
    assert len(r1["items"]) == 1
    assert len(r2["items"]) == 1
    assert search_calls == ["沙丘2"]

    rid = r1["items"][0]["id"]
    assert engine.resolve(rid) == SAMPLE_MAGNET
    assert engine.resolve(rid) == SAMPLE_MAGNET
    assert resolve_calls == ["ref-dune2"]
    assert store.resource(rid)["magnet"] == SAMPLE_MAGNET
    assert c["id"] == r1["items"][0]["source_id"]


def test_search_uses_chinese_alternate_when_english_has_no_results(tmp_path, monkeypatch):
    store = Store(tmp_path)
    store.save_connection(
        {"name": "GW", "kind": "gateway", "config": {"url": "https://gateway.example", "token": "tok"}}
    )
    search_calls = []

    class FakeGateway:
        def __init__(self, cfg):
            self.http = type("H", (), {"close": lambda self: None})()

        def search(self, q):
            search_calls.append(q)
            if q == "丢失的圣诞礼物":
                return [
                    {
                        "title": "丢失的圣诞礼物 2026 4K",
                        "name": "The.Man.with.the.Bag.2026.2160p.mkv",
                        "year": 2026,
                        "resolution": 2160,
                        "size": 12345,
                        "format": "magnet",
                        "magnet": SAMPLE_MAGNET,
                    }
                ]
            return []

    engine = Engine(store)
    monkeypatch.setattr(engine, "source", lambda conn: FakeGateway(conn["config"]))
    result = engine.search("The Man with the Bag", ["丢失的圣诞礼物"])
    assert [item["title"] for item in result["items"]] == ["丢失的圣诞礼物 2026 4K"]
    assert search_calls == ["The Man with the Bag", "丢失的圣诞礼物"]


def test_engine_tick_slow_network_does_not_block_web_api_lock(tmp_path):
    import threading
    import time

    app = create_app(tmp_path, worker=False)
    store = app.state.store
    engine = app.state.engine
    conn = store.save_connection(
        {"name": "SlowCD2", "kind": "cd2", "config": {"url": "http://127.0.0.1:19798", "root": "/Movies"}}
    )
    t_running = store.enqueue("Running", SAMPLE_MAGNET, conn["id"], "/Movies")
    store.update_task(t_running["id"], status="downloading")
    t_queued = store.enqueue(
        "Queued", "magnet:?xt=urn:btih:" + "ef" * 20, conn["id"], "/Movies"
    )
    # Prevent claim() from claiming t_queued by temporarily disabling before claim or keeping t_queued separate:
    # Actually let's test cancelling a second queued task while status() is blocked!
    entered = threading.Event()
    release = threading.Event()

    class BlockingDownloader:
        def prepare(self, folder):
            pass

        def submit(self, magnet, folder):
            pass

        def status(self, info_hash, folder):
            entered.set()
            release.wait(timeout=3)
            return {"status": "downloading", "progress": 25}

        def media_files(self, folder):
            return []

        def close(self):
            pass

    engine.downloader_factory = lambda c: BlockingDownloader()
    # Let tick claim nothing first by having only t_running, then enqueue t_queued once inside status()
    store.update_task(t_queued["id"], status="failed")
    worker_thread = threading.Thread(target=engine.tick, daemon=True)
    worker_thread.start()
    assert entered.wait(timeout=2)

    client = TestClient(app)
    t0 = time.perf_counter()
    resp = client.post(f"/api/tasks/{t_queued['id']}/retry", json={})
    elapsed_ms = (time.perf_counter() - t0) * 1000
    release.set()
    worker_thread.join(timeout=2)

    assert resp.status_code == 200
    assert resp.json()["status"] == "queued"
    assert elapsed_ms < 300


def test_poster_singleflight_and_negative_cache(tmp_path, monkeypatch):
    import threading
    import time

    from cinebridge import connectors

    app = create_app(tmp_path, worker=False)
    store = app.state.store
    sub = store.save_subscription({"name": "x", "user_id": "me", "statuses": ["wish"]})
    app.state.engine.ingest(
        sub["id"],
        [
            {"subject_id": "101", "title": "Good", "cover": "https://img9.doubanio.com/view/photo/m_ratio_poster/public/p101.jpg"},
            {"subject_id": "102", "title": "Bad", "cover": "https://img9.doubanio.com/view/photo/m_ratio_poster/public/p102.jpg"},
        ],
    )

    good_calls = 0
    bad_calls = 0
    lock = threading.Lock()

    def fake_fetch(url, http=None, limit=5 * 1024 * 1024):
        nonlocal good_calls, bad_calls
        if "p101" in url:
            time.sleep(0.08)
            with lock:
                good_calls += 1
            return b"\xff\xd8\xff\xe0" + b"0" * 64
        with lock:
            bad_calls += 1
        raise ValueError("upstream timeout")

    monkeypatch.setattr(app_mod, "fetch_poster", fake_fetch)
    monkeypatch.setattr(connectors, "fetch_poster", fake_fetch)
    client = TestClient(app)

    results = []
    threads = [threading.Thread(target=lambda: results.append(client.get("/api/posters/101").status_code)) for _ in range(5)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert results == [200, 200, 200, 200, 200]
    assert good_calls == 1

    assert client.get("/api/posters/102").status_code == 502
    assert client.get("/api/posters/102").status_code == 502
    assert bad_calls == 1


def test_diagnostics_masks_xunlei_personal_account_name(tmp_path):
    app = create_app(tmp_path, worker=False)
    app.state.store.save_connection(
        {
            "id": "xunlei-direct",
            "name": "迅雷 · 13800138000",
            "kind": "xunlei",
            "config": {"url": "http://127.0.0.1:23754", "account": "13800138000", "root": "/"},
            "enabled": True,
        }
    )
    client = TestClient(app)
    diag = client.get("/api/diagnostics").json()
    raw = json.dumps(diag, ensure_ascii=False)
    assert "13800138000" not in raw
    assert diag["connections"][0]["name"] == "迅雷（官方 NAS 客户端）"
