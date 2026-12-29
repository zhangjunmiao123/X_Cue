"""Deep-water bug-hunt regression tests (P0/P1/P2 fixes + cross-module collaborative contracts)."""

from __future__ import annotations

import asyncio
import base64
import os
import subprocess
import sys
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from cinebridge import __version__
from cinebridge import app as app_mod
from cinebridge.app import create_app, extract_shortcut_candidates
from cinebridge.cd2 import CD2
from cinebridge.cd2 import MESSAGES as CD2_MSG
from cinebridge.connectors import (
    DoubanRateLimitError,
    DoubanSource,
    GatewaySource,
    choose_candidate,
    parse_release,
)
from cinebridge.core import (
    VIEWER_IP_CTX,
    Store,
    clean_folder_title,
    is_trusted_proxy_ip,
    magnet_hash,
    normalize_cloud_path,
    normalize_magnet,
)
from cinebridge.engine import Engine
from cinebridge.xunlei import XunleiAuthError

MAG_HEX_A = "a1" * 20
MAG_A = f"magnet:?xt=urn:btih:{MAG_HEX_A}"


def test_healthz_signature_and_lan_url_contract(tmp_path, monkeypatch):
    monkeypatch.setattr(app_mod, "detect_lan_ip", lambda: "192.168.31.88")

    local_app = create_app(tmp_path / "local", worker=False, use_default_source=False)
    local_client = TestClient(local_app)
    hz = local_client.get("/healthz").json()
    assert hz["ok"] is True
    assert hz["app"] == "X_Cue"
    assert hz["version"] == __version__

    st = local_client.get("/api/cue/state", headers={"Host": "127.0.0.1:8766"}).json()
    assert st["lan_url"] == "http://192.168.31.88:8766"
    assert st["has_source"] is False

    demo_app = create_app(tmp_path / "demo", demo_mode=True, use_default_source=False)
    demo_st = TestClient(demo_app).get("/api/cue/state").json()
    assert demo_st["lan_url"] == ""


def test_cross_port_same_site_csrf_blocked_and_trusted_proxy_ip_strict(tmp_path):
    assert is_trusted_proxy_ip("127.0.0.1") is True
    assert is_trusted_proxy_ip("::1") is True
    assert is_trusted_proxy_ip("192.168.1.10") is True
    assert is_trusted_proxy_ip("172.18.0.2") is True
    assert is_trusted_proxy_ip("100.64.10.20") is True
    # Public internet ranges previously misclassified by prefix matching ("172.2", "100.")
    assert is_trusted_proxy_ip("172.200.10.1") is False
    assert is_trusted_proxy_ip("172.2.1.1") is False
    assert is_trusted_proxy_ip("100.12.34.56") is False
    assert is_trusted_proxy_ip("100.128.0.1") is False

    client = TestClient(create_app(tmp_path, worker=False, use_default_source=False))
    # Cross-port request from another local web service (Sec-Fetch-Site: same-site) must be blocked
    r_cross_port = client.post(
        "/api/cue/mode",
        json={"mode": "magnet", "setup_done": True},
        headers={
            "Host": "127.0.0.1:8766",
            "Origin": "http://127.0.0.1:3000",
            "Sec-Fetch-Site": "same-site",
        },
    )
    assert r_cross_port.status_code == 403

    r_cross_port_no_sfs = client.post(
        "/api/cue/mode",
        json={"mode": "magnet", "setup_done": True},
        headers={
            "Host": "192.168.31.10:8766",
            "Origin": "http://192.168.31.10:9091",
        },
    )
    assert r_cross_port_no_sfs.status_code == 403

    # True same-origin request succeeds
    r_same = client.post(
        "/api/cue/mode",
        json={"mode": "magnet", "setup_done": True},
        headers={
            "Host": "127.0.0.1:8766",
            "Origin": "http://127.0.0.1:8766",
            "Sec-Fetch-Site": "same-origin",
        },
    )
    assert r_same.status_code == 200


def test_demo_viewer_ip_forwarding_in_memory_cache_and_shortcut_cap(tmp_path, monkeypatch):
    seen_viewer_ips: list[str] = []
    searched_queries: list[str] = []

    def gw_handler(req: httpx.Request) -> httpx.Response:
        seen_viewer_ips.append(req.headers.get("x-cue-viewer-ip", ""))
        import json

        payload = json.loads(req.content)
        if req.url.path == "/v1/search":
            q = payload["query"]
            searched_queries.append(q)
            if q == "沙丘2":
                return httpx.Response(
                    200,
                    json={
                        "items": [
                            {
                                "title": "沙丘2",
                                "name": "Dune.Part.Two.2024.2160p",
                                "year": 2024,
                                "resolution": 2160,
                                "ref": "demo-ref-1",
                            }
                        ]
                    },
                )
            return httpx.Response(200, json={"items": []})
        return httpx.Response(200, json={"magnet": MAG_A})

    app = create_app(tmp_path, demo_mode=True, use_default_source=True)
    monkeypatch.setattr(
        app.state.engine,
        "source",
        lambda conn: GatewaySource(
            conn["config"], http=httpx.Client(transport=httpx.MockTransport(gw_handler))
        ),
    )
    client = TestClient(app)

    # Spoofed leftmost IP 8.8.8.8 must be ignored in favor of rightmost public viewer IP 198.51.100.42
    sr = client.get(
        "/api/search",
        params={"q": "沙丘2"},
        headers={"X-Forwarded-For": "8.8.8.8, 198.51.100.42, 172.18.0.2"},
    )
    assert sr.status_code == 200
    rid = sr.json()["items"][0]["id"]
    assert seen_viewer_ips[-1] == "198.51.100.42"

    rv = client.post(
        f"/api/resources/{rid}/resolve",
        headers={"X-Forwarded-For": "203.0.113.77"},
    )
    assert rv.status_code == 200
    assert rv.json()["magnet"] == MAG_A
    assert seen_viewer_ips[-1] == "203.0.113.77"
    assert VIEWER_IP_CTX.get("") == ""

    # Demo mode must write ZERO rows into SQLite resources table
    with app.state.store.db() as db:
        assert db.execute("SELECT COUNT(*) FROM resources").fetchone()[0] == 0

    # Demo mode /api/cue/shortcut caps candidate searches to at most 2
    searched_queries.clear()
    ocr_five = "第一行无结果\n第二行无结果\n第三行无结果\n第四行无结果\n第五行无结果"
    sc = client.post(
        "/api/cue/shortcut",
        json={"text": ocr_five},
        headers={"X-Forwarded-For": "203.0.113.99"},
    )
    assert sc.status_code == 200
    assert sc.json()["ok"] is False
    assert len(searched_queries) == 2
    assert all(ip == "203.0.113.99" for ip in seen_viewer_ips[-2:])


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="POSIX non-root")
def test_readonly_data_dir_raises_clear_chinese_permission_error(tmp_path):
    ro_dir = tmp_path / "readonly_mount"
    ro_dir.mkdir(mode=0o500)
    try:
        with pytest.raises(PermissionError) as exc_info:
            Store(ro_dir / "nested")
        msg = str(exc_info.value)
        assert "10001" in msg
        assert "cue-data:/data" in msg
    finally:
        ro_dir.chmod(0o700)


def test_douban_302_sec_backoff_no_auto_rollback_and_tombstone_tolerance(tmp_path, monkeypatch):
    # 1) 302 sec.douban.com raises DoubanRateLimitError with clear security-verification message
    sec_src = DoubanSource(
        httpx.Client(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(302, headers={"Location": "https://sec.douban.com/a?original-url=x"})
            )
        )
    )
    with pytest.raises(DoubanRateLimitError, match="安全验证"):
        sec_src.fetch("cinephile", ["wish"])

    # 2) Tombstone item ("该条目已不存在") + Chinese year "2024年 / 美国" succeeds cleanly
    tombstone_html = """
    <html><h1>牧之想看的电影(2)</h1>
    <div class="grid-view">
      <div class="item"><div class="info"><span>「该条目已不存在」</span></div></div>
      <div class="item">
        <li class="title"><a href="https://movie.douban.com/subject/3541415/">沙丘2 / Dune: Part Two</a></li>
        <li class="intro">2024年 / 美国 / 科幻</li>
      </div>
    </div></html>
    """
    tomb_src = DoubanSource(
        httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=tombstone_html)))
    )
    parsed = tomb_src.fetch("cinephile", ["wish"])
    assert len(parsed) == 1
    assert parsed[0]["subject_id"] == "3541415"
    assert parsed[0]["year"] == 2024
    assert tomb_src.snapshot["visibility_gap"] is True

    # 3) Automatic background sync (manual=False) MUST NOT rollback last_attempt on failure and MUST set backoff_until
    store = Store(tmp_path)
    sub = store.save_subscription(
        {
            "name": "豆瓣想看",
            "user_id": "cinephile",
            "statuses": ["wish"],
            "last_attempt": time.time() - 1200,
            "enabled": True,
        }
    )
    engine = Engine(store)

    def fail_rate_limit(self, uid, statuses, max_pages=100, on_preview=None):
        raise DoubanRateLimitError("豆瓣触发安全验证，已暂停同步并自动退避；请稍后再试")

    monkeypatch.setattr("cinebridge.engine.DoubanSource.fetch", fail_rate_limit)
    old_attempt = store.subscription(sub["id"])["last_attempt"]
    with pytest.raises(ValueError, match="安全验证"):
        engine.sync(sub["id"], manual=False)

    after_auto = store.subscription(sub["id"])
    assert after_auto["last_attempt"] > old_attempt
    assert after_auto["backoff_until"] >= time.time() + 1700
    assert after_auto["fail_streak"] == 1


def test_bilingual_single_letter_digit_titles_cjk_boundaries_and_single_episode_guard(tmp_path):
    bilingual_matrix = [
        ("寂静之地", 2018, "寂静之地.A.Quiet.Place.2018.2160p.UHD.BluRay.x265"),
        ("美丽心灵", 2001, "美丽心灵.A.Beautiful.Mind.2001.2160p.UHD.BluRay"),
        ("我是传奇", 2007, "我是传奇.I.Am.Legend.2007.2160p.UHD.BluRay"),
        ("机械公敌", 2004, "机械公敌.I.Robot.2004.2160p.BluRay"),
        ("V字仇杀队", 2005, "V字仇杀队.V.for.Vendetta.2005.2160p.UHD.BluRay"),
        ("X战警", 2000, "X战警.X-Men.2000.2160p.UHD.BluRay"),
        ("十二怒汉", 1957, "十二怒汉.12.Angry.Men.1957.2160p.UHD.BluRay"),
        ("三体", 2024, "三体.3.Body.Problem.S01.2024.2160p.WEB-DL"),
        ("人工智能", 2001, "人工智能.A.I.Artificial.Intelligence.2001.1080p.BluRay"),
        ("心灵奇旅", 2020, "1523.心灵奇旅：A.Soul.2020.2160p"),
        ("100%狼", 2020, "100%狼.100%.Wolf.2020.1080p"),
        ("沙丘2", 2024, "沙丘2.2160p中字.mkv"),
        ("奥本海默", 2023, "奥本海默.4K蓝光原盘"),
        ("黑镜_第七季", 2025, "黑镜.Black.Mirror.S07.2025.2160p"),
        ("绝命毒师 第五季", 2012, "绝命毒师.Breaking.Bad.S01-S05.2008.1080p.BluRay"),
    ]
    for target_title, yr, release_name in bilingual_matrix:
        cand = parse_release(release_name)
        hit = choose_candidate(target_title, yr, [cand])
        assert hit is not None, f"Failed to match {target_title!r} against {release_name!r}"

    assert parse_release("奥本海默.4K蓝光原盘")["resolution"] == 2160
    assert clean_folder_title("沙丘2.2160p中字.mkv") == "沙丘2"
    # Sequel safety: "沙丘" (even without year) must never match "沙丘 2 Dune Part Two"
    dune2_cand = parse_release("沙丘.2.Dune.Part.Two.2024.2160p.BluRay")
    assert choose_candidate("沙丘", None, [dune2_cand]) is None

    # Airing TV series guard: Douban watchlist auto-chase must NOT lock onto single episode S01E01
    store = Store(tmp_path)
    store.set_setting("mode", "magnet")
    sub = store.save_subscription(
        {
            "name": "追剧",
            "user_id": "tvfan",
            "statuses": ["wish"],
            "import_history": True,
            "enabled": True,
        }
    )
    ep1 = store.cache_resource(
        {
            "title": "幕府将军 S01E01",
            "name": "幕府将军.Shogun.S01E01.2024.2160p.WEB-DL.mkv",
            "year": 2024,
            "resolution": 2160,
            "magnet": MAG_A,
            "size": 4_000_000_000,
            "format": "magnet",
        },
        "import",
    )
    assert ep1["id"]
    engine = Engine(store)
    engine.ingest(sub["id"], [{"subject_id": "901", "title": "幕府将军 第一季", "year": 2024}])
    engine.search_waiting()
    wl = store.watchlist()[0]
    assert wl["status"] == "waiting"

    # Once full season pack arrives, reset last_search and verify it locks onto the full season pack
    full_pack_mag = "magnet:?xt=urn:btih:" + "b2" * 20
    store.cache_resource(
        {
            "title": "幕府将军 第一季 全10集",
            "name": "幕府将军.Shogun.S01全10集.2024.2160p.WEB-DL",
            "year": 2024,
            "resolution": 2160,
            "magnet": full_pack_mag,
            "size": 36_000_000_000,
            "format": "magnet",
        },
        "import",
    )
    with store.write_db() as db:
        db.execute("UPDATE watchlist SET last_search=0 WHERE id=?", (wl["id"],))
    engine.search_waiting()
    wl_done = store.watchlist()[0]
    assert wl_done["status"] == "ready_magnet"
    assert wl_done["best_magnet"] == full_pack_mag


def test_base32_magnet_normalization_and_dotted_import_search(tmp_path):
    raw_bytes = bytes.fromhex("00443214c74254b635cf84653a56d7c675be77df")
    b32_upper = base64.b32encode(raw_bytes).decode("ascii")
    b32_mixed = b32_upper[:16].lower() + b32_upper[16:]
    expected_hex = raw_bytes.hex()

    norm_mag, h = normalize_magnet(f"  MAGNET:?XT=URN:BTIH:{b32_mixed}&dn=Base32Film  \n")
    assert h == expected_hex
    assert norm_mag == f"magnet:?xt=urn:btih:{expected_hex}&dn=Base32Film"
    assert magnet_hash(f"magnet:?xt=urn:btih:{b32_upper}") == expected_hex

    app = create_app(tmp_path, worker=False, use_default_source=False)
    client = TestClient(app)
    imp = client.post(
        "/api/import",
        json={"title": "A.I. Artificial Intelligence", "magnet": f"magnet:?xt=urn:btih:{b32_mixed}"},
    )
    assert imp.status_code == 200
    assert imp.json()["magnet"] == f"magnet:?xt=urn:btih:{expected_hex}"

    # Searching by original dotted title "A.I." finds the imported resource
    sr = client.get("/api/search", params={"q": "A.I."}).json()
    assert len(sr["items"]) == 1


def test_shortcut_numeric_titles_no_blind_fallback_binary_guard_and_async_nonblocking(tmp_path):
    assert extract_shortcut_candidates(text="19:42\n88%\n豆瓣电影\n《1917》\n2019 / 英国 / 战争")[0] == "1917"
    assert extract_shortcut_candidates(query="2046")[0] == "2046"
    assert extract_shortcut_candidates(text="《9-1-1》")[0] == "9-1-1"
    bilingual_cands = extract_shortcut_candidates(
        text="瞬息全宇宙 Everything Everywhere All at Once\n2022 / 美国 / 奇幻"
    )
    assert "瞬息全宇宙" in bilingual_cands

    app = create_app(tmp_path, worker=False, use_default_source=False)
    store = app.state.store
    store.cache_resource(
        {
            "title": "IMAX 演示片",
            "name": "IMAX.Demo.2160p.HDR",
            "year": 2015,
            "resolution": 2160,
            "size": 10_000_000_000,
            "magnet": "magnet:?xt=urn:btih:" + "99" * 20,
            "format": "magnet",
        },
        "import",
    )
    store.cache_resource(
        {
            "title": "1917",
            "name": "1917.2019.2160p.UHD.BluRay.x265",
            "year": 2019,
            "resolution": 2160,
            "size": 22_000_000_000,
            "magnet": MAG_A,
            "format": "magnet",
        },
        "import",
    )
    client = TestClient(app)

    # 1) Numeric movie 《1917》 matches cleanly even with extra JSON fields and unbound Xunlei mode
    store.set_setting("mode", "xunlei")
    r_1917 = client.post(
        "/api/cue/shortcut",
        json={"text": "19:42\n《1917》\n豆瓣评分 8.5", "extra_shortcut_field": "ignored"},
    )
    assert r_1917.status_code == 200
    body_1917 = r_1917.json()
    assert body_1917["ok"] is True
    assert body_1917["magnet"] == MAG_A
    assert "尚未连接迅雷" in body_1917["message"]

    # 2) Unavailable film with "IMAX" on screen MUST NOT blind-fallback to "IMAX 演示片"
    r_miss = client.post(
        "/api/cue/shortcut",
        json={"text": "IMAX\n《未上映虚构新片》"},
    )
    assert r_miss.status_code == 200
    assert r_miss.json()["ok"] is False
    assert "未上映虚构新片" in r_miss.json()["message"]

    # 3) Raw PNG binary sent directly to shortcut is rejected with clear OCR guidance
    fake_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\nIMAX\n1917\n"
    r_img = client.post(
        "/api/cue/shortcut?format=text",
        content=fake_png,
        headers={"Content-Type": "image/png"},
    )
    assert r_img.status_code == 200
    assert "提取文本" in r_img.text

    # 4) Event loop stays responsive while /api/cue/shortcut runs a slow search in threadpool
    entered_search = threading.Event()
    release_search = threading.Event()
    orig_search = app.state.engine.search

    def slow_search(q):
        entered_search.set()
        release_search.wait(timeout=3.0)
        return orig_search(q)

    app.state.engine.search = slow_search

    async def verify_nonblocking():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            shortcut_task = asyncio.create_task(ac.post("/api/cue/shortcut", json={"query": "1917"}))
            await asyncio.to_thread(entered_search.wait, 2.0)
            t0 = time.perf_counter()
            hz_resp = await ac.get("/healthz")
            health_ms = (time.perf_counter() - t0) * 1000
            release_search.set()
            sc_resp = await shortcut_task
            assert hz_resp.status_code == 200
            assert health_ms < 250
            assert sc_resp.json()["ok"] is True

    asyncio.run(verify_nonblocking())


def test_xunlei_unbind_releases_inflight_watchlist_and_corrupt_conn(tmp_path, monkeypatch):
    assert normalize_cloud_path(" /Cue影音/4K电影/ ") == "/Cue影音/4K电影"
    assert normalize_cloud_path("///") == "/"

    app = create_app(tmp_path, worker=False, use_default_source=False)
    store = app.state.store
    engine = app.state.engine

    class FakeXunlei:
        def __init__(self, cfg):
            pass

        def prepare(self, folder):
            return ""

        def submit(self, magnet, folder):
            pass

        def status(self, info_hash, folder):
            return {"status": "finished", "progress": 100.0, "files": ["/downloads/Existing.mkv"]}

        def media_files(self, folder):
            return []

        def close(self):
            pass

    engine.downloader_factory = lambda c: FakeXunlei(c["config"])
    conn = store.save_connection(
        {
            "id": "xunlei-direct",
            "name": "飞牛迅雷",
            "kind": "xunlei",
            "config": {"url": "http://127.0.0.1:23754"},
            "enabled": True,
        }
    )
    t_done = store.enqueue("沙丘2", MAG_A, conn["id"], "/")
    engine.tick()
    engine.tick()
    done_task = store.task(t_done["id"])
    assert done_task["status"] == "completed"
    assert any("Existing.mkv" in f for f in done_task["files"])

    # Unbinding Xunlei cancels in-flight downloading tasks and unlocks watchlist items.
    sub = store.save_subscription(
        {
            "name": "豆瓣",
            "user_id": "u1",
            "statuses": ["wish"],
            "auto_download": True,
            "downloader_id": conn["id"],
            "initialized": True,
        }
    )
    engine.ingest(sub["id"], [{"subject_id": "200", "title": "奥本海默", "year": 2023}])
    wl = store.watchlist()[0]
    t_inflight = store.enqueue("奥本海默", "magnet:?xt=urn:btih:" + "c3" * 20, conn["id"], "/")
    store.update_task(t_inflight["id"], status="downloading")
    with store.write_db() as db:
        db.execute("UPDATE watchlist SET status='queued', task_id=? WHERE id=?", (t_inflight["id"], wl["id"]))

    client = TestClient(app)
    assert client.delete("/api/cue/xunlei").status_code == 200
    assert store.task(t_inflight["id"])["status"] == "cancelled"
    assert store.watchlist()[0]["status"] == "baseline"
    assert store.watch_item(wl["id"])["status"] == "waiting"

    # Corrupt ciphertext row in connections does NOT crash /api/cue/state or /api/diagnostics.
    with store.write_db() as db:
        db.execute(
            "INSERT INTO connections(id,name,kind,config,enabled) VALUES ('bad1','Corrupt','gateway','not-fernet',1)"
        )
    st_resp = client.get("/api/cue/state")
    assert st_resp.status_code == 200
    bad_conn = next(c for c in st_resp.json()["connections"] if c["id"] == "bad1")
    assert bad_conn["broken"] is True
    assert bad_conn["enabled"] == 0
    assert client.get("/api/diagnostics").status_code == 200


def test_cd2_recursive_prepare_and_cli_missing_file_message(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    import grpc

    created: list[tuple[str, str]] = []
    dirs: set[str] = {"/"}

    def listing(req, context):
        children = []
        prefix = "/" if req.path == "/" else req.path.rstrip("/") + "/"
        for d in sorted(dirs):
            if d != "/" and d.startswith(prefix):
                rem = d[len(prefix) :]
                if "/" not in rem:
                    children.append(
                        CD2_MSG["CloudDriveFile"](name=rem, fullPathName=d, size=0, isDirectory=True)
                    )
        yield CD2_MSG["SubFilesReply"](subFiles=children)

    def mkdir(req, context):
        created.append((req.parentPath, req.folderName))
        full = (req.parentPath.rstrip("/") + "/" + req.folderName) if req.parentPath != "/" else ("/" + req.folderName)
        dirs.add(full)
        return CD2_MSG["CreateFolderResult"](result=CD2_MSG["FileOperationResult"](success=True))

    server = grpc.server(ThreadPoolExecutor(max_workers=2))
    handlers = {
        "GetSubFiles": grpc.unary_stream_rpc_method_handler(
            listing,
            request_deserializer=CD2_MSG["ListSubFileRequest"].FromString,
            response_serializer=lambda m: m.SerializeToString(),
        ),
        "CreateFolder": grpc.unary_unary_rpc_method_handler(
            mkdir,
            request_deserializer=CD2_MSG["CreateFolderRequest"].FromString,
            response_serializer=lambda m: m.SerializeToString(),
        ),
    }
    server.add_generic_rpc_handlers(
        (grpc.method_handlers_generic_handler("clouddrive.CloudDriveFileSrv", handlers),)
    )
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    try:
        cd = CD2({"url": f"http://127.0.0.1:{port}", "token": "t"})
        cd.prepare("/media/Cue影音/4K电影/")
        assert created == [("/", "media"), ("/media", "Cue影音"), ("/media/Cue影音", "4K电影")]
        cd.close()
    finally:
        server.stop(0).wait()

    # CLI missing local torrent file reports file read error rather than "无法连接本地服务"
    r_cli = subprocess.run(
        [
            sys.executable,
            "-m",
            "cinebridge",
            "--data",
            str(tmp_path),
            "import",
            "--title",
            "Missing",
            "--torrent",
            str(tmp_path / "no-such-file.torrent"),
        ],
        capture_output=True,
        text=True,
    )
    assert r_cli.returncode == 1
    assert "无法读取本地种子文件" in r_cli.stderr
    assert "无法连接本地服务" not in r_cli.stderr


def test_xunlei_auth_expiry_reporting_and_poster_zero_byte_self_heal(tmp_path, monkeypatch):
    from cinebridge import connectors

    app = create_app(tmp_path, worker=False, use_default_source=False)
    store = app.state.store
    engine = app.state.engine

    class AuthExpiredXunlei:
        def __init__(self, cfg):
            pass

        def prepare(self, folder):
            return ""

        def submit(self, magnet, folder):
            pass

        def status(self, info_hash, folder):
            raise XunleiAuthError("迅雷本机接口鉴权失败，请在官方迅雷客户端确认已登录后重试")

        def media_files(self, folder):
            return []

        def close(self):
            pass

    engine.downloader_factory = lambda c: AuthExpiredXunlei(c["config"])
    conn = store.save_connection(
        {"name": "飞牛迅雷", "kind": "xunlei", "config": {"url": "http://127.0.0.1:23754"}}
    )
    t = store.enqueue("沙丘2", MAG_A, conn["id"], "/")
    store.update_task(t["id"], status="downloading")
    engine.tick()
    polled = store.task(t["id"])
    assert "鉴权失败" in polled["message"]
    assert "Expecting value" not in polled["message"]
    assert any("鉴权失败" in e["message"] for e in store.events())

    # 0-byte corrupted poster file on disk self-heals on next GET /api/posters/{id}.
    jpeg_bytes = bytes.fromhex("ffd8ffe0") + b"x" * 64
    monkeypatch.setattr(app_mod, "fetch_poster", lambda url, http=None, limit=5242880: jpeg_bytes)
    monkeypatch.setattr(connectors, "fetch_poster", lambda url, http=None, limit=5242880: jpeg_bytes)
    sub = store.save_subscription({"name": "x", "user_id": "u", "statuses": ["wish"]})
    engine.ingest(
        sub["id"],
        [{"subject_id": "888", "title": "Film", "cover": "https://img9.doubanio.com/view/photo/m_ratio_poster/public/p888.jpg"}],
    )
    poster_dir = tmp_path / "posters"
    poster_dir.mkdir(parents=True, exist_ok=True)
    (poster_dir / "888.jpg").write_bytes(b"")

    resp = TestClient(app).get("/api/posters/888")
    assert resp.status_code == 200
    assert resp.content == jpeg_bytes


def test_cli_serve_writes_and_cleans_pid_and_prints_lan_url(tmp_path, monkeypatch, capsys):
    import uvicorn

    import cinebridge.core as core_mod
    from cinebridge import cli as cli_mod

    observed_pid_content = {}

    def fake_uvicorn_run(app_inst, host, port, **kwargs):
        pid_file = tmp_path / "serve.pid"
        assert pid_file.is_file()
        observed_pid_content["pid"] = pid_file.read_text(encoding="utf-8").strip()

    monkeypatch.setattr(core_mod, "detect_lan_ip", lambda: "192.168.31.77")
    monkeypatch.setattr(uvicorn, "run", fake_uvicorn_run)
    monkeypatch.setattr(
        sys,
        "argv",
        ["cinebridge", "--data", str(tmp_path), "serve", "--host", "0.0.0.0", "--port", "8766"],
    )
    cli_mod.main()
    out = capsys.readouterr().out
    assert observed_pid_content["pid"] == str(os.getpid())
    assert not (tmp_path / "serve.pid").exists()
    assert "http://127.0.0.1:8766" in out
    assert "http://192.168.31.77:8766" in out
