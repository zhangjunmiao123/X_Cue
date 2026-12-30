from __future__ import annotations

import base64
import email.utils
import hashlib
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from xml.sax.saxutils import escape

import httpx
import pytest
from fastapi.testclient import TestClient

from cinebridge import app as app_mod
from cinebridge.app import create_app
from cinebridge.core import Store
from cinebridge.mikan import (
    MikanTracker,
    _mikan_season_options,
    choose_release,
    extract_episode,
    is_batch_title,
    magnet_from_enclosure,
    normalize_mikan_input,
    render_mikan_embed,
    parse_feed,
    parse_mikan_schedule,
    parse_mikan_subgroups,
    release_resolution,
)


class Clock:
    def __init__(self, value):
        self.value = value

    def __call__(self):
        return self.value


class FakeResponse:
    def __init__(self, content: bytes):
        self.content = content

    def raise_for_status(self):
        return None


class FakeClient:
    def __init__(self, feed_state):
        self.feed_state = feed_state

    def get(self, url):
        self.feed_state["last_url"] = url
        return FakeResponse(self.feed_state["xml"])

    def close(self):
        return None


def _rss(channel_title: str, entries: list[tuple[str, str, int]]) -> bytes:
    items = []
    for title, uid, pub_ts in entries:
        info_hash = hashlib.sha1(uid.encode("utf-8")).hexdigest()
        pub_date = email.utils.format_datetime(datetime.fromtimestamp(pub_ts, timezone.utc))
        items.append(
            f"""<item>
  <title>{escape(title)}</title>
  <guid isPermaLink="false">{escape(uid)}</guid>
  <link>https://mikanime.tv/Home/Episode/{info_hash}</link>
  <description>{escape(title)}</description>
  <pubDate>{pub_date}</pubDate>
  <enclosure url="https://mikanime.tv/Download/20261216/{info_hash}.torrent" type="application/x-bittorrent" length="12345" />
</item>"""
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0"><channel>'
        f"<title>{escape(channel_title)}</title><link>https://mikanime.tv/</link>"
        + "".join(items)
        + "</channel></rss>"
    ).encode("utf-8")


def _store(tmp_path) -> Store:
    store = Store(tmp_path)
    store.save_connection(
        {
            "name": "飞牛迅雷",
            "kind": "xunlei",
            "config": {"url": "http://127.0.0.1:23754"},
            "enabled": True,
        }
    )
    return store


def test_mikan_input_normalization_and_release_parsers():
    assert normalize_mikan_input("4056") == {
        "rss_url": "https://mikanime.tv/RSS/Bangumi?bangumiId=4056",
        "bangumi_id": "4056",
        "subgroup_id": "",
    }
    assert normalize_mikan_input("https://mikanime.tv/Home/Bangumi/4056")["rss_url"] == (
        "https://mikanime.tv/RSS/Bangumi?bangumiId=4056"
    )
    parsed = normalize_mikan_input("https://mikanani.me/RSS/Bangumi?bangumiId=4056&subgroupid=1230")
    assert parsed["rss_url"] == (
        "https://mikanime.tv/RSS/Bangumi?bangumiId=4056&subgroupid=1230"
    )
    with pytest.raises(ValueError):
        normalize_mikan_input("https://example.com/RSS/Bangumi?bangumiId=4056")
    with pytest.raises(ValueError):
        normalize_mikan_input("https://mikanime.tv/RSS/Classic")

    assert is_batch_title("[Group] 测试番 [01-12] [1080P]")
    assert is_batch_title("[Group] 测试番 - 01-24 [1080P]")
    assert not is_batch_title("[Group] 测试番 - 03 [1080P]")
    assert extract_episode("[Group] 测试番 - 03 [1080P]") == 3
    assert extract_episode("测试番 S02E07 [1080P]") == 7
    assert extract_episode("测试番 第08话 [1080P]") == 8
    assert release_resolution("[Group] 测试番 - 03 [1080P]") == 1080
    assert release_resolution("[Group] 测试番 - 03 [2160P]") == 2160
    assert release_resolution("[Group] 测试番 - 03 [720P]") == 720

    high = {"title": "2160p", "resolution": 2160, "pub_ts": 1}
    preferred = {"title": "1080p", "resolution": 1080, "pub_ts": 1}
    low = {"title": "720p", "resolution": 720, "pub_ts": 1}
    assert choose_release([preferred, high], "auto") is high
    assert choose_release([preferred, high], "1080p") is preferred
    assert choose_release([low], "1080p_only") is None
    assert choose_release([low, preferred, high], "1080p_only") is preferred

    info_hash = "a" * 40
    magnet = magnet_from_enclosure(
        f"https://mikanime.tv/Download/20261216/{info_hash}.torrent",
        "测试番 - 03",
    )
    assert magnet == f"magnet:?xt=urn:btih:{info_hash}&dn=%E6%B5%8B%E8%AF%95%E7%95%AA%20-%2003"
    assert magnet_from_enclosure(f"https://example.com/{info_hash}.torrent", "x") == ""


def test_mikan_baseline_then_new_episode_downloads_once(tmp_path):
    now = 1_800_000_000
    feed_state = {
        "xml": _rss(
            "Mikan Project - 测试番",
            [
                ("[Group] 测试番 - 01 [1080P]", "ep1", now - 7200),
                ("[Group] 测试番 - 02 [1080P]", "ep2", now - 3600),
            ],
        )
    }
    sent = []

    def enqueue(title, magnet, target="anime"):
        sent.append((title, magnet))
        return {"id": "task-1"}

    tracker = MikanTracker(
        _store(tmp_path),
        enqueue,
        client_factory=lambda: FakeClient(feed_state),
        clock=Clock(now),
    )
    subscription = tracker.add_subscription("4056")
    assert subscription["name"] == "测试番"
    assert subscription["rss_url"] == "https://mikanime.tv/RSS/Bangumi?bangumiId=4056"
    assert subscription["downloaded_count"] == 0
    assert [item["state"] for item in subscription["latest"]] == ["handled", "handled"]
    assert sent == []

    ep3_1080 = "[Group] 测试番 - 03 [1080P]"
    ep3_720 = "[Group] 测试番 - 03 [720P]"
    feed_state["xml"] = _rss(
        "Mikan Project - 测试番",
        [
            (ep3_1080, "ep3-1080", now + 100),
            (ep3_720, "ep3-720", now + 50),
            ("[Group] 测试番 [01-04] [1080P]", "batch", now + 120),
            ("[Group] 测试番 - 01 [1080P]", "ep1", now - 7200),
            ("[Group] 测试番 - 02 [1080P]", "ep2", now - 3600),
        ],
    )
    result = tracker.poll(force=True)
    current = result["subscriptions"][0]
    assert len(sent) == 1
    assert sent[0][0] == "番剧 测试番 第03话"
    expected_hash = hashlib.sha1(b"ep3-1080").hexdigest()
    assert expected_hash in sent[0][1]
    assert current["downloaded_count"] == 1
    assert current["last_error"] == ""
    assert any(item["state"] == "downloaded" for item in current["latest"])

    tracker.poll(force=True)
    assert len(sent) == 1


def test_mikan_subscription_auto_off_and_1080p_only_waiting(tmp_path):
    now = 1_800_000_000
    feed_state = {
        "xml": _rss(
            "Mikan Project - 自动关闭番",
            [("[Group] 自动关闭番 - 01 [1080P]", "a1", now - 100)],
        )
    }
    sent = []
    tracker = MikanTracker(
        _store(tmp_path / "a"),
        lambda title, magnet, target="anime": sent.append((title, magnet)) or {"id": "t"},
        client_factory=lambda: FakeClient(feed_state),
        clock=Clock(now),
    )
    sub = tracker.add_subscription("1001", name="自动关闭番", auto_download=False)
    feed_state["xml"] = _rss(
        "Mikan Project - 自动关闭番",
        [
            ("[Group] 自动关闭番 - 02 [1080P]", "a2", now + 10),
            ("[Group] 自动关闭番 - 01 [1080P]", "a1", now - 100),
        ],
    )
    updated = tracker.poll(force=True)["subscriptions"][0]
    assert sent == []
    assert updated["downloaded_count"] == 0
    assert updated["latest"][0]["state"] == "handled"

    store = _store(tmp_path / "b")
    feed_state = {
        "xml": _rss(
            "Mikan Project - 仅1080番",
            [("[Group] 仅1080番 - 01 [1080P]", "b1", now - 100)],
        )
    }
    tracker = MikanTracker(
        store,
        lambda title, magnet, target="anime": sent.append((title, magnet)) or {"id": "t2"},
        client_factory=lambda: FakeClient(feed_state),
        clock=Clock(now),
    )
    tracker.add_subscription("1002", name="仅1080番")
    store.set_setting("quality_pref", "1080p_only")
    feed_state["xml"] = _rss(
        "Mikan Project - 仅1080番",
        [
            ("[Group] 仅1080番 - 02 [720P]", "b2-720", now + 10),
            ("[Group] 仅1080番 - 01 [1080P]", "b1", now - 100),
        ],
    )
    waiting = tracker.poll(force=True)["subscriptions"][0]
    assert sent == []
    assert waiting["latest"][0]["state"] == "waiting"

    feed_state["xml"] = _rss(
        "Mikan Project - 仅1080番",
        [
            ("[Group] 仅1080番 - 02 [1080P]", "b2-1080", now + 20),
            ("[Group] 仅1080番 - 02 [720P]", "b2-720", now + 10),
            ("[Group] 仅1080番 - 01 [1080P]", "b1", now - 100),
        ],
    )
    done = tracker.poll(force=True)["subscriptions"][0]
    assert len(sent) == 1
    assert sent[0][0] == "番剧 仅1080番 第02话"
    assert done["latest"][0]["state"] == "downloaded"


def test_mikan_api_add_update_delete_and_state(tmp_path):
    now = 1_800_000_000
    feed_state = {
        "xml": _rss(
            "Mikan Project - 测试番",
            [("[Group] 测试番 - 01 [1080P]", "api-ep1", now - 100)],
        )
    }
    app = create_app(tmp_path, worker=False, use_default_source=False)
    app.state.engine.mikan._client_factory = lambda: FakeClient(feed_state)
    client = TestClient(app)

    added = client.post(
        "/api/mikan/subscriptions",
        json={"input": "4056", "name": "", "auto_download": True},
    )
    assert added.status_code == 200
    body = added.json()
    assert body["ok"] is True
    assert body["subscription"]["name"] == "测试番"
    assert body["mikan"]["subscriptions"][0]["rss_url"] == (
        "https://mikanime.tv/RSS/Bangumi?bangumiId=4056"
    )
    sid = body["subscription"]["id"]
    duplicate = client.post("/api/mikan/subscriptions", json={"input": "4056"})
    assert duplicate.status_code == 400
    same_show_other_group = client.post(
        "/api/mikan/subscriptions",
        json={"input": "https://mikanime.tv/RSS/Bangumi?bangumiId=4056&subgroupid=987"},
    )
    assert same_show_other_group.status_code == 400

    state = client.get("/api/cue/state").json()
    assert state["mikan"]["subscriptions"][0]["id"] == sid
    assert state["mikan"]["auto_download"] is True

    updated = client.post(f"/api/mikan/subscriptions/{sid}", json={"auto_download": False})
    assert updated.status_code == 200
    assert updated.json()["subscription"]["auto_download"] is False

    settings = client.post("/api/mikan/settings", json={"auto_download": False})
    assert settings.status_code == 200
    assert settings.json()["mikan"]["auto_download"] is False

    invalid = client.post("/api/mikan/subscriptions", json={"input": "https://example.com/a"})
    assert invalid.status_code == 400
    deleted = client.delete(f"/api/mikan/subscriptions/{sid}")
    assert deleted.status_code == 200
    assert deleted.json()["mikan"]["subscriptions"] == []


def test_mikan_auto_download_enqueues_task_for_engine(tmp_path):
    now = 1_800_000_000
    feed_state = {
        "xml": _rss(
            "Mikan Project - 测试番",
            [("[Group] 测试番 - 01 [1080P]", "eng-ep1", now - 100)],
        )
    }
    app = create_app(tmp_path, worker=False, use_default_source=False)
    store = app.state.store
    engine = app.state.engine
    store.save_connection(
        {
            "name": "飞牛迅雷",
            "kind": "xunlei",
            "config": {"url": "http://127.0.0.1:23754"},
            "enabled": True,
        }
    )
    submitted = []

    class SpyDownloader:
        def __init__(self, config):
            self.last_submit_note = ""

        def prepare(self, folder):
            return ""

        def submit(self, magnet, folder):
            submitted.append((magnet, folder))

        def status(self, info_hash, folder=""):
            return {"status": "downloading", "progress": 0}

        def close(self):
            return None

    engine.downloader_factory = lambda connection: SpyDownloader(connection["config"])
    engine.mikan._client_factory = lambda: FakeClient(feed_state)
    engine.mikan._clock = Clock(now)
    engine.mikan.add_subscription("4056", name="测试番")
    feed_state["xml"] = _rss(
        "Mikan Project - 测试番",
        [
            ("[Group] 测试番 - 02 [1080P]", "eng-ep2", now + 30),
            ("[Group] 测试番 - 01 [1080P]", "eng-ep1", now - 100),
        ],
    )
    engine.mikan.poll(force=True)
    tasks = store.tasks()
    assert len(tasks) == 1
    assert tasks[0]["status"] == "queued"
    assert tasks[0]["title"] == "番剧 测试番 第02话"
    assert "番剧" in tasks[0]["folder"]

    engine.tick()
    assert len(submitted) == 1
    assert submitted[0][0].startswith("magnet:?xt=urn:btih:")
    assert "番剧 测试番 第02话" in submitted[0][1]
    assert store.task(tasks[0]["id"])["status"] in ("submitted", "downloading")


def test_mikan_first_follow_downloads_all_existing_episodes(tmp_path):
    now = 1_800_000_000
    feed_state = {
        "xml": _rss(
            "Mikan Project - 全部已有",
            [
                ("[Group A] 全部已有 - 01 [720P]", "all-ep1-720", now - 300),
                ("[Group B] 全部已有 - 01 [1080P]", "all-ep1-1080", now - 200),
                ("[Group A] 全部已有 - 02 [1080P]", "all-ep2-1080", now - 100),
                ("[Group A] 全部已有 [01-02] [1080P]", "all-batch", now - 50),
            ],
        )
    }
    sent = []

    def enqueue(title, magnet, target="anime"):
        sent.append((title, magnet, target))
        return {"id": f"task-{len(sent)}"}

    tracker = MikanTracker(
        _store(tmp_path),
        enqueue,
        client_factory=lambda: FakeClient(feed_state),
        clock=Clock(now),
    )
    subscription = tracker.add_subscription(
        "4056",
        name="全部已有",
        download_existing=True,
        target="anime",
    )
    assert len(sent) == 2
    assert {title for title, _magnet, _target in sent} == {
        "番剧 全部已有 第01话",
        "番剧 全部已有 第02话",
    }
    assert {target for _title, _magnet, target in sent} == {"anime"}
    hashes = {hashlib.sha1(key.encode()).hexdigest() for key in ("all-ep1-1080", "all-ep2-1080")}
    assert all(any(value in magnet for value in hashes) for _title, magnet, _target in sent)
    assert subscription["downloaded_count"] == 2
    assert subscription["target"] == "anime"
    assert {item["state"] for item in subscription["latest"]} == {"downloaded", "handled"}


def test_mikan_browse_season_parses_and_caches_weekdays(tmp_path):
    now = 1_800_000_000
    fragment = """
    <div class="sk-bangumi" data-dayofweek="2">
      <div id="data-row-2" class="row">星期二</div>
      <div class="an-box"><ul class="list-inline an-ul">
        <li>
          <span data-src="/images/Bangumi/202607/936c616f.jpg?width=400&amp;height=400&amp;format=webp" data-bangumiid="4031"></span>
          <div class="an-info"><div class="date-text">2026/12/16 更新</div>
          <a href="/Home/Bangumi/4031" class="an-text" title="天是红河岸">天是红河岸</a></div>
        </li>
      </ul></div>
    </div>
    <div class="sk-bangumi" data-dayofweek="7">
      <ul><li>
        <span data-src="/images/Bangumi/202610/aaaa.jpg" data-bangumiid="4122"></span>
        <div class="date-text">2026/09/22 更新</div>
        <a href="/Home/Bangumi/4122" class="an-text" title="剧场版作品">剧场版作品</a>
      </li></ul>
    </div>
    """
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        assert request.url.path == "/Home/BangumiCoverFlowByDayOfWeek"
        assert request.url.params["year"] == "2026"
        assert request.url.params["seasonStr"] == "秋"
        return httpx.Response(200, text=fragment)

    tracker = MikanTracker(
        _store(tmp_path),
        lambda title, magnet, target="anime": {"id": "unused"},
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
        clock=Clock(now),
    )
    first = tracker.browse_season(2026, "秋")
    assert first["year"] == 2026
    assert first["season"] == "秋"
    assert first["label"] == "2026 秋季番组"
    assert first["days"]["2"][0]["title"] == "天是红河岸"
    assert first["days"]["2"][0]["poster"].startswith("https://mikanime.tv/images/Bangumi/")
    assert first["days"]["2"][0]["image"] == "/api/mikan/image/images/Bangumi/202607/936c616f.jpg"
    assert first["days"]["2"][0]["url"] == "https://mikanime.tv/Home/Bangumi/4031"
    assert first["days"]["7"][0]["title"] == "剧场版作品"
    assert first["days"]["8"] == []
    second = tracker.browse_season(2026, "秋")
    assert second == first
    assert len(calls) == 1


def test_mikan_subgroups_parse_and_cache(tmp_path):
    now = 1_800_000_000
    page = """
      <div class="subgroup-scroll-top-1230"></div>
      <div class="subgroup-text" id="1230">
        <a href="/Home/PublishGroup/1003">Prejudice-Studio</a>
        <a href="/RSS/Bangumi?bangumiId=4056&amp;subgroupid=1230">RSS</a>
      </div>
      <table><tr><td>2026/12/17 12:30</td></tr></table>
      <div class="subgroup-scroll-top-615"></div>
      <div class="subgroup-text" id="615">
        <a href="/Home/PublishGroup/392">&#x4E09;&#x660E;&#x6CBB;&#x6446;&#x70C2;&#x7EC4;</a>
        <a href="/RSS/Bangumi?bangumiId=4056&amp;subgroupid=615">RSS</a>
      </div>
      <table><tr><td>2026/12/27 09:05</td></tr></table>
    """
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        assert request.url.path == "/Home/Bangumi/4056"
        return httpx.Response(200, text=page)

    tracker = MikanTracker(
        _store(tmp_path),
        lambda title, magnet, target="anime": {"id": "unused"},
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
        clock=Clock(now),
    )
    groups = tracker.subgroups("4056")
    assert groups == [
        {"id": "615", "name": "三明治摆烂组", "updated": "2026/12/27"},
        {"id": "1230", "name": "Prejudice-Studio", "updated": "2026/12/17"},
    ]
    assert tracker.subgroups("4056") == groups
    assert len(calls) == 1


def test_mikan_subscription_persists_selected_subgroup(tmp_path):
    now = 1_800_000_000
    feed_state = {
        "xml": _rss(
            "Mikan Project - 选定字幕组番",
            [("[Group] 选定字幕组番 - 01 [1080P]", "sub-ep1", now - 100)],
        )
    }
    sent = []
    tracker = MikanTracker(
        _store(tmp_path),
        lambda title, magnet, target="anime": sent.append((title, magnet, target)) or {"id": "task"},
        client_factory=lambda: FakeClient(feed_state),
        clock=Clock(now),
    )
    sub = tracker.add_subscription(
        "https://mikanime.tv/RSS/Bangumi?bangumiId=4056&subgroupid=1230",
        name="选定字幕组番",
        download_existing=False,
        subgroup_name="Prejudice-Studio",
    )
    assert sub["subgroup_id"] == "1230"
    assert sub["subgroup_name"] == "Prejudice-Studio"
    assert sub["rss_url"] == "https://mikanime.tv/RSS/Bangumi?bangumiId=4056&subgroupid=1230"
    assert sent == []


def test_mikan_api_returns_subgroups(tmp_path):
    page = """
      <div class="subgroup-text" id="1230">
        <a href="/Home/PublishGroup/1003">Prejudice-Studio</a>
        <a href="/RSS/Bangumi?bangumiId=4056&amp;subgroupid=1230">RSS</a>
      </div>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=page)

    app = create_app(tmp_path, worker=False, use_default_source=False)
    app.state.engine.mikan._client_factory = lambda: httpx.Client(
        transport=httpx.MockTransport(handler)
    )
    client = TestClient(app)
    response = client.get("/api/mikan/bangumi/4056/groups")
    assert response.status_code == 200
    assert response.json()["groups"] == [{"id": "1230", "name": "Prejudice-Studio", "updated": ""}]
    assert client.get("/api/mikan/bangumi/not-a-number/groups").status_code == 400


def test_mikan_poster_image_proxy_is_validated_and_cached(tmp_path, monkeypatch):
    app = create_app(tmp_path, worker=False, use_default_source=False)
    client = TestClient(app)
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    calls = []

    def fake_fetch(rel, limit=5 * 1024 * 1024):
        calls.append(rel)
        return png

    monkeypatch.setattr(app_mod, "fetch_mikan_image", fake_fetch)
    first = client.get("/api/mikan/image/images/Bangumi/202607/936c616f.jpg")
    assert first.status_code == 200
    assert first.headers["content-type"].startswith("image/png")
    second = client.get("/api/mikan/image/images/Bangumi/202607/936c616f.jpg")
    assert second.status_code == 200
    assert calls == ["images/Bangumi/202607/936c616f.jpg"]
    assert client.get("/api/mikan/image/images/Bangumi/202607/not-a-poster.jpg").status_code == 404


def test_mikan_season_options_include_next_season_and_current():
    options = _mikan_season_options(datetime(2026, 12, 30, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai")))
    assert [item["label"] for item in options[:3]] == [
        "2027 冬季番组",
        "2026 秋季番组",
        "2026 夏季番组",
    ]


def test_task_target_is_persisted_and_replaced_on_requeue(tmp_path):
    store = Store(tmp_path)
    magnet = "magnet:?xt=urn:btih:" + "ab" * 20
    first = store.enqueue("Some Show S01E01", magnet, "dl-1", "/", target="tv")
    assert first["target"] == "tv"
    store.update_task(first["id"], status="cancelled")
    second = store.enqueue("Some Show S01E01", magnet, "dl-1", "/", target="anime")
    assert second["id"] == first["id"]
    assert second["target"] == "anime"
    assert store.task(first["id"])["target"] == "anime"
    third = store.enqueue("Some Show S01E01", magnet, "dl-1", "/", target="movie")
    assert third["id"] == first["id"]
    assert third["target"] == "movie"
    assert store.task(first["id"])["status"] == "queued"


def test_mikan_embed_redesigns_page_without_upstream_css_js_or_ads():
    raw = """
    <html><head><link rel="stylesheet" href="/css/mikan.min.css"/></head><body>
      <div id="sk-header">站点导航</div>
      <div id="sk-container" class="container hidden-sm">
        <div class="leftbar-container">
          <div class="bangumi-poster" style="background-image:url('/images/Bangumi/candy.jpg');"></div>
          <p class="bangumi-title">Candy Caries</p>
          <p class="bangumi-info">放送开始：2026/01/01</p>
        </div>
        <div class="central-container">
          <p class="header2-desc">简介正文</p>
          <div class="subgroup-text" id="123">
            <a href="/Home/PublishGroup/1">TestSub</a>
            <a class="mikan-rss" href="/RSS/Bangumi?bangumiId=4056">RSS</a>
            <a class="subgroup-subscribe">订阅</a>
          </div>
          <div class="episode-table"><table><tbody><tr>
            <td>01</td>
            <td><a class="magnet-link-wrap" href="/Home/Episode/ep1">Episode 1</a><a class="js-magnet" data-clipboard-text="magnet:?xt=urn:btih:abc">复制</a></td>
            <td>1.5 GB</td><td>2026/01/02 12:00</td>
            <td><a href="/Download/ep1.torrent">dl</a></td>
            <td><a href="https://keepshare.example/play">play</a></td>
          </tr></tbody></table></div>
          <script>alert('x')</script>
          <a href="https://equity.tmall.com/tm?ad=1"><img src="/images/SSWJ/ad.jpg"/></a>
          <div class="popover">订阅设置</div>
        </div>
      </div>
      <footer>页脚</footer>
    </body></html>
    """
    rendered = render_mikan_embed(raw, "4056")
    assert "Candy Caries" in rendered
    assert "简介正文" in rendered
    assert "TestSub" in rendered
    assert "Episode 1" in rendered
    assert "1.5 GB" in rendered
    assert 'data-magnet="magnet:?xt=urn:btih:abc"' in rendered
    assert "mk-hero" in rendered and "mk-episode" in rendered
    assert "站点导航" not in rendered
    assert "页脚" not in rendered
    assert "alert(" not in rendered
    assert "mikan.min.css" not in rendered
    assert "tmall.com" not in rendered
    assert "SSWJ/ad.jpg" not in rendered
    assert "订阅设置" not in rendered
    assert "体验新版" not in rendered
    assert "/RSS/Bangumi" not in rendered
    assert ">订阅<" not in rendered
    assert "/Download/ep1.torrent" not in rendered
    assert "https://keepshare.example/play" not in rendered
    assert "复制磁链" in rendered
    assert "复制选中磁链" in rendered
    assert 'data-group-copy="1"' in rendered
    assert 'class="mk-check"' in rendered
    assert 'data-episode-magnet="magnet:?xt=urn:btih:abc"' in rendered
    assert "https://mikanime.tv/Home/Episode/ep1" in rendered
    assert 'target="_blank"' in rendered
    assert "/api/mikan/image/images/Bangumi/candy.jpg" in rendered


def test_mikan_page_html_cache_and_stale_fallback(tmp_path):
    state = {"now": 100.0, "calls": 0, "fail": False}

    class Response:
        text = "<html>cached bangumi page</html>"

        def raise_for_status(self):
            if state["fail"]:
                raise RuntimeError("upstream offline")

    class Client:
        def get(self, url, **kwargs):
            state["calls"] += 1
            return Response()

        def close(self):
            return None

    tracker = MikanTracker(
        Store(tmp_path),
        lambda *args, **kwargs: {"id": "task-1"},
        client_factory=Client,
        clock=lambda: state["now"],
    )
    assert tracker.page_html("4056") == "<html>cached bangumi page</html>"
    assert tracker.page_html("4056") == "<html>cached bangumi page</html>"
    assert state["calls"] == 1
    state["now"] += 301
    state["fail"] = True
    assert tracker.page_html("4056") == "<html>cached bangumi page</html>"
    assert state["calls"] == 2
