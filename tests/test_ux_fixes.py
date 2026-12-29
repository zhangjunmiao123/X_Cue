"""Regression tests for zero-config public gateway, smart candidate matching, Douban links, and Xunlei lifecycle."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from cinebridge import app as app_mod
from cinebridge.app import create_app
from cinebridge.connectors import DoubanSource, choose_candidate, extract_douban_user_id
from cinebridge.core import Store, clean_folder_title
from cinebridge.engine import BUILTIN_SOURCE_ID, DEFAULT_PUBLIC_GATEWAY, Engine

MAG_A = "magnet:?xt=urn:btih:" + "a1" * 20
MAG_B = "magnet:?xt=urn:btih:" + "b2" * 20


def test_choose_candidate_real_world_releases_and_anti_mismatch():
    dune_pool = [
        {
            "title": "1017 沙丘4k Dune",
            "name": "1017.沙丘4k Dune.1984.2160p.BluRay.HEVC.DTS-HD.MA.5.1-TASTED[4ksj.com]",
            "year": 1984,
            "resolution": 2160,
            "size": 0,
        },
        {
            "title": "1115 沙丘4K Dune",
            "name": "1115.沙丘4K.Dune.2021.2160p.BluRay.HEVC.TrueHD.7.1.Atmos-DDN[4ksj.com]",
            "year": 2021,
            "resolution": 2160,
            "size": 25 * 1024**3,
        },
        {
            "title": "2857 沙丘：预言 Dune Prophecy",
            "name": "2857.沙丘：预言.Dune.Prophecy.S01.Disc1.UHD.BluRay.2160p【蓝光ISO 149.05G】",
            "year": 2024,
            "resolution": 2160,
            "size": 0,
        },
        {
            "title": "佐杜洛夫斯基的沙丘] Jodorowskys Dune",
            "name": "[佐杜洛夫斯基的沙丘].Jodorowskys.Dune.2013.BluRay.720p.x264-CMCT[中英+2.6G]-22133",
            "year": 2013,
            "resolution": 720,
            "size": 0,
        },
        {
            "title": "2200 沙丘2 Dune Part Two",
            "name": "2200.沙丘2.Dune.Part.Two.2024.UHD.BluRay.2160p.HEVC.Atmos-4KSJ【杜比视界】【蓝光原盘BDMV 78.68 GB】",
            "year": 2024,
            "resolution": 2160,
            "size": 0,
        },
    ]

    # 《沙丘2》(2024) 命中 '2200.沙丘2...' 且不命中 2021 《沙丘》或《沙丘：预言》
    hit_dune2_raw = choose_candidate("沙丘2", 2024, dune_pool)
    assert hit_dune2_raw is not None
    assert "2200.沙丘2" in hit_dune2_raw["name"]

    # 若同时存在单文件 4K 直播源与 BDMV 原盘，优先选单文件 4K 直播源
    single_file_4k = {
        "title": "沙丘2[HDR+杜比视界双版本][国英多音轨+中文字幕] Dune Part Two",
        "name": "沙丘2[HDR+杜比视界双版本][国英多音轨+中文字幕].Dune.Part.Two.2024.BluRay.2160p.DoVi.x265-DreamHD 24.62GB-58205",
        "year": 2024,
        "resolution": 2160,
        "size": 0,
    }
    hit_dune2_stream = choose_candidate("沙丘2", 2024, dune_pool + [single_file_4k])
    assert hit_dune2_stream is single_file_4k

    # 《沙丘》(2021) 只命中 2021 《沙丘》，绝不误匹《沙丘2》或《沙丘：预言》（哪怕移除 2021 《沙丘》也必须返回 None）
    hit_dune1 = choose_candidate("沙丘", 2021, dune_pool)
    assert hit_dune1 is not None and "1115.沙丘4K" in hit_dune1["name"]
    pool_without_dune1 = [x for x in dune_pool if x.get("year") != 2021]
    assert choose_candidate("沙丘", 2021, pool_without_dune1) is None

    # 《第九区》(2009) 命中 '0835.第九区4k.District.9.2009...'（以及电影节差 1 年容错）
    d9_cand = {
        "title": "0835 第九区4k District 9",
        "name": "0835.第九区4k.District.9.2009.2160p.UHD.BluRay.x265.10bit.HDR.DTS-HD.MA.5.1",
        "year": 2009,
        "resolution": 2160,
        "size": 0,
    }
    assert choose_candidate("第九区", 2009, [d9_cand]) is d9_cand
    assert choose_candidate("第九区", 2010, [d9_cand]) is d9_cand
    assert choose_candidate("第九区", 2015, [d9_cand]) is None

    # 《我变美的那夏天 第一季》命中第一季全集包，且绝不误匹第二季
    s1_cand = {
        "title": "我变美的那夏天 第一季[全7集]",
        "name": "我变美的那夏天 第一季[全7集].The.Summer.I.Turned.Pretty.S01.2160p.WEB-DL.H265",
        "year": None,
        "resolution": 2160,
        "size": 0,
    }
    s2_cand = {
        "title": "我变美的那夏天 第二季[全8集]",
        "name": "我变美的那夏天 第二季[全8集].The.Summer.I.Turned.Pretty.S02.2160p.WEB-DL.H265",
        "year": None,
        "resolution": 2160,
        "size": 0,
    }
    assert choose_candidate("我变美的那夏天 第一季", 2022, [s2_cand, s1_cand]) is s1_cand
    assert choose_candidate("我变美的那夏天 第一季", 2022, [s2_cand]) is None


def test_choose_candidate_quality_preferences():
    c4k = {
        "title": "沙丘2 Dune Part Two",
        "name": "沙丘2.Dune.Part.Two.2024.2160p.WEB-DL.H265",
        "year": 2024,
        "resolution": 2160,
        "size": 20 * 1024**3,
    }
    c1080 = {
        "title": "沙丘2 Dune Part Two",
        "name": "沙丘2.Dune.Part.Two.2024.1080p.WEB-DL.H264",
        "year": 2024,
        "resolution": 1080,
        "size": 8 * 1024**3,
    }
    c720 = {
        "title": "沙丘2 Dune Part Two",
        "name": "沙丘2.Dune.Part.Two.2024.720p.WEB-DL.H264",
        "year": 2024,
        "resolution": 720,
        "size": 2 * 1024**3,
    }
    c1080_raw = {
        "title": "沙丘2 Dune Part Two",
        "name": "沙丘2.Dune.Part.Two.2024.1080p.BluRay.BDMV",
        "year": 2024,
        "resolution": 1080,
        "size": 40 * 1024**3,
    }

    assert choose_candidate("沙丘2", 2024, [c1080, c4k], quality_pref="auto") is c4k
    assert choose_candidate("沙丘2", 2024, [c4k, c1080], quality_pref="1080p") is c1080
    assert choose_candidate("沙丘2", 2024, [c4k, c1080], quality_pref="1080p_only") is c1080
    assert choose_candidate("沙丘2", 2024, [c4k, c1080_raw], quality_pref="1080p") is c1080_raw
    # 1080P 优先在缺少 1080P 时回落；仅 1080P 则在缺少时返回 None 继续等待。
    assert choose_candidate("沙丘2", 2024, [c4k], quality_pref="1080p") is c4k
    assert choose_candidate("沙丘2", 2024, [c4k, c720], quality_pref="1080p") is c4k
    assert choose_candidate("沙丘2", 2024, [c4k], quality_pref="1080p_only") is None


def test_quality_preference_api_and_state(tmp_path):
    app = create_app(tmp_path, worker=False, use_default_source=False)
    client = TestClient(app)
    store = app.state.store

    assert client.get("/api/cue/state").json()["quality_pref"] == "1080p"

    response = client.post("/api/cue/quality", json={"quality_pref": "1080p_only"})
    assert response.status_code == 200
    assert response.json()["quality_pref"] == "1080p_only"
    assert store.get_setting("quality_pref") == "1080p_only"
    assert client.post("/api/cue/quality", json={"quality_pref": "bogus"}).status_code == 422


def test_watchlist_auto_selection_uses_quality_preference(tmp_path, monkeypatch):
    store = Store(tmp_path)
    store.set_setting("mode", "magnet")
    sub = store.save_subscription(
        {
            "name": "豆瓣想看",
            "user_id": "quality-tester",
            "statuses": ["wish"],
            "import_history": True,
            "enabled": True,
        }
    )
    engine = Engine(store)
    engine.ingest(sub["id"], [{"subject_id": "1", "title": "沙丘2", "year": 2024}])
    c4k = {
        "id": "c4k",
        "title": "沙丘2 Dune Part Two",
        "name": "沙丘2.Dune.Part.Two.2024.2160p.WEB-DL.H265",
        "year": 2024,
        "resolution": 2160,
        "size": 20 * 1024**3,
        "magnet": MAG_A,
    }
    c1080 = {
        "id": "c1080",
        "title": "沙丘2 Dune Part Two",
        "name": "沙丘2.Dune.Part.Two.2024.1080p.WEB-DL.H264",
        "year": 2024,
        "resolution": 1080,
        "size": 8 * 1024**3,
        "magnet": MAG_B,
    }
    monkeypatch.setattr(engine, "search", lambda title: {"items": [c4k, c1080], "errors": []})
    monkeypatch.setattr(engine, "resolve", lambda rid: c4k["magnet"] if rid == "c4k" else c1080["magnet"])

    # 未显式配置时使用 1080P 优先的新默认值。
    engine.search_waiting()
    wl = store.watchlist()[0]
    assert wl["status"] == "ready_magnet"
    assert wl["best_resolution"] == 1080

    # 切到最高画质优先后，等待中的同一片单重新选片为 4K。
    store.set_setting("quality_pref", "auto")
    with store.write_db() as db:
        db.execute("UPDATE watchlist SET status='waiting', last_search=0 WHERE id=?", (wl["id"],))
    engine.search_waiting()
    wl = store.watchlist()[0]
    assert wl["status"] == "ready_magnet"
    assert wl["best_resolution"] == 2160

    # 仅 1080P 时，如果只剩 4K 候选则保持等待，不悄悄回落到 4K。
    store.set_setting("quality_pref", "1080p_only")
    with store.write_db() as db:
        db.execute(
            "UPDATE watchlist SET status='waiting', best_magnet='', best_resolution=0, last_search=0 WHERE id=?",
            (wl["id"],),
        )
    monkeypatch.setattr(engine, "search", lambda title: {"items": [c4k], "errors": []})
    engine.search_waiting()
    wl = store.watchlist()[0]
    assert wl["status"] == "waiting"
    assert not wl["best_magnet"]


def test_douban_user_id_dots_app_share_and_shortlink():
    # 带点号个性域名绝不被截断
    assert extract_douban_user_id("https://www.douban.com/people/my.name/") == "my.name"
    assert extract_douban_user_id("my.name") == "my.name"
    assert extract_douban_user_id("https://m.douban.com/people/muki.film.2026/?dt_dapp=1") == "muki.film.2026"

    # 手机豆瓣 App 各种分享文案与 dispatch 编码链接
    share_text = "来看看牧之的豆瓣主页 https://www.douban.com/doubanapp/dispatch?uri=/user/190902615&dt_dapp=1 复制本条打开豆瓣App"
    assert extract_douban_user_id(share_text) == "190902615"
    encoded_dispatch = "https://www.douban.com/doubanapp/dispatch?uri=%2Fpeople%2Fmy.name%2F&dt_dapp=1"
    assert extract_douban_user_id(encoded_dispatch) == "my.name"
    assert extract_douban_user_id("douban://douban.com/user/88997766") == "88997766"

    # douc.cc 短链还原与 SSRF 拦截
    ok_http = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(302, headers={"Location": "https://www.douban.com/people/short.user/?from=app"})
        )
    )
    assert extract_douban_user_id("分享主页 https://douc.cc/3aBcDe 快看", http=ok_http) == "short.user"

    evil_http = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(302, headers={"Location": "http://127.0.0.1:8766/api/overview"})
        )
    )
    with pytest.raises(ValueError, match="不是有效的豆瓣"):
        extract_douban_user_id("https://douc.cc/evil99", http=evil_http)

    for invalid in (".leading", "trailing.", "double..dot", "https://evil.example/people/abc"):
        with pytest.raises(ValueError):
            extract_douban_user_id(invalid)


def test_douban_nickname_extraction_and_manual_sync_cooldown_rollback(tmp_path, monkeypatch):
    html = """
    <html><h1>牧之想看的电影(1)</h1>
    <div class="grid-view"><div class="item">
      <li class="title"><a href="https://movie.douban.com/subject/3541415/">沙丘2 / Dune: Part Two</a></li>
      <li class="intro">2024-03-08</li>
    </div></div></html>
    """
    src = DoubanSource(httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=html))))
    items = src.fetch("my.name", ["wish"])
    assert len(items) == 1
    assert src.nickname == "牧之"

    app = create_app(tmp_path, worker=False)
    client = TestClient(app)

    # 模拟第一次同步失败：last_attempt 必须回滚允许立即重试
    calls = {"n": 0}

    def flaky_fetch(self, uid, statuses, max_pages=100, on_preview=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("网络临时抖动")
        self.snapshot = {"visible": 1, "declared": 1, "visibility_gap": False}
        self.nickname = "牧之"
        return [{"subject_id": "3541415", "title": "沙丘2", "year": 2024}]

    monkeypatch.setattr("cinebridge.engine.DoubanSource.fetch", flaky_fetch)

    r1 = client.post("/api/cue/douban", json={"input": "https://www.douban.com/people/my.name/", "enabled": True})
    assert r1.status_code == 200
    assert "网络临时抖动" in r1.json()["sync_error"]

    # 失败后无需等 10 分钟即可立即重试成功，并写入真实昵称
    sid = r1.json()["subscription"]["id"]
    r2 = client.post(f"/api/subscriptions/{sid}/sync")
    assert r2.status_code == 200
    assert r2.json()["nickname"] == "牧之"

    # baseline 条目支持单部开启追更与全量开启追更
    wl = client.get("/api/watchlist").json()
    assert wl[0]["status"] == "baseline"
    w_res = client.post(f"/api/watchlist/{wl[0]['id']}/watch")
    assert w_res.status_code == 200
    assert w_res.json()["status"] == "waiting"


def test_builtin_public_gateway_zero_config_and_preserve_value_error(tmp_path, monkeypatch):
    app = create_app(tmp_path, worker=False, use_default_source=True)
    assert app.state.store.connections() == []

    class MockPublicGateway:
        def __init__(self, cfg):
            assert cfg["url"] == DEFAULT_PUBLIC_GATEWAY
            self.http = type("H", (), {"close": lambda self: None})()

        def search(self, q):
            if q == "限流测试":
                raise ValueError("请求过于频繁，请稍后再试")
            return [
                {
                    "title": "沙丘2",
                    "name": "2200.沙丘2.Dune.Part.Two.2024.2160p",
                    "year": 2024,
                    "resolution": 2160,
                    "size": 20_000_000_000,
                    "torrent_bytes": 100,
                    "format": "torrent",
                    "ref": "pub-ref-1",
                }
            ]

        def resolve(self, item):
            assert item["ref"] == "pub-ref-1"
            return MAG_A

    monkeypatch.setattr(app.state.engine, "source", lambda conn: MockPublicGateway(conn["config"]))
    client = TestClient(app)

    st = client.get("/api/cue/state").json()
    assert st["has_source"] is True
    assert st["sources"] == []

    # 零配置直接搜出并解析磁力与 info_hash
    sr = client.get("/api/search", params={"q": "沙丘2"}).json()
    assert len(sr["items"]) == 1
    item = sr["items"][0]
    assert item["source_id"] == BUILTIN_SOURCE_ID

    rr = client.post(f"/api/resources/{item['id']}/resolve").json()
    assert rr["magnet"] == MAG_A
    assert rr["info_hash"] == "a1" * 20

    # ValueError 中文提示原样保留，绝不吞成网络错误
    err_sr = client.get("/api/search", params={"q": "限流测试"}).json()
    assert err_sr["errors"][0]["message"] == "请求过于频繁，请稍后再试"


def test_xunlei_lifecycle_reenqueue_delete_unbind(tmp_path, monkeypatch):
    assert clean_folder_title("2200.沙丘2[HDR+杜比视界][4ksj.com].Dune.Part.Two.2024.2160p.BluRay") == "沙丘2 Dune Part Two 2024"

    app = create_app(tmp_path, worker=False)
    store: Store = app.state.store
    engine: Engine = app.state.engine
    client = TestClient(app)

    class SpyXunlei:
        def __init__(self, cfg):
            pass

        def prepare(self, folder):
            return ""

        def submit(self, magnet, folder):
            if magnet == MAG_B:
                raise ValueError("迅雷离线添加失败：本月离线配额已用完")

        def status(self, info_hash, folder=""):
            return {"status": "downloading", "progress": 10}

        def media_files(self, folder):
            return []

        def close(self):
            pass

    engine.downloader_factory = lambda c: SpyXunlei(c["config"])
    conn = store.save_connection(
        {"name": "飞牛迅雷", "kind": "xunlei", "config": {"url": "http://127.0.0.1:23754"}}
    )

    # 1) cancelled 任务再次提交时自动重新激活为 queued（解除永久死锁）
    res_a = store.cache_resource(
        {"title": "2200.沙丘2.2024.2160p", "name": "2200.沙丘2.2024.2160p", "magnet": MAG_A, "size": 1, "format": "magnet"},
        "import",
    )
    assert res_a["info_hash"] == "a1" * 20
    t1 = client.post("/api/tasks", json={"resource_id": res_a["id"], "downloader_id": conn["id"]}).json()
    assert t1["status"] == "queued"
    assert "沙丘2 2024 [" in t1["folder"]
    client.post(f"/api/tasks/{t1['id']}/cancel")
    assert store.task(t1["id"])["status"] == "cancelled"

    t1_again = client.post("/api/tasks", json={"resource_id": res_a["id"], "downloader_id": conn["id"]}).json()
    assert t1_again["id"] == t1["id"]
    assert t1_again["status"] == "queued"

    # 2) _tick 单轮批量处理全部 queued 任务，且明确 ValueError 直标 failed 保留真实原因
    res_b = store.cache_resource(
        {"title": "Quota Film", "name": "Quota.Film.2160p", "magnet": MAG_B, "size": 1, "format": "magnet"},
        "import",
    )
    t2 = client.post("/api/tasks", json={"resource_id": res_b["id"], "downloader_id": conn["id"]}).json()
    engine.tick()

    assert store.task(t1["id"])["status"] == "downloading"
    t2_after = store.task(t2["id"])
    assert t2_after["status"] == "failed"
    assert "配额已用完" in t2_after["message"]

    # 3) DELETE /api/tasks/{tid} 支持移除失败任务
    assert client.delete(f"/api/tasks/{t2['id']}").status_code == 200
    assert store.task(t2["id"]) is None

    # 4) 断开迅雷会取消仍在进行的任务并把订阅退回纯磁力，不因历史任务报 400
    unbind_res = client.delete("/api/cue/xunlei")
    assert unbind_res.status_code == 200
    assert unbind_res.json()["has_xunlei"] is False
    assert unbind_res.json()["mode"] == "magnet"
