"""X_Cue tests: Docker bridge virtual IP filtering, real LAN URL extraction, and remote access gate."""

from __future__ import annotations

import json
import socket
import subprocess
import sys

import pytest
import uvicorn
from fastapi.testclient import TestClient

from cinebridge import app as app_mod
from cinebridge import cli as cli_mod
from cinebridge import core as core_mod
from cinebridge.app import REMOTE_COOKIE_NAME, create_app, is_external_request
from cinebridge.core import (
     detect_lan_ip,
    is_container_env,
    is_external_host,
    is_usable_lan_host,
)

MAG_DUNE = "magnet:?xt=urn:btih:" + "d2" * 20


def test_is_container_env_and_docker_bridge_ip_filtering(tmp_path, monkeypatch):
    no_file = tmp_path / "missing"
    plain_cgroup = tmp_path / "cgroup_host"
    plain_cgroup.write_text("0::/init.scope\n", encoding="utf-8")
    assert is_container_env(no_file, no_file, plain_cgroup) is False

    dockerenv = tmp_path / ".dockerenv"
    dockerenv.write_text("", encoding="utf-8")
    assert is_container_env(dockerenv, no_file, plain_cgroup) is True

    containerenv = tmp_path / ".containerenv"
    containerenv.write_text("", encoding="utf-8")
    assert is_container_env(no_file, containerenv, plain_cgroup) is True

    docker_cgroup = tmp_path / "cgroup_docker"
    docker_cgroup.write_text("0::/system.slice/docker-abcdef.scope\n", encoding="utf-8")
    assert is_container_env(no_file, no_file, docker_cgroup) is True

    class FakeSock:
        def __init__(self, ip: str):
            self._ip = ip

        def connect(self, addr):
            pass

        def getsockname(self):
            return (self._ip, 54321)

        def close(self):
            pass

    # 1) Inside Docker bridge (172.16.0.0/12 -> 172.18.0.2 / 172.17.0.3): filtered out to ""
    monkeypatch.setattr(core_mod, "is_container_env", lambda: True)
    monkeypatch.setattr(socket, "socket", lambda *a, **kw: FakeSock("172.18.0.2"))
    assert detect_lan_ip() == ""
    monkeypatch.setattr(socket, "socket", lambda *a, **kw: FakeSock("172.17.0.3"))
    assert detect_lan_ip() == ""

    # 2) Inside Docker with --network host (192.168.x.x or 10.x.x.x): preserved
    monkeypatch.setattr(socket, "socket", lambda *a, **kw: FakeSock("192.168.31.88"))
    assert detect_lan_ip() == "192.168.31.88"
    monkeypatch.setattr(socket, "socket", lambda *a, **kw: FakeSock("10.0.10.5"))
    assert detect_lan_ip() == "10.0.10.5"

    # 3) Native non-container host on corporate 172.16.x.x LAN: preserved
    monkeypatch.setattr(core_mod, "is_container_env", lambda: False)
    monkeypatch.setattr(socket, "socket", lambda *a, **kw: FakeSock("172.18.0.2"))
    assert detect_lan_ip() == "172.18.0.2"


def test_cli_serve_prints_container_guidance_when_bridge_ip_filtered(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(core_mod, "detect_lan_ip", lambda: "")
    monkeypatch.setattr(core_mod, "is_container_env", lambda: True)
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: None)
    monkeypatch.setattr(
        sys,
        "argv",
        ["cinebridge", "--data", str(tmp_path), "serve", "--host", "0.0.0.0", "--port", "8766"],
    )
    cli_mod.main()
    out = capsys.readouterr().out
    assert "X_Cue (本机) -> http://127.0.0.1:8766" in out
    assert "X_Cue (容器模式) -> 请在浏览器打开 http://<你的NAS局域网IP>:8766（请勿使用 172.17/18 等容器内部 IP）" in out


def test_compute_lan_url_extracts_real_lan_host_and_filters_container_ip(tmp_path, monkeypatch):
    monkeypatch.setattr(app_mod, "is_container_env", lambda: True)
    monkeypatch.setattr(app_mod, "detect_lan_ip", lambda: "")

    app = create_app(tmp_path, worker=False, use_default_source=False)
    client = TestClient(app)

    # Opened via real NAS LAN IP in Docker -> extracts http://192.168.31.88:8766
    r_lan = client.get("/api/cue/state", headers={"Host": "192.168.31.88:8766"})
    assert r_lan.status_code == 200
    assert r_lan.json()["lan_url"] == "http://192.168.31.88:8766"

    # Opened via Tailscale IP or Tailscale MagicDNS / single-label NAS hostname
    assert (
        client.get("/api/cue/state", headers={"Host": "100.90.12.34:8766"}).json()["lan_url"]
        == "http://100.90.12.34:8766"
    )
    assert (
        client.get("/api/cue/state", headers={"Host": "fnos:8766"}).json()["lan_url"]
        == "http://fnos:8766"
    )
    assert (
        client.get("/api/cue/state", headers={"Host": "nas.tail1234.ts.net"}).json()["lan_url"]
        == "http://nas.tail1234.ts.net"
    )

    # Trusted intranet HTTPS reverse proxy forwarding X-Forwarded-Host + X-Forwarded-Proto
    r_xfh = client.get(
        "/api/cue/state",
        headers={
            "Host": "127.0.0.1:8766",
            "X-Forwarded-Host": "fnos.lan:8443",
            "X-Forwarded-Proto": "https",
        },
    )
    assert r_xfh.json()["lan_url"] == "https://fnos.lan:8443"

    # Container virtual IP 172.18.0.2 or localhost in container mode -> returns "" (never misleads user)
    assert client.get("/api/cue/state", headers={"Host": "172.18.0.2:8766"}).json()["lan_url"] == ""
    assert client.get("/api/cue/state", headers={"Host": "localhost:8766"}).json()["lan_url"] == ""
    assert is_usable_lan_host("172.18.0.2", in_container=True) is False
    assert is_usable_lan_host("192.168.31.88", in_container=True) is True


def test_frontend_shortcut_url_prefers_window_origin_and_appends_endpoint(tmp_path):
    # Execute the actual frontend helper logic from app.js in Node to verify exact URL output
    from pathlib import Path

    js_src = (Path(__file__).resolve().parents[1] / "cinebridge" / "static" / "app.js").read_text(encoding="utf-8")
    start_idx = js_src.index("function isLoopbackHost(")
    end_idx = js_src.index("function snapshotSettingsFormDrafts(")
    snippet = js_src[start_idx:end_idx]

    probe_script = f"""
    let window = {{ location: {{ hostname: "192.168.31.88", origin: "http://192.168.31.88:8766" }} }};
    {snippet}
    const out1 = resolveLanShortcutUrl({{ lan_url: "http://172.18.0.2:8766" }});
    const out2 = resolveLanShortcutUrl({{ lan_url: "" }});
    window = {{ location: {{ hostname: "127.0.0.1", origin: "http://127.0.0.1:8766" }} }};
    const out3 = resolveLanShortcutUrl({{ lan_url: "http://192.168.31.88:8766" }});
    const out4 = resolveLanShortcutUrl({{ lan_url: "" }});
    console.log(JSON.stringify([out1, out2, out3, out4]));
    """
    proc = subprocess.run(["node", "-e", probe_script], capture_output=True, text=True, check=True)
    assert json.loads(proc.stdout.strip()) == [
        "http://192.168.31.88:8766/api/cue/shortcut",
        "http://192.168.31.88:8766/api/cue/shortcut",
        "http://192.168.31.88:8766/api/cue/shortcut",
        "",
    ]

    # Also verify server collapses duplicate /api/cue/shortcut/api/cue/shortcut seamlessly
    app = create_app(tmp_path, worker=False, use_default_source=False)
    app.state.store.cache_resource(
        {
            "title": "沙丘2",
            "name": "Dune.Part.Two.2024.2160p",
            "year": 2024,
            "resolution": 2160,
            "magnet": MAG_DUNE,
            "size": 100,
            "format": "magnet",
        },
        "import",
    )
    client = TestClient(app)
    r_dup = client.post("/api/cue/shortcut/api/cue/shortcut?format=text", json={"query": "沙丘2"})
    assert r_dup.status_code == 200
    assert MAG_DUNE in r_dup.text


def test_lan_and_tailscale_pass_without_password_while_external_is_blocked_403(tmp_path):
    assert is_external_host("localhost:8766") is False
    assert is_external_host("127.0.0.1:8766") is False
    assert is_external_host("192.168.31.88:8766") is False
    assert is_external_host("100.101.102.103:8766") is False
    assert is_external_host("fnos:8766") is False
    assert is_external_host("nas.local:8766") is False
    assert is_external_host("nas.lan") is False
    assert is_external_host("box.tail999.ts.net") is False
    assert is_external_host("cue.example.com") is True
    assert is_external_host("my-nas.fnos.net:8443") is True

    app = create_app(tmp_path, worker=False, use_default_source=False)
    lan_client = TestClient(app)

    # 1) Local / LAN / Tailscale requests pass with zero password
    for host in ("127.0.0.1:8766", "192.168.31.88:8766", "100.88.1.2:8766", "fnos:8766", "nas.local:8766", "nas.ts.net"):
        r = lan_client.get("/api/cue/state", headers={"Host": host})
        assert r.status_code == 200
        st = r.json()
        assert st["is_external_request"] is False
        assert st["remote_password_enabled"] is False

    # Intranet Nginx forwarding a private LAN client IP is still trusted LAN
    r_lan_proxy = lan_client.get(
        "/api/cue/state",
        headers={"Host": "nas.lan", "X-Forwarded-For": "192.168.31.55", "X-Real-IP": "192.168.31.55"},
    )
    assert r_lan_proxy.status_code == 200
    assert r_lan_proxy.json()["is_external_request"] is False

    # 2) External public visitors (when no password configured) hit 403 gate
    ext_direct_v4 = TestClient(app, client=("203.0.113.45", 52000))
    ext_direct_v6 = TestClient(app, client=("240e:3b0:1234::88", 52001))

    # Browser GET / -> 403 minimal Chinese HTML protection page
    r_html_v4 = ext_direct_v4.get("/", headers={"Host": "203.0.113.45:8766"})
    assert r_html_v4.status_code == 403
    assert "X_Cue · 外网访问已受保护" in r_html_v4.text
    assert "进入 设置 -&gt; 外网访问保护 设置你的个人访问密码" in r_html_v4.text

    r_html_v6 = ext_direct_v6.get("/")
    assert r_html_v6.status_code == 403

    # Reverse proxy with X-Forwarded-For (even with spoofed 127.0.0.1 prefix), CF-Ray, X-Real-IP, or external Host domain
    external_header_cases = [
        {"Host": "127.0.0.1:8766", "X-Forwarded-For": "127.0.0.1, 198.51.100.23"},
        {"Host": "127.0.0.1:8766", "X-Real-IP": "198.51.100.24"},
        {"Host": "127.0.0.1:8766", "CF-Connecting-IP": "198.51.100.25", "CF-Ray": "8abcdef-HKG"},
        {"Host": "cue.my-public-domain.com"},
        {"Host": "mybox.fnos.net:8443"},
    ]
    for hdrs in external_header_cases:
        r_page = lan_client.get("/", headers=hdrs)
        assert r_page.status_code == 403, f"Expected 403 HTML for {hdrs}"
        assert "外网访问已受保护" in r_page.text

        r_api = lan_client.get("/api/cue/state", headers=hdrs)
        assert r_api.status_code == 403, f"Expected 403 JSON for {hdrs}"
        body = r_api.json()
        assert body["auth_required"] is True
        assert body["password_configured"] is False
        assert "外网访问未开启" in body["detail"]

    # 3) Exemptions: /healthz, CLI Bearer admin.token, and demo_mode=True
    assert ext_direct_v4.get("/healthz").status_code == 200
    assert ext_direct_v4.get("/healthz").json()["ok"] is True

    cli_headers = {"Host": "cue.my-public-domain.com", "Authorization": f"Bearer {app.state.store.token}"}
    assert lan_client.get("/api/overview", headers=cli_headers).status_code == 200

    demo_app = create_app(tmp_path / "demo", demo_mode=True, use_default_source=False)
    demo_ext = TestClient(demo_app, client=("203.0.113.88", 53000))
    assert demo_ext.get("/", headers={"Host": "cue.mukicheung.com"}).status_code == 200
    assert demo_ext.get("/api/cue/state", headers={"Host": "cue.mukicheung.com"}).status_code == 200


def test_external_stranger_cannot_claim_initial_password(tmp_path):
    app = create_app(tmp_path, worker=False, use_default_source=False)
    ext_client = TestClient(app, client=("198.51.100.77", 54000))

    r_hijack = ext_client.post(
        "/api/cue/remote-access",
        json={"enabled": True, "password": "attacker-password"},
        headers={"Host": "cue.victim.com", "Origin": "https://cue.victim.com"},
    )
    assert r_hijack.status_code == 403
    assert app.state.store.has_remote_password() is False

    # Also barred via domain tunnel from localhost proxy
    proxy_client = TestClient(app)
    r_tunnel_hijack = proxy_client.post(
        "/api/cue/remote-access",
        json={"enabled": True, "password": "attacker-password"},
        headers={"Host": "cue.victim.com", "Origin": "https://cue.victim.com"},
    )
    assert r_tunnel_hijack.status_code == 403
    assert app.state.store.has_remote_password() is False


def test_lan_password_setup_external_401_unlock_cookie_rotation_and_shortcut_key(tmp_path):
    app = create_app(tmp_path, worker=False, use_default_source=False)
    store = app.state.store
    store.cache_resource(
        {
            "title": "星际穿越",
            "name": "Interstellar.2014.2160p.UHD.BluRay.x265",
            "year": 2014,
            "resolution": 2160,
            "magnet": MAG_DUNE,
            "size": 1000,
            "format": "magnet",
        },
        "import",
    )

    lan_client = TestClient(app)
    ext_client = TestClient(app, client=("198.51.100.10", 55000))
    ext_headers = {
        "Host": "cue.home-nas.com",
        "Origin": "https://cue.home-nas.com",
        "X-Forwarded-Proto": "https",
    }

    # Short password (< 4 chars) rejected with 400
    r_short = lan_client.post("/api/cue/remote-access", json={"enabled": True, "password": "123"})
    assert r_short.status_code == 400

    # Set valid personal password from LAN
    secret_pw = "Muki-2026"
    r_set = lan_client.post("/api/cue/remote-access", json={"enabled": True, "password": secret_pw})
    assert r_set.status_code == 200
    assert r_set.json()["remote_password_enabled"] is True

    # Verify PBKDF2-HMAC-SHA256 format & zero plaintext password in SQLite database
    pw_hash = store.get_setting("remote_password_hash")
    assert pw_hash.startswith("pbkdf2_sha256$")
    assert secret_pw.encode("utf-8") not in (tmp_path / "cinebridge.db").read_bytes()
    assert pw_hash not in json.dumps(lan_client.get("/api/cue/state").json())

    # External browser GET / without cookie -> 401 unlock HTML page (and auth.js loads cleanly)
    r_login_page = ext_client.get("/", headers={"Host": "cue.home-nas.com"})
    assert r_login_page.status_code == 401
    assert "www-authenticate" not in {k.lower() for k in r_login_page.headers}
    assert "解锁进入" in r_login_page.text
    assert "/static/auth.js" in r_login_page.text
    assert ext_client.get("/static/auth.js", headers={"Host": "cue.home-nas.com"}).status_code == 200

    # External /api/* without cookie -> 401 JSON
    r_unauth_api = ext_client.get("/api/cue/state", headers={"Host": "cue.home-nas.com"})
    assert r_unauth_api.status_code == 401
    assert r_unauth_api.json() == {
        "detail": "请先输入外网访问密码",
        "auth_required": True,
        "password_configured": True,
    }

    # Shortcut external call works with ?key=, X-Cue-Password, and Authorization: Bearer <password>
    assert (
        ext_client.post(
            "/api/cue/shortcut",
            json={"query": "星际穿越"},
            headers={"Host": "cue.home-nas.com", "Origin": "https://cue.home-nas.com"},
        ).status_code
        == 401
    )
    assert (
        ext_client.post(
            "/api/cue/shortcut?key=wrong-key",
            json={"query": "星际穿越"},
            headers={"Host": "cue.home-nas.com", "Origin": "https://cue.home-nas.com"},
        ).status_code
        == 401
    )
    r_sc_key = ext_client.post(
        f"/api/cue/shortcut?key={secret_pw}",
        json={"query": "星际穿越"},
        headers={"Host": "cue.home-nas.com", "Origin": "https://cue.home-nas.com"},
    )
    assert r_sc_key.status_code == 200 and r_sc_key.json()["ok"] is True

    r_sc_hdr = ext_client.post(
        "/api/cue/shortcut",
        json={"query": "星际穿越"},
        headers={
            "Host": "cue.home-nas.com",
            "Origin": "https://cue.home-nas.com",
            "X-Cue-Password": secret_pw,
        },
    )
    assert r_sc_hdr.status_code == 200 and r_sc_hdr.json()["ok"] is True

    r_sc_bearer = ext_client.post(
        "/api/cue/shortcut",
        json={"query": "星际穿越"},
        headers={
            "Host": "cue.home-nas.com",
            "Origin": "https://cue.home-nas.com",
            "Authorization": f"Bearer {secret_pw}",
        },
    )
    assert r_sc_bearer.status_code == 200 and r_sc_bearer.json()["ok"] is True

    # Wrong login password -> 401
    r_bad_login = ext_client.post("/api/auth/login", json={"password": "bad-pw"}, headers=ext_headers)
    assert r_bad_login.status_code == 401
    assert r_bad_login.json()["detail"] == "访问密码不正确"

    # Correct login password over HTTPS -> sets HttpOnly; SameSite=lax; Secure cookie
    r_ok_login = ext_client.post(
        "https://cue.home-nas.com/api/auth/login",
        json={"password": secret_pw},
        headers={"Origin": "https://cue.home-nas.com"},
    )
    assert r_ok_login.status_code == 200
    assert r_ok_login.json() == {"ok": True}
    set_cookie_hdr = r_ok_login.headers.get("set-cookie", "")
    assert REMOTE_COOKIE_NAME in set_cookie_hdr
    assert "HttpOnly" in set_cookie_hdr
    assert "SameSite=lax" in set_cookie_hdr
    assert "Secure" in set_cookie_hdr

    # External client with session cookie now accesses SPA & API seamlessly
    r_authed_home = ext_client.get("https://cue.home-nas.com/")
    assert r_authed_home.status_code == 200
    assert "想看电影？X_Cue 一下就好" in r_authed_home.text

    r_authed_state = ext_client.get("https://cue.home-nas.com/api/cue/state")
    assert r_authed_state.status_code == 200
    assert r_authed_state.json()["remote_password_enabled"] is True
    assert r_authed_state.json()["is_external_request"] is True

    # LAN remains 100% passwordless even after password is enabled
    assert lan_client.get("/api/cue/state").status_code == 200

    # Resetting password from LAN (without needing old password) rotates secret & immediately invalidates old cookie!
    r_rotate = lan_client.post("/api/cue/remote-access", json={"enabled": True, "password": "New-Pass-8888"})
    assert r_rotate.status_code == 200
    assert ext_client.get("https://cue.home-nas.com/api/cue/state").status_code == 401
    assert ext_client.get("https://cue.home-nas.com/").status_code == 401

    # Re-login with new password, then test logout & disable remote access
    assert (
        ext_client.post(
            "https://cue.home-nas.com/api/auth/login",
            json={"password": "New-Pass-8888"},
            headers={"Origin": "https://cue.home-nas.com"},
        ).status_code
        == 200
    )
    assert ext_client.get("https://cue.home-nas.com/api/cue/state").status_code == 200

    r_logout = ext_client.post(
        "https://cue.home-nas.com/api/auth/logout",
        headers={"Origin": "https://cue.home-nas.com"},
    )
    assert r_logout.status_code == 200
    assert ext_client.get("https://cue.home-nas.com/api/cue/state").status_code == 401

    # Disable remote access from LAN -> external returns to 403 blocked state
    assert lan_client.post("/api/cue/remote-access", json={"enabled": False}).status_code == 200
    assert ext_client.get("https://cue.home-nas.com/").status_code == 403


def test_login_brute_force_rate_limit_cooldown_and_recovery(tmp_path, monkeypatch):
    fake_now = [1_800_000_000.0]
    monkeypatch.setattr(app_mod.time, "time", lambda: fake_now[0])

    app = create_app(tmp_path, worker=False, use_default_source=False)
    lan_client = TestClient(app)
    lan_client.post("/api/cue/remote-access", json={"enabled": True, "password": "Correct-Password"})

    brute_client = TestClient(app, client=("203.0.113.199", 56000))
    hdrs = {"Host": "cue.home.example", "Origin": "http://cue.home.example"}

    # 8 consecutive wrong attempts -> 401 each, triggering 60s lock on the 8th failure
    for i in range(8):
        # Attempt to spoof X-Forwarded-For on direct public connection must NOT bypass per-IP counter
        spoof_hdrs = {**hdrs, "X-Forwarded-For": f"198.51.100.{i + 1}"}
        resp = brute_client.post("/api/auth/login", json={"password": "wrong"}, headers=spoof_hdrs)
        assert resp.status_code == 401

    # 9th attempt (even with the CORRECT password!) during 60s cooldown -> 429
    r_locked = brute_client.post("/api/auth/login", json={"password": "Correct-Password"}, headers=hdrs)
    assert r_locked.status_code == 429
    assert "密码错误次数过多，请 1 分钟后再试" in r_locked.json()["detail"]

    # Another innocent external IP is unaffected
    other_ext = TestClient(app, client=("203.0.113.200", 56001))
    assert (
        other_ext.post("/api/auth/login", json={"password": "Correct-Password"}, headers=hdrs).status_code == 200
    )

    # Advance clock past 60s cooldown -> brute_client can now login with correct password
    fake_now[0] += 61.0
    r_recovered = brute_client.post("/api/auth/login", json={"password": "Correct-Password"}, headers=hdrs)
    assert r_recovered.status_code == 200
    assert r_recovered.json() == {"ok": True}


@pytest.mark.parametrize(
    ("client_addr", "headers", "expected"),
    [
        (("127.0.0.1", 1000), {"Host": "127.0.0.1:8766"}, False),
        (("192.168.1.20", 1000), {"Host": "192.168.1.10:8766"}, False),
        (("100.75.10.2", 1000), {"Host": "my-nas.tail12.ts.net"}, False),
        (("fd7a:115c:a1e0::1", 1000), {"Host": "[fd7a:115c:a1e0::2]:8766"}, False),
        (("203.0.113.9", 1000), {"Host": "192.168.1.10:8766"}, True),
        (("127.0.0.1", 1000), {"Host": "cue.public.org"}, True),
        (("127.0.0.1", 1000), {"Host": "127.0.0.1:8766", "CF-Ray": "9000-SJC"}, True),
    ],
)
def test_is_external_request_unit_matrix(client_addr, headers, expected):
    from starlette.requests import Request as StarletteRequest

    raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()]
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": raw_headers,
        "client": client_addr,
    }
    req = StarletteRequest(scope)
    assert is_external_request(req) is expected
