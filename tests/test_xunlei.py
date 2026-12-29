from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from cinebridge import app as app_mod
from cinebridge.app import create_app
from cinebridge.xunlei import XunleiAuthError, XunleiDirect

MAGNET = "magnet:?xt=urn:btih:" + "a1" * 20
INFO_HASH = "a1" * 20
TOKEN = "ui-token-for-tests-1234567890"
TARGET = "device_id#test-device"


def _page(token: str = TOKEN) -> httpx.Response:
    return httpx.Response(
        200,
        text=f'<html><script>function uiauth(value){{ return "{token}" }}</script></html>',
        headers={"content-type": "text/html"},
    )


def _device_info() -> dict:
    return {
        "is_connected": True,
        "target": TARGET,
        "product_show_name": "飞牛社区版",
        "privilege": "PLATFORM_FNOS_COMMUNITY",
        "user": {"name": "测试迅雷用户", "id": "private-user-id"},
        "downloads": [["", "/var/apps/xunlei/shares/downloads/"], ["", "/vol2/1000/电影/"]],
    }


def test_xunlei_user_info_reads_client_token_and_quota():
    paths = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/":
            return _page()
        assert request.headers.get("pan-auth") == TOKEN
        if request.url.path == "/device/info":
            return httpx.Response(200, json=_device_info())
        if request.url.path == "/drive/v1/about":
            assert request.url.params.get("with_quotas") == "CREATE_USER_DOWNLOAD_TASK_LIMIT_INTERNAL"
            return httpx.Response(
                200,
                json={"quotas": {"CREATE_USER_DOWNLOAD_TASK_LIMIT_INTERNAL": {"limit": 3, "usage": 1}}},
            )
        raise AssertionError(f"unexpected URL {request.url}")

    adapter = XunleiDirect(
        {"url": "http://nas.local:23754/"},
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    info = adapter.user_info()
    assert info["account"] == "测试迅雷用户"
    assert info["device"] == "飞牛社区版"
    assert info["downloads"] == ["/var/apps/xunlei/shares/downloads/", "/vol2/1000/电影/"]
    assert info["quota_limit"] == 3
    assert info["quota_usage"] == 1
    assert info["quota_unlimited"] is False
    assert "private-user-id" not in json.dumps(info, ensure_ascii=False)
    assert paths.count("/") == 1


def test_xunlei_submit_is_idempotent_and_polls_task_phase():
    state = {"tasks": [], "posts": 0, "deletes": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return _page()
        assert request.headers.get("pan-auth") == TOKEN
        if request.url.path == "/device/info":
            return httpx.Response(200, json=_device_info())
        if request.url.path == "/drive/v1/tasks" and request.method == "GET":
            return httpx.Response(200, json={"tasks": state["tasks"], "next_page_token": ""})
        if request.url.path == "/drive/v1/task" and request.method == "POST":
            body = json.loads(request.content)
            assert body["type"] == "user#download-url"
            assert body["space"] == TARGET
            assert body["file_name"] == "沙丘2 2024"
            assert body["params"] == {
                "url": MAGNET,
                "target": TARGET,
                "total_file_count": "1",
            }
            state["posts"] += 1
            task = {
                "id": "task-1",
                "name": body["name"],
                "type": body["type"],
                "phase": "PHASE_TYPE_PENDING",
                "progress": 0,
                "space": TARGET,
                "params": {"url": MAGNET, "info_hash": INFO_HASH, "target": TARGET},
            }
            state["tasks"].append(task)
            return httpx.Response(200, json={"task": task})
        if request.url.path == "/drive/v1/tasks" and request.method == "DELETE":
            state["deletes"] += 1
            return httpx.Response(200, json={})
        raise AssertionError(f"unexpected {request.method} {request.url}")

    adapter = XunleiDirect(
        {"url": "http://nas.local:23754"},
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    assert adapter.prepare("/沙丘2 2024 [a1a1a1a1]") == ""
    adapter.submit(MAGNET, "/沙丘2 2024 [a1a1a1a1]")
    adapter.submit(MAGNET, "/沙丘2 2024 [a1a1a1a1]")
    assert state["posts"] == 1
    assert adapter.status(INFO_HASH)["status"] == "pending"

    task = state["tasks"][0]
    task["phase"] = "PHASE_TYPE_RUNNING"
    task["progress"] = 42
    assert adapter.status(INFO_HASH) == {"status": "downloading", "progress": 42.0}

    task["phase"] = "PHASE_TYPE_COMPLETE"
    task["progress"] = 100
    task["params"]["real_path"] = "/var/apps/xunlei/shares/downloads/沙丘2.mkv"
    done = adapter.status(INFO_HASH)
    assert done["status"] == "finished"
    assert done["progress"] == 100.0
    assert done["files"] == ["/var/apps/xunlei/shares/downloads/沙丘2.mkv"]


def test_xunlei_submit_uses_configured_download_path_with_folder_id():
    captured = {}
    state = {"posted": False, "posts": 0}
    expected_path = "/vol2/1000/【电影】/"
    expected_real_path = expected_path + "Dune.mkv"
    folder_id = "folder-123456"
    info = _device_info()
    info["downloads"] = [["", "/var/apps/xunlei/shares/downloads/"], ["", expected_path]]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return _page()
        if request.url.path == "/device/info":
            return httpx.Response(200, json=info)
        if request.url.path == "/drive/v1/about":
            return httpx.Response(
                200,
                json={"quotas": {"CREATE_USER_DOWNLOAD_TASK_LIMIT_INTERNAL": {"limit": -1}}},
            )
        if request.url.path == "/device/download_paths":
            return httpx.Response(200, json=[{"RealPath": expected_path, "Id": folder_id}])
        if request.url.path == "/drive/v1/tasks" and request.method == "GET":
            if state["posted"] and request.url.params.get("space") == TARGET:
                return httpx.Response(
                    200,
                    json={
                        "tasks": [
                            {
                                "id": "task-1",
                                "type": "user#download-url",
                                "phase": "PHASE_TYPE_COMPLETE",
                                "progress": 100,
                                "params": {
                                    "info_hash": INFO_HASH,
                                    "url": MAGNET,
                                    "real_path": expected_real_path,
                                },
                            }
                        ],
                        "next_page_token": "",
                    },
                )
            return httpx.Response(200, json={"tasks": [], "next_page_token": ""})
        if request.url.path == "/drive/v1/task" and request.method == "POST":
            captured.update(json.loads(request.content))
            state["posted"] = True
            state["posts"] += 1
            return httpx.Response(200, json={"task": {"id": "task-1"}})
        raise AssertionError(f"unexpected {request.method} {request.url}")

    adapter = XunleiDirect(
        {"url": "http://nas.local:23754", "download_path": "/vol2/1000/【电影】"},
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    assert adapter.user_info()["download_path"] == expected_path
    adapter.submit(MAGNET, "/沙丘2 2024 [a1a1a1a1]")
    assert captured["params"]["parent_folder_path"] == expected_path
    assert captured["params"]["parent_folder_id"] == folder_id
    assert adapter.status(INFO_HASH)["status"] == "finished"
    assert adapter.status(INFO_HASH)["files"] == [expected_real_path]
    adapter.submit(MAGNET, "/沙丘2 2024 [a1a1a1a1]")
    assert state["posts"] == 1

    bad = XunleiDirect(
        {"url": "http://nas.local:23754", "download_path": "/not/exist/"},
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    with pytest.raises(ValueError, match="未配置该下载目录"):
        bad.prepare("/")

    def no_id_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return _page()
        if request.url.path == "/device/info":
            return httpx.Response(200, json=info)
        if request.url.path == "/device/download_paths":
            return httpx.Response(200, json=[])
        raise AssertionError(f"unexpected {request.method} {request.url}")

    no_id = XunleiDirect(
        {"url": "http://nas.local:23754", "download_path": expected_path},
        http=httpx.Client(transport=httpx.MockTransport(no_id_handler)),
    )
    with pytest.raises(ValueError, match="尚未返回该下载目录的 ID"):
        no_id.prepare("/")


def test_xunlei_refreshes_page_token_after_401_and_reports_missing_token():
    pages = {"count": 0}
    tokens = ["old-token-for-tests-1234567890", "new-token-for-tests-1234567890"]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            token = tokens[min(pages["count"], 1)]
            pages["count"] += 1
            return _page(token)
        if request.url.path == "/device/info":
            if request.headers.get("pan-auth") == tokens[0]:
                return httpx.Response(401, json={"error": "invalid token"})
            assert request.headers.get("pan-auth") == tokens[1]
            return httpx.Response(200, json=_device_info())
        if request.url.path == "/drive/v1/about":
            assert request.headers.get("pan-auth") == tokens[1]
            return httpx.Response(200, json={"quotas": {"CREATE_USER_DOWNLOAD_TASK_LIMIT_INTERNAL": {"limit": -1}}})
        raise AssertionError(f"unexpected URL {request.url}")

    adapter = XunleiDirect(
        {"url": "http://nas.local:23754"},
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    info = adapter.user_info()
    assert pages["count"] == 2
    assert info["quota_unlimited"] is True

    bad = XunleiDirect(
        {"url": "http://nas.local:23754"},
        http=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text="<html>login</html>"))),
    )
    with pytest.raises(XunleiAuthError, match="登录令牌"):
        bad.prepare("/")


def test_xunlei_http_error_is_safe_and_does_not_echo_token():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return _page()
        return httpx.Response(400, json={"error": "captcha_required"})

    adapter = XunleiDirect(
        {"url": "http://nas.local:23754"},
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    with pytest.raises(XunleiAuthError, match="验证") as err:
        adapter.prepare("/")
    assert TOKEN not in str(err.value)

    def token_error_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return _page()
        return httpx.Response(400, json={"error_description": TOKEN})

    token_adapter = XunleiDirect(
        {"url": "http://nas.local:23754"},
        http=httpx.Client(transport=httpx.MockTransport(token_error_handler)),
    )
    with pytest.raises(XunleiAuthError) as token_err:
        token_adapter.prepare("/")
    assert TOKEN not in str(token_err.value)


def test_api_connection_xunlei_validates_tests_and_unbinds(tmp_path, monkeypatch):
    class FakeAdapter:
        def __init__(self, config):
            self.config = dict(config)
            self.base_url = str(config["url"]).rstrip("/")

        def user_info(self):
            requested = str(self.config.get("download_path") or "").strip()
            if requested and requested.rstrip("/") != "/vol2/1000/【电影】":
                raise ValueError("迅雷客户端未配置该下载目录")
            return {
                "ok": True,
                "account": "测试迅雷用户",
                "device": "飞牛社区版",
                "downloads": ["/var/apps/xunlei/shares/downloads/", "/vol2/1000/【电影】/"],
                "download_path": "/vol2/1000/【电影】/" if requested else "",
                "quota_unlimited": True,
                "quota_limit": -1,
                "quota_usage": 0,
            }

        def close(self):
            pass

    monkeypatch.setattr(app_mod, "XunleiDirect", FakeAdapter)
    app = create_app(tmp_path, worker=False, use_default_source=False)
    client = TestClient(app)
    response = client.post(
        "/api/connections",
        json={"name": "飞牛迅雷", "kind": "xunlei", "config": {"url": "http://127.0.0.1:23754"}},
    )
    assert response.status_code == 200
    conn = response.json()
    assert conn["kind"] == "xunlei"
    assert conn["config"] == {"url": "http://127.0.0.1:23754", "account": "测试迅雷用户", "root": "/"}
    assert "token" not in conn["config"]

    with_path = client.post(
        "/api/connections",
        json={
            "id": conn["id"],
            "name": "飞牛迅雷",
            "kind": "xunlei",
            "config": {"url": "http://127.0.0.1:23754", "download_path": "/vol2/1000/【电影】"},
        },
    )
    assert with_path.status_code == 200
    assert with_path.json()["config"]["download_path"] == "/vol2/1000/【电影】/"

    tested = client.post(f"/api/connections/{conn['id']}/test")
    assert tested.status_code == 200
    assert "已连上迅雷" in tested.json()["message"]
    assert "不限" in tested.json()["message"]
    assert "下载到 /vol2/1000/【电影】/" in tested.json()["message"]

    state = client.get("/api/cue/state").json()
    assert state["mode"] == "xunlei"
    assert state["has_xunlei"] is True
    assert state["setup_done"] is True

    unbound = client.delete("/api/cue/xunlei")
    assert unbound.status_code == 200
    assert unbound.json()["has_xunlei"] is False
    assert unbound.json()["mode"] == "magnet"


def test_engine_marks_xunlei_task_completed_from_remote_phase(tmp_path):
    app = create_app(tmp_path, worker=False, use_default_source=False)
    store = app.state.store
    engine = app.state.engine
    conn = store.save_connection(
        {"name": "飞牛迅雷", "kind": "xunlei", "config": {"url": "http://127.0.0.1:23754"}}
    )

    class DoneXunlei:
        def __init__(self, cfg):
            pass

        def prepare(self, folder):
            return ""

        def submit(self, magnet, folder):
            pass

        def status(self, info_hash, folder=""):
            return {"status": "finished", "progress": 100.0, "files": ["/downloads/Dune.mkv"]}

        def media_files(self, folder):
            raise AssertionError("Xunlei completion must not require cloud folder verification")

        def close(self):
            pass

    engine.downloader_factory = lambda c: DoneXunlei(c["config"])
    resource = store.cache_resource(
        {
            "title": "沙丘2",
            "name": "Dune.Part.Two.2024.2160p.mkv",
            "magnet": MAGNET,
            "size": 1,
            "format": "magnet",
        },
        "import",
    )
    task = engine.enqueue_resource(resource["id"], conn["id"])
    engine.tick()
    engine.tick()
    done = store.task(task["id"])
    assert done["status"] == "completed"
    assert done["files"] == ["/downloads/Dune.mkv"]
    assert done["message"] == "迅雷任务已完成"


def test_douban_watchlist_auto_download_enqueues_to_xunlei(tmp_path, monkeypatch):
    app = create_app(tmp_path, worker=False, use_default_source=False)
    store = app.state.store
    engine = app.state.engine
    client = TestClient(app)
    conn = store.save_connection(
        {"name": "飞牛迅雷", "kind": "xunlei", "config": {"url": "http://127.0.0.1:23754"}}
    )
    store.set_setting("mode", "xunlei")
    # Avoid hitting Douban during this test; the subscription wiring is what matters.
    monkeypatch.setattr(engine, "sync", lambda sid: None)

    bound = client.post("/api/cue/douban", json={"input": "12345678", "enabled": True})
    assert bound.status_code == 200
    sub = store.subscription(bound.json()["subscription"]["id"])
    assert sub["auto_download"] is True
    assert sub["downloader_id"] == conn["id"]

    # The first sync establishes the historical baseline; only a later new "wish"
    # is allowed to trigger an automatic Xunlei download.
    engine.ingest(sub["id"], [{"subject_id": "old", "title": "Old Film", "year": 2000}])
    resource = store.cache_resource(
        {
            "title": "沙丘2",
            "name": "Dune.Part.Two.2024.2160p.mkv",
            "year": 2024,
            "resolution": 2160,
            "magnet": MAGNET,
            "size": 1,
            "format": "magnet",
        },
        "import",
    )
    engine.search = lambda q: {"items": [store.resource(resource["id"])], "errors": []}
    engine.ingest(sub["id"], [{"subject_id": "new", "title": "沙丘2", "year": 2024}])
    engine.search_waiting()

    tasks = store.tasks()
    assert len(tasks) == 1
    assert tasks[0]["downloader_id"] == conn["id"]
    assert tasks[0]["status"] == "queued"
    new_wish = next(w for w in store.watchlist() if w["subject_id"] == "new")
    assert new_wish["status"] == "queued"
    assert new_wish["task_id"] == tasks[0]["id"]


def test_frontend_uses_xunlei_download_instead_of_local_downloader():
    js = (Path(__file__).resolve().parents[1] / "cinebridge" / "static" / "app.js").read_text(encoding="utf-8")
    assert 'data-action="xunlei-download"' in js
    assert 'data-action="save-drive"' in js
    assert 'id="settings-xunlei-path-input"' in js
    assert "下载器打开" not in js
    assert "open-magnet" not in js
    assert "/api/115/" not in js
