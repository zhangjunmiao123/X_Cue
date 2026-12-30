from __future__ import annotations

import email.utils
import hashlib
import time
from datetime import datetime, timezone
from xml.sax.saxutils import escape

import pytest
from fastapi.testclient import TestClient

from cinebridge.app import create_app
from cinebridge.core import Store
from cinebridge.mikan import (
    MikanTracker,
    choose_release,
    extract_episode,
    is_batch_title,
    magnet_from_enclosure,
    normalize_mikan_input,
    parse_feed,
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

    def enqueue(title, magnet):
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
        lambda title, magnet: sent.append((title, magnet)) or {"id": "t"},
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
        lambda title, magnet: sent.append((title, magnet)) or {"id": "t2"},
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
