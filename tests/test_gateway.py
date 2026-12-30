import json

import httpx
import pytest

from cinebridge import connectors
from cinebridge.core import Store
from cinebridge.engine import Engine


def test_gateway_kind_and_engine(tmp_path):
    store = Store(tmp_path)
    c = store.save_connection(
        {
            "name": "Gateway",
            "kind": "gateway",
            "config": {"url": "https://gateway.example", "token": "client-token"},
        }
    )
    assert not c["config"].get("token")
    adapter = Engine(store).source(store.connection(c["id"], private=True))
    assert type(adapter).__name__ == "GatewaySource"
    adapter.http.close()


def test_gateway_search_resolve_allowlist():
    assert hasattr(connectors, "GatewaySource"), "generic gateway connector missing"

    def handle(r):
        assert r.headers["Authorization"] == "Bearer client-token"
        if r.url.path == "/v1/search":
            assert json.loads(r.content) == {"query": "Test"}
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "title": "Test",
                            "name": "Test.2024.1080p",
                            "year": 2024,
                            "resolution": 1080,
                            "ref": "opaque-reference",
                            "path": "private-path",
                            "raw_url": "https://private.invalid",
                        }
                    ]
                },
            )
        assert json.loads(r.content) == {"ref": "opaque-reference"}
        return httpx.Response(200, json={"magnet": "magnet:?xt=urn:btih:" + "a" * 40})

    src = connectors.GatewaySource(
        {"url": "https://gateway.example", "token": "client-token"},
        httpx.Client(transport=httpx.MockTransport(handle)),
    )
    result = src.search("Test")
    assert "path" not in result[0] and "raw_url" not in result[0]
    assert src.resolve(result[0]).endswith("a" * 40)


@pytest.mark.parametrize("status", [401, 410, 429, 502])
def test_gateway_error_is_sanitized(status):
    assert hasattr(connectors, "GatewaySource")
    src = connectors.GatewaySource(
        {"url": "https://gateway.example", "token": "client-token"},
        httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(status, text="private endpoint secret"))
        ),
    )
    with pytest.raises(ValueError) as err:
        src.search("Test")
    assert "private endpoint" not in str(err.value)


def test_gateway_enforces_tls_and_has_no_upstream_config(tmp_path):
    store = Store(tmp_path)
    for config in [{"url": "http://gateway.example"}, {"url": "https://gateway.example", "root": "/private"}]:
        with pytest.raises(ValueError):
            store.save_connection({"kind": "gateway", "name": "Gateway", "config": config})


def test_gateway_web_api_and_edit_preserve_only_client_secret(tmp_path):
    from fastapi.testclient import TestClient

    from cinebridge.app import create_app

    app = create_app(tmp_path, worker=False)
    c = TestClient(app)
    body = {
        "name": "Cloud",
        "kind": "gateway",
        "config": {"url": "https://gateway.example", "token": "owner-client-secret"},
    }
    r = c.post("/api/connections", json=body)
    assert r.status_code == 200
    assert "owner-client-secret" not in r.text
    body.update(id=r.json()["id"], config={"url": "https://gateway.example"})
    assert c.post("/api/connections", json=body).status_code == 200
    saved = app.state.store.connection(body["id"], private=True)["config"]
    assert saved == {"url": "https://gateway.example", "token": "owner-client-secret"}
    body["config"]["root"] = "/private"
    assert c.post("/api/connections", json=body).status_code == 400


def test_public_gateway_seeded_once(tmp_path):
    from cinebridge.core import Store

    store = Store(tmp_path)
    store.seed_public_gateway("https://gateway.example")
    store.seed_public_gateway("https://gateway.example")
    gateways = [c for c in store.connections() if c["kind"] == "gateway"]
    assert len(gateways) == 1 and gateways[0]["config"]["url"] == "https://gateway.example"
    store.delete_connection(gateways[0]["id"])
    store.seed_public_gateway("https://gateway.example")
    assert not [c for c in store.connections() if c["kind"] == "gateway"]


def test_builtin_gateway_failover_and_fake_ip_proxy_fallback(monkeypatch):
    calls = []

    class FakeDirectClient:
        def stream(self, method, url, json=None, headers=None):
            calls.append(("direct", url))
            if "cue-api.nyork.cn" in url:
                raise httpx.ConnectError("blocked by ISP")
            return httpx.Client(
                transport=httpx.MockTransport(
                    lambda r: httpx.Response(
                        200,
                        json={"items": [{"title": "Dune 2", "name": "Dune.2.2160p", "ref": "ref-123456"}]},
                    )
                )
            ).stream(method, url, json=json, headers=headers)

    monkeypatch.setattr(connectors, "_PREFERRED_GATEWAY_BASE", "https://cue-api.nyork.cn")
    monkeypatch.setattr(connectors, "_classify_resolved_ip", lambda h: "")
    monkeypatch.setattr(connectors, "_discover_system_http_proxy", lambda allow_port_probe=False: "")
    src = connectors.GatewaySource({"url": "https://cue-api.nyork.cn"})
    src.http = FakeDirectClient()
    src._custom_http = False
    res = src.search("沙丘2")
    assert len(res) == 1 and res[0]["title"] == "Dune 2"
    assert calls[0][1].startswith("https://cue-api.nyork.cn/")
    assert calls[1][1].startswith("https://cue.mukicheung.com/")
    assert connectors._PREFERRED_GATEWAY_BASE == "https://cue.mukicheung.com"

    # Now simulate Clash Fake-IP (198.18.0.55): should immediately use proxy client
    proxy_calls = []

    class FakeProxyClient:
        def stream(self, method, url, json=None, headers=None):
            proxy_calls.append(("proxy", url))
            return httpx.Client(
                transport=httpx.MockTransport(
                    lambda r: httpx.Response(
                        200,
                        json={"items": [{"title": "Interstellar", "name": "Interstellar.2160p", "ref": "ref-999"}]},
                    )
                )
            ).stream(method, url, json=json, headers=headers)

    monkeypatch.setattr(connectors, "_classify_resolved_ip", lambda h: "fake_ip")
    monkeypatch.setattr(connectors, "_discover_system_http_proxy", lambda allow_port_probe=False: "http://127.0.0.1:7897")
    monkeypatch.setattr(connectors, "_get_proxy_client", lambda p, ua="": FakeProxyClient())
    src2 = connectors.GatewaySource({"url": "https://cue-api.nyork.cn"})
    src2.http = FakeDirectClient()
    src2._custom_http = False
    res2 = src2.search("星际穿越")
    assert len(res2) == 1 and res2[0]["title"] == "Interstellar"
    assert proxy_calls and proxy_calls[0][0] == "proxy"


def test_prowlarr_kind_and_engine(tmp_path):
    store = Store(tmp_path)
    c = store.save_connection(
        {
            "name": "Prowlarr",
            "kind": "prowlarr",
            "config": {"url": "http://192.168.1.2:9696", "token": "prowlarr-api-key"},
        }
    )
    assert c["has_token"] is True
    assert "prowlarr-api-key" not in json.dumps(c)
    adapter = Engine(store).source(store.connection(c["id"], private=True))
    assert type(adapter).__name__ == "ProwlarrSource"
    adapter.http.close()


def test_prowlarr_search_magnet_and_hash_resolve():
    assert hasattr(connectors, "ProwlarrSource")

    def handle(r):
        assert r.url.path == "/api/v1/search"
        assert r.url.host == "prowlarr.local"
        assert r.headers["X-Api-Key"] == "prowlarr-api-key"
        assert r.url.params["query"] == "Dune"
        assert r.url.params["type"] == "search"
        assert r.url.params["limit"] == "100"
        assert r.url.params["offset"] == "0"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "Dune.Part.Two.2024.2160p.WEB-DL.H265",
                        "size": 123456789,
                        "guid": "release-guid-1",
                        "magnetUrl": "magnet:?xt=urn:btih:" + "b" * 40,
                    },
                    {
                        "title": "Dune.2021.1080p.BluRay",
                        "size": 987654321,
                        "guid": "release-guid-2",
                        "infoHash": "c" * 40,
                    },
                    {"title": "Dune.Without.Magnet.2024", "guid": "release-guid-3"},
                ]
            },
        )

    src = connectors.ProwlarrSource(
        {"url": "http://prowlarr.local:9696/api/v1", "token": "prowlarr-api-key"},
        httpx.Client(transport=httpx.MockTransport(handle)),
    )
    result = src.search("Dune")
    assert len(result) == 2
    assert result[0]["title"] == "Dune Part Two"
    assert result[0]["year"] == 2024
    assert result[0]["resolution"] == 2160
    assert result[0]["size"] == 123456789
    assert result[0]["format"] == "torrent"
    assert result[0]["ref"] == "release-guid-1"
    assert src.resolve(result[0]).endswith("b" * 40)
    assert result[1]["ref"] == "release-guid-2"
    assert "btih:" + "c" * 40 in src.resolve(result[1])


def test_prowlarr_error_is_sanitized_and_config_is_strict(tmp_path):
    import pytest

    src = connectors.ProwlarrSource(
        {"url": "http://prowlarr.local:9696", "token": "bad"},
        httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(401, text="secret upstream detail"))
        ),
    )
    with pytest.raises(ValueError) as err:
        src.search("Test")
    assert "API Key" in str(err.value)
    assert "secret upstream" not in str(err.value)

    store = Store(tmp_path)
    for config in (
        {"url": "http://prowlarr.local:9696?token=oops", "token": "key"},
        {"url": "http://prowlarr.local:9696", "token": "key", "root": "/private"},
        {"url": "http://prowlarr.local:9696", "token": ""},
    ):
        with pytest.raises(ValueError):
            store.save_connection({"name": "Prowlarr", "kind": "prowlarr", "config": config})


def test_prowlarr_download_url_fallback_and_quality_fields():
    torrent = (
        b"d8:announce8:http://x4:infod6:lengthi1e4:name4:test12:piece lengthi16384e6:pieces20:"
        + b"a" * 20
        + b"ee"
    )
    requests = []

    def handle(r):
        requests.append(str(r.url))
        if r.url.path == "/api/v1/search":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Dune.2024.1080p.BluRay",
                            "size": 8000000000,
                            "guid": "download-guid",
                            "downloadUrl": "http://prowlarr.local:9696/dl/1.torrent",
                            "indexer": "ExampleIndexer",
                            "seeders": 42,
                            "leechers": 3,
                            "publishDate": "2026-12-30T10:00:00Z",
                        }
                    ]
                },
            )
        assert r.url.path == "/dl/1.torrent"
        assert r.headers["X-Api-Key"] == "prowlarr-api-key"
        return httpx.Response(200, content=torrent)

    src = connectors.ProwlarrSource(
        {"url": "http://prowlarr.local:9696", "token": "prowlarr-api-key"},
        httpx.Client(transport=httpx.MockTransport(handle)),
    )
    result = src.search("Dune")
    assert len(result) == 1
    assert result[0]["magnet"].startswith("magnet:?xt=urn:btih:")
    assert result[0]["indexer"] == "ExampleIndexer"
    assert result[0]["seeders"] == 42
    assert result[0]["leechers"] == 3
    assert result[0]["published_at"].startswith("2026-12-30")
    assert any(url.endswith("/dl/1.torrent") for url in requests)
