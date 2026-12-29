from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from cinebridge.app import create_app, extract_shortcut_candidates
from cinebridge.connectors import DoubanSource, choose_candidate, parse_release
from cinebridge.core import acquire_instance_lock


def test_cross_platform_instance_lock_blocks_second_holder(tmp_path):
    lock_path = tmp_path / "worker.lock"
    fh1 = acquire_instance_lock(lock_path)
    try:
        with pytest.raises(RuntimeError, match="单进程"):
            acquire_instance_lock(lock_path)
    finally:
        fh1.close()
    fh2 = acquire_instance_lock(lock_path)
    fh2.close()


def test_douban_large_account_truncates_gracefully_when_enabled():
    def handle(r):
        url = str(r.url)
        page_idx = 1 if "start=15" in url else (2 if "start=30" in url else 0)
        sid = page_idx + 1
        return httpx.Response(
            200,
            text=(
                f'<html><h1>影迷想看的电影(999)</h1><div class="grid-view">'
                f'<div class="item"><li class="title"><a href="https://movie.douban.com/subject/{sid}/">'
                f"Film {sid}</a></li></div></div>"
                f'<span class="next"><a href="?start={(page_idx + 1) * 15}">后页</a></span></html>'
            ),
        )

    src = DoubanSource(
        httpx.Client(transport=httpx.MockTransport(handle)),
        sleep=lambda _: None,
        allow_truncate=True,
    )
    items = src.fetch("cinephile", ["wish"], max_pages=2)
    assert [x["subject_id"] for x in items] == ["1", "2"]
    assert src.snapshot["visibility_gap"] is True
    assert src.snapshot["truncated"] is True


def test_demo_mode_allows_search_and_blocks_all_private_mutations(tmp_path):
    assert create_app(tmp_path / "gw_check", demo_mode=True).state.engine.default_gateway != ""
    app = create_app(tmp_path, demo_mode=True, use_default_source=False)
    app.state.store.cache_resource(
        {
            "title": "星际穿越",
            "name": "Interstellar.2014.2160p.UHD.BluRay.x265",
            "year": 2014,
            "resolution": 2160,
            "size": 25_000_000_000,
            "magnet": "magnet:?xt=urn:btih:" + "1a" * 20,
            "format": "magnet",
        },
        "import",
    )
    client = TestClient(app)

    r_home = client.get("/")
    csp = r_home.headers.get("content-security-policy", "")
    assert "script-src 'self'" in csp
    assert "style-src 'self' 'unsafe-inline'" in csp

    r_js = client.get("/static/app.js")
    assert r_js.status_code == 200
    assert "max-age=86400" in r_js.headers.get("cache-control", "")

    st = client.get("/api/cue/state").json()
    assert st["demo_mode"] is True
    assert st["mode"] == "magnet"
    assert st["has_xunlei"] is False

    sr = client.get("/api/search?q=星际穿越")
    assert sr.status_code == 200
    assert len(sr.json()["items"]) == 1
    rid = sr.json()["items"][0]["id"]

    rv = client.post(f"/api/resources/{rid}/resolve")
    assert rv.status_code == 200
    assert rv.json()["magnet"].startswith("magnet:?xt=urn:btih:")

    for method, path, payload in [
        ("POST", "/api/cue/douban", {"input": "ahbei", "enabled": True}),
        ("POST", "/api/cue/mode", {"mode": "xunlei", "setup_done": True}),
        ("DELETE", "/api/cue/xunlei", None),
        ("POST", "/api/connections", {"name": "x", "kind": "json", "config": {"url": "https://a.com"}}),
        ("POST", "/api/tasks", {"resource_id": rid}),
    ]:
        resp = client.request(method, path, json=payload)
        assert resp.status_code == 403
        assert resp.json().get("demo_mode") is True


def test_shortcut_ios_multipart_and_double_slash_and_two_pass_strict(tmp_path):
    ocr_screen = "19:42\n5G\n88%\nIMAX\n豆瓣电影\n《寄生虫》\n2019 / 韩国 / 剧情\n豆瓣评分 8.8\n想看"
    cands = extract_shortcut_candidates(text=ocr_screen)
    assert cands[0] == "寄生虫"

    app = create_app(tmp_path, worker=False, use_default_source=False)
    # Noise item matching "IMAX" broadly, plus exact movie item matching "寄生虫"
    app.state.store.cache_resource(
        {
            "title": "IMAX 演示片",
            "name": "IMAX.Demo.1080p",
            "year": 2015,
            "resolution": 1080,
            "size": 1_000_000_000,
            "magnet": "magnet:?xt=urn:btih:" + "9f" * 20,
            "format": "magnet",
        },
        "import",
    )
    app.state.store.cache_resource(
        {
            "title": "寄生虫",
            "name": "寄生虫.Parasite.2019.2160p.HDR.中文字幕",
            "year": 2019,
            "resolution": 2160,
            "size": 18_000_000_000,
            "magnet": "magnet:?xt=urn:btih:" + "2b" * 20,
            "format": "magnet",
        },
        "import",
    )
    client = TestClient(app)

    # Simulate exact Apple iOS Shortcuts multipart/form-data payload with Content-Type: text/plain part header
    boundary = "Boundary-7MA4YWxkTrZu0gW"
    mp_body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="text"\r\n'
        f"Content-Type: text/plain; charset=utf-8\r\n\r\n"
        f"IMAX\n寄生虫\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")

    # Also test double-slash URL when user enters trailing slash in shortcut import question
    r_mp = client.post(
        "http://testserver//api/cue/shortcut?format=text",
        content=mp_body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    assert r_mp.status_code == 200
    assert "寄生虫" in r_mp.text
    assert "2b2b2b2b" in r_mp.text

    dl = client.get("/api/cue/shortcut.shortcut")
    assert dl.status_code == 200
    assert dl.content[:4] == b"AEA1"


def test_reverse_proxy_origin_allowed_and_cross_site_blocked(tmp_path):
    app = create_app(tmp_path, worker=False, use_default_source=False)
    res_item = app.state.store.cache_resource(
        {
            "title": "沙丘2",
            "name": "Dune.Part.Two.2024.2160p",
            "year": 2024,
            "resolution": 2160,
            "size": 20_000_000_000,
            "magnet": "magnet:?xt=urn:btih:" + "3c" * 20,
            "format": "magnet",
        },
        "import",
    )
    client = TestClient(app)

    # Reverse proxy forwards Host: 127.0.0.1:8766 with X-Forwarded-Host: cue.my-fnos.cn:8443
    r_ok = client.post(
        f"/api/resources/{res_item['id']}/resolve",
        headers={
            "Host": "127.0.0.1:8766",
            "Origin": "https://cue.my-fnos.cn:8443",
            "X-Forwarded-Host": "cue.my-fnos.cn:8443",
            "X-Forwarded-Proto": "https",
        },
    )
    assert r_ok.status_code == 200

    # Evil cross-site origin must still be rejected with 403
    r_evil = client.post(
        f"/api/resources/{res_item['id']}/resolve",
        headers={
            "Host": "127.0.0.1:8766",
            "Origin": "https://evil.example.com",
            "X-Forwarded-Host": "cue.my-fnos.cn:8443",
        },
    )
    assert r_evil.status_code == 403

    r_sec = client.post(
        f"/api/resources/{res_item['id']}/resolve",
        headers={
            "Host": "cue.my-fnos.cn",
            "Origin": "https://cue.my-fnos.cn",
            "Sec-Fetch-Site": "cross-site",
        },
    )
    assert r_sec.status_code == 403


def test_parse_release_handles_numeric_and_scifi_year_titles():
    r1 = parse_release("银翼杀手2049.Blade.Runner.2049.2017.2160p.BluRay.x265.torrent")
    assert r1["year"] == 2017
    assert r1["resolution"] == 2160
    assert choose_candidate("银翼杀手 2049", 2017, [r1]) is not None

    r2 = parse_release("1917.2019.2160p.UHD.BluRay.x265.torrent")
    assert r2["title"] == "1917"
    assert r2["year"] == 2019
    assert choose_candidate("1917", 2019, [r2]) is not None

    r3 = parse_release("2048.奥本海默.Oppenheimer.2023.2160p.BluRay.torrent")
    assert r3["year"] == 2023
    assert "奥本海默" in r3["title"]
    assert choose_candidate("奥本海默", 2023, [r3]) is not None


def test_deleting_or_cancelling_task_releases_watchlist_and_promotes_ready_magnets(tmp_path):
    app = create_app(tmp_path, worker=False, use_default_source=False)
    store = app.state.store
    engine = app.state.engine
    drive = store.save_connection(
        {"name": "飞牛迅雷", "kind": "xunlei", "config": {"cookie": "UID=1_A_1", "root": "/Cue影音"}}
    )
    sub = store.save_subscription({"name": "豆瓣", "user_id": "u1", "statuses": ["wish"], "initialized": True})
    engine.ingest(sub["id"], [{"subject_id": "100", "title": "星际穿越", "year": 2014}])
    wl = store.watchlist()[0]

    # Simulate ready_magnet promoted when switching to Xunlei
    mag = "magnet:?xt=urn:btih:" + "4d" * 20
    with store.db() as db:
        db.execute("UPDATE watchlist SET status='ready_magnet', best_magnet=? WHERE id=?", (mag, wl["id"]))
    assert engine.promote_ready_magnets_to_drive(drive["id"]) == 1
    wl_q = store.watchlist()[0]
    assert wl_q["status"] == "queued" and wl_q["task_id"]

    # Deleting the task must release watchlist out of zombie queued state
    store.delete_task(wl_q["task_id"])
    wl_after = store.watchlist()[0]
    assert wl_after["status"] == "baseline" and wl_after["task_id"] is None
    assert store.watch_item(wl["id"])["status"] == "waiting"


def test_windows_scripts_are_pure_ascii_bom_free_and_crlf():
    root = Path(__file__).resolve().parents[1]
    for rel in ("scripts/install.ps1", "scripts/X_Cue-Windows.bat"):
        raw = (root / rel).read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), f"{rel} must not contain UTF-8 BOM"
        assert all(b < 128 for b in raw), f"{rel} must be pure ASCII for PS 5.1 & cmd.exe safety"
        assert b"\r\n" in raw, f"{rel} must use CRLF line endings"
        assert b"\n" not in raw.replace(b"\r\n", b""), f"{rel} contains bare LF line endings"
