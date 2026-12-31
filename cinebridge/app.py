import base64
import contextlib
import hashlib
import hmac
import json
import os
import posixpath
import re
import tempfile
import threading
import time
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.requests import ClientDisconnect

from . import __version__
from .cd2 import CD2
from .connectors import (
    DEFAULT_QUALITY_PREF,
    ProwlarrSource,
    _split_bilingual_segment,
    choose_candidate,
    extract_douban_user_id,
    fetch_poster,
    is_valid_douban_uid,
    parse_release,
)
from .core import (
    REMOTE_SESSION_TTL,
    VIEWER_IP_CTX,
    Store,
    acquire_instance_lock,
    clean_folder_title,
    detect_lan_ip,
    extract_viewer_ip,
    is_container_env,
    is_external_host,
    is_safe_user_error,
    is_trusted_proxy_ip,
    is_usable_lan_host,
    magnet_hash,
    normalize_cloud_path,
    normalize_magnet,
    parse_host_header,
    torrent_magnet,
)
from .featured import (
    fetch_anilist_image,
    fetch_douban_image,
    fetch_simkl_image,
    valid_anilist_image_rel,
    valid_douban_image_rel,
    valid_simkl_image_token,
)
from .mikan import fetch_mikan_image, render_mikan_embed, valid_mikan_image_rel
from .tracker_stats import fetch_tracker_stats
from .engine import DEFAULT_PUBLIC_GATEWAY, DRIVE_KINDS, Engine
from .xunlei import XunleiDirect


class DemoModeBlocked(Exception):
    """Raised when a mutating or private endpoint is invoked on the public demo site."""


REMOTE_COOKIE_NAME = "cue_remote_session"
AUTH_MAX_ATTEMPTS = 8
AUTH_COOLDOWN_SECONDS = 60.0
AUTH_WINDOW_SECONDS = 300.0
_DUP_SHORTCUT_RE = re.compile(r"^(?:/api/cue/shortcut){2,}$")
_DUP_SHORTCUT_BYTES_RE = re.compile(rb"^(?:/api/cue/shortcut){2,}$")


def is_external_request(request: Request) -> bool:
    client_ip = (request.client.host if request.client else "") or ""
    if not is_trusted_proxy_ip(client_ip):
        return True
    if (request.headers.get("cf-ray") or "").strip() or (request.headers.get("cf-connecting-ip") or "").strip():
        return True
    for hdr_name in ("true-client-ip", "x-real-ip", "x-forwarded-for"):
        raw_val = (request.headers.get(hdr_name) or "").strip()
        if not raw_val:
            continue
        parts = [p.strip().strip("[]") for p in raw_val.split(",") if p.strip()]
        if not parts or any(not is_trusted_proxy_ip(p) for p in parts):
            return True
    if is_external_host(request.headers.get("host", "")):
        return True
    return False


_GATE_BASE_CSS = """
:root {
  color-scheme: light dark;
  --font: "Source Han Sans SC", "思源黑体", "PingFang SC", -apple-system, BlinkMacSystemFont, sans-serif;
  --bg: #0c0c0e;
  --card: #16161a;
  --border: rgba(255, 255, 255, 0.1);
  --ink: #f5f5f7;
  --sub: rgba(245, 245, 247, 0.68);
  --muted: rgba(245, 245, 247, 0.46);
  --input-bg: rgba(255, 255, 255, 0.06);
  --input-border: rgba(255, 255, 255, 0.14);
  --blue: #0071e3;
  --blue-hover: #0077ed;
  --danger: #ff453a;
  --shadow: 0 24px 64px rgba(0, 0, 0, 0.46);
}
@media (prefers-color-scheme: light) {
  :root {
    --bg: #f5f5f7;
    --card: #ffffff;
    --border: rgba(0, 0, 0, 0.08);
    --ink: #1d1d1f;
    --sub: #515154;
    --muted: #86868b;
    --input-bg: #f5f5f7;
    --input-border: rgba(0, 0, 0, 0.14);
    --danger: #d70015;
    --shadow: 0 18px 48px rgba(0, 0, 0, 0.08);
  }
}
*, *::before, *::after { box-sizing: border-box; }
html, body { height: 100%; margin: 0; }
body {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: var(--bg);
  color: var(--ink);
  font-family: var(--font);
  -webkit-font-smoothing: antialiased;
}
.card {
  width: min(440px, 100%);
  padding: 36px 32px 32px;
  border-radius: 22px;
  background: var(--card);
  border: 1px solid var(--border);
  box-shadow: var(--shadow);
}
.brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
  margin-bottom: 20px;
}
.brand svg { width: 22px; height: 22px; flex: none; }
.brand-arc { fill: none; stroke: currentColor; stroke-width: 3.1; stroke-linecap: round; }
.brand-play { fill: currentColor; }
h1 {
  margin: 0 0 12px;
  font-size: 22px;
  line-height: 1.3;
  font-weight: 600;
  letter-spacing: -0.01em;
}
p {
  margin: 0;
  font-size: 14.5px;
  line-height: 1.65;
  color: var(--sub);
}
.path-pill {
  display: inline-block;
  padding: 1px 7px;
  margin: 0 2px;
  border-radius: 6px;
  background: var(--input-bg);
  border: 1px solid var(--border);
  color: var(--ink);
  font-size: 13px;
  font-weight: 500;
}
form {
  margin-top: 22px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
input[type="password"] {
  width: 100%;
  height: 44px;
  padding: 0 14px;
  border-radius: 12px;
  border: 1px solid var(--input-border);
  background: var(--input-bg);
  color: var(--ink);
  font: inherit;
  font-size: 16px;
  outline: none;
  transition: border-color 0.2s ease;
}
input[type="password"]:focus {
  border-color: var(--blue);
}
button {
  height: 44px;
  padding: 0 18px;
  border: 0;
  border-radius: 12px;
  background: var(--blue);
  color: #ffffff;
  font: inherit;
  font-size: 15px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.2s ease, opacity 0.2s ease;
}
button:hover { background: var(--blue-hover); }
button:disabled { opacity: 0.55; cursor: not-allowed; }
.err {
  font-size: 13px;
  line-height: 1.45;
  color: var(--danger);
}
.err[hidden] { display: none !important; }
.foot {
  margin-top: 18px;
  font-size: 12.5px;
  color: var(--muted);
}
"""

_BRAND_SVG = (
    '<div class="brand" aria-label="X_Cue">'
    '<svg viewBox="0 0 36 36" aria-hidden="true">'
    '<path class="brand-arc" d="M15.5 8.5a9.5 9.5 0 1 0 0 19" />'
    '<path class="brand-play" d="m19.5 11.5 10 6.5-10 6.5z" />'
    "</svg>"
    "<span>X_Cue</span>"
    "</div>"
)


def _render_external_blocked_html() -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover" />
    <title>X_Cue · 外网访问已受保护</title>
    <link rel="icon" href="/static/icon.svg" type="image/svg+xml" />
    <style>{_GATE_BASE_CSS}</style>
  </head>
  <body>
    <main class="card">
      {_BRAND_SVG}
      <h1>X_Cue · 外网访问已受保护</h1>
      <p>X_Cue 是基于 Cue 二次开发的个人私有影音工具，默认仅在家庭局域网与 Tailscale 内免密使用。如需通过公网或域名远程访问，请先在局域网打开 X_Cue，进入 设置 -&gt; 外网访问保护 设置你的个人访问密码。</p>
      <p class="foot">家庭局域网与 Tailscale 设备直连不受影响，打开即用。</p>
    </main>
  </body>
</html>"""


def _render_external_login_html() -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover" />
    <title>X_Cue · 外网访问验证</title>
    <link rel="icon" href="/static/icon.svg" type="image/svg+xml" />
    <style>{_GATE_BASE_CSS}</style>
  </head>
  <body>
    <main class="card">
      {_BRAND_SVG}
      <h1>输入个人访问密码</h1>
      <p>当前正通过外部网络访问你的私有 X_Cue 实例，验证密码后将在本设备保持 30 天登录。</p>
      <form id="cue-unlock-form" action="/api/auth/login" method="post">
        <input
          id="cue-password"
          type="password"
          name="password"
          placeholder="输入个人访问密码"
          autocomplete="current-password"
          aria-label="个人访问密码"
          autofocus
          required
        />
        <p id="cue-auth-error" class="err" role="alert" hidden></p>
        <button id="cue-unlock-btn" type="submit">解锁进入</button>
      </form>
    </main>
    <script src="/static/auth.js" defer></script>
  </body>
</html>"""


_UI_NOISE_RE = re.compile(
    r"^(?:\d{1,2}:\d{2}|\d{1,3}%|4G|5G|LTE|Wi-?Fi|中国移动|中国联通|中国电信|"
    r"想看|看过|在看|豆瓣评分|豆瓣电影|选集|简介|评论|弹幕|关注|已关注|收藏|分享|转发|点赞|"
    r"展开|收起|打开\s*App|立即观看|全屏|倍速|高清|超清|蓝光|搜索|返回|首页|我的|设置|"
    r"IMAX|HDR|HDR10\+?|Dolby\s*Vision|杜比视界|杜比全景声|预告|预告片|演职员|剧照|短评|影评)$",
    re.I,
)
_NUMERIC_TITLE_RE = re.compile(r"^(?:(?:18|19|20)\d{2}|\d{1,3}(?:-\d{1,3}){1,2}|300|24|9)$")


def _looks_like_binary_media(raw_bytes: bytes, content_type: str = "") -> bool:
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct.startswith(("image/", "video/", "audio/")) or ct == "application/octet-stream":
        return True
    head = raw_bytes[:32]
    if not head:
        return False
    if head.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"BM")):
        return True
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return True
    if len(head) >= 12 and head[4:8] == b"ftyp" and head[8:12] in (
        b"heic",
        b"heix",
        b"mif1",
        b"msf1",
        b"avif",
    ):
        return True
    return b"\x00" in raw_bytes[:512]


def extract_shortcut_candidates(query: str = "", text: str = "") -> list[str]:
    candidates: list[str] = []
    seen: set[str] = set()

    def _push(val: str, trusted: bool = False) -> None:
        s = re.sub(r"\s+", " ", (val or "")).strip(" \t\r\n·•|/-_—:：\"'“”‘’《》【】[]()")
        if not (1 <= len(s) <= 64):
            return
        if _UI_NOISE_RE.fullmatch(s):
            return
        if re.fullmatch(r"[\d\W_]+", s):
            if not re.search(r"\d", s):
                return
            if re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?|\d{1,3}%", s):
                return
            if not (trusted or _NUMERIC_TITLE_RE.fullmatch(s)):
                return
        low = s.lower()
        if low.startswith(("content-type", "content-disposition", "--boundary", "boundary=")):
            return
        if any(
            bad in s
            for bad in ("http://", "https://", "magnet:?", "豆瓣评分", "人评价", "快捷指令", "截屏", "识别")
        ):
            return
        k = s.casefold()
        if k not in seen:
            seen.add(k)
            candidates.append(s)

    if query and query.strip():
        for m in re.finditer(r"《([^《》]{1,64})》", query):
            _push(m.group(1), trusted=True)
        _push(query.strip(), trusted=True)

    raw_text = (text or "").strip()
    if raw_text:
        for m in re.finditer(r"《([^《》]{1,64})》", raw_text):
            _push(m.group(1), trusted=True)
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
        for ln in lines:
            clean_ln = re.sub(r"\s*[（(](?:19|20)\d{2}[)）]\s*$", "", ln).strip()
            if re.match(r"^(?:19|20)\d{2}\s*[/|｜]", clean_ln):
                continue
            clean_ln = re.split(r"\s+[|｜/]\s+|\s+豆瓣\s*\d", clean_ln)[0].strip()
            if re.search(r"[。！？；，,]{2,}|@\w+", clean_ln):
                continue
            bilingual_pairs = _split_bilingual_segment(clean_ln)
            if bilingual_pairs:
                zh_p, en_p = bilingual_pairs[0]
                if 1 <= len(zh_p) <= 28:
                    _push(zh_p)
                if 2 <= len(en_p) <= 60:
                    _push(en_p)
            if 2 <= len(clean_ln) <= 36 or (
                len(clean_ln) == 1 and "\u4e00" <= clean_ln <= "\u9fff"
            ):
                _push(clean_ln)
    return candidates[:8]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Connection(Model):
    id: str | None = None
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["alist", "json", "cd2", "gateway", "prowlarr", "xunlei"]
    config: dict[str, str]
    enabled: bool = True


class ProwlarrConnect(Model):
    url: str = Field(min_length=1, max_length=512)
    token: str = Field(default="", max_length=512)
    name: str = Field(default="Prowlarr", max_length=100)
    connection_id: str | None = None


class LocalizationRetry(Model):
    mode: Literal["failed", "pending", "clear_failed"] = "failed"


class PlaylistOrderBody(Model):
    item_ids: list[str] = Field(default_factory=list, max_length=500)


class XunleiBatchDelete(Model):
    task_ids: list[str] = Field(default_factory=list, max_length=100)


class CueModeBody(Model):
    mode: Literal["xunlei", "magnet"]
    setup_done: bool = True


class CueQualityBody(Model):
    quality_pref: Literal["auto", "1080p", "1080p_only"]


class MikanSubscriptionBody(Model):
    input: str = Field(min_length=1, max_length=1000)
    name: str = Field(default="", max_length=100)
    auto_download: bool = True
    download_existing: bool = False
    target: Literal["movie", "tv", "anime"] = "anime"
    subgroup_name: str = Field(default="", max_length=100)


class MikanSubscriptionUpdate(Model):
    enabled: bool | None = None
    auto_download: bool | None = None
    name: str | None = Field(default=None, max_length=100)


class MikanSettingsBody(Model):
    auto_download: bool


class CueDoubanBody(Model):
    input: str = Field(min_length=1, max_length=1000)
    enabled: bool = True


class ShortcutBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    query: str = Field(default="", max_length=300)
    text: str = Field(default="", max_length=20000)
    auto_enqueue: bool = True


class Import(Model):
    title: str = Field(min_length=1, max_length=200)
    magnet: str = Field(default="", max_length=16384)
    torrent: str = Field(default="", max_length=12 * 1024 * 1024)
    year: int | None = Field(default=None, ge=1880, le=2200)


class Task(Model):
    resource_id: str
    downloader_id: str = ""
    target: Literal["", "movie", "tv", "anime"] = ""


class TmdbTokenBody(Model):
    token: str = Field(default="", max_length=4096)


class PlaylistBody(Model):
    name: str = Field(min_length=1, max_length=40)


class TorrentStatsBody(Model):
    info_hashes: list[str] = Field(default_factory=list, max_length=48)


class PlaylistItemBody(Model):
    title: str = Field(min_length=1, max_length=200)
    year: int | None = Field(default=None, ge=1880, le=2200)
    poster: str = Field(default="", max_length=512)
    query: str = Field(default="", max_length=200)
    monitor: bool = False
    auto_download: bool = False


class PlaylistMonitorBody(Model):
    monitor: bool | None = None
    auto_download: bool | None = None


class FeaturedDetailBody(Model):
    title: str = Field(min_length=1, max_length=200)
    original_title: str = Field(default="", max_length=200)
    english_title: str = Field(default="", max_length=200)
    native_title: str = Field(default="", max_length=200)
    year: int | None = Field(default=None, ge=1880, le=2200)
    source: str = Field(default="", max_length=40)
    format: str = Field(default="", max_length=40)
    search_titles: list[str] = Field(default_factory=list, max_length=10)


class RetryOptions(Model):
    confirm_not_submitted: bool = False


class AuthLoginBody(Model):
    password: str = Field(default="", max_length=256)


class RemoteAccessBody(Model):
    enabled: bool
    password: str = Field(default="", max_length=256)


class Subscription(Model):
    id: str | None = None
    name: str = Field(min_length=1, max_length=100)
    user_id: str = Field(min_length=1, max_length=80)
    statuses: list[Literal["wish", "do", "collect"]] = Field(default=["wish"], min_length=1, max_length=3)
    auto_download: bool = False
    import_history: bool = False
    downloader_id: str = ""
    enabled: bool = True

    @field_validator("user_id")
    @classmethod
    def _check_uid(cls, v: str) -> str:
        if not is_valid_douban_uid(v):
            raise ValueError("豆瓣用户 ID 格式不正确")
        return v


def create_app(
    directory=None,
    worker=True,
    use_default_source: bool | None = None,
    demo_mode: bool | None = None,
):
    is_demo = (
        demo_mode
        if demo_mode is not None
        else os.environ.get("CUE_DEMO_MODE", "").strip().lower() in ("1", "true", "yes")
    )
    if is_demo:
        worker = False
    store = Store(
        directory or os.environ.get("CINEBRIDGE_DATA", Path.home() / ".local/share/cinebridge"),
        demo_mode=is_demo,
    )
    # Optional zero-config bootstrap from environment variables for Docker / fnOS deployments.
    env_src_url = (os.environ.get("CUE_SOURCE_URL") or "").strip()
    if not is_demo and env_src_url and not [c for c in store.connections() if c["kind"] not in DRIVE_KINDS]:
        env_kind = (os.environ.get("CUE_SOURCE_KIND") or "gateway").strip().lower()
        if env_kind in ("gateway", "alist", "json"):
            cfg = {"url": env_src_url}
            if os.environ.get("CUE_SOURCE_TOKEN"):
                cfg["token"] = os.environ["CUE_SOURCE_TOKEN"].strip()
            if env_kind == "alist":
                cfg["root"] = os.environ.get("CUE_SOURCE_ROOT", "/").strip() or "/"
            try:
                store.save_connection({"id": "env-source", "name": "默认片源", "kind": env_kind, "config": cfg, "enabled": True})
            except Exception:
                pass

    no_default = os.environ.get("CUE_NO_DEFAULT_SOURCE", "").strip() == "1"
    if no_default:
        default_gw = ""
    elif (
        use_default_source is True
        or (use_default_source is None and (worker or is_demo))
        or os.environ.get("CUE_DEFAULT_GATEWAY")
    ):
        default_gw = (os.environ.get("CUE_DEFAULT_GATEWAY") or DEFAULT_PUBLIC_GATEWAY).strip()
    else:
        default_gw = ""

    engine = Engine(store, default_gateway=default_gw)

    def _guard_demo():
        if is_demo:
            raise DemoModeBlocked(
                "当前为在线体验站（可直接搜片与复制 4K 磁力）；如需连接 NAS 迅雷与豆瓣自动追更，请把它们部署到你自己的飞牛 NAS 或电脑"
            )

    @asynccontextmanager
    async def lifespan(app):
        thread = None
        lockfile = None
        if worker:
            lockfile = acquire_instance_lock(store.directory / "worker.lock")
            thread = threading.Thread(target=engine.run, daemon=True, name="cinebridge-worker")
            thread.start()
        yield
        engine.stop()
        if thread:
            thread.join(timeout=3)
        if lockfile:
            lockfile.close()

    app = FastAPI(
        title="X_Cue", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.state.store, app.state.engine = store, engine
    auth_guard_lock = threading.Lock()
    auth_failures: dict[str, dict[str, float | int]] = {}
    app.state.auth_failures = auth_failures
    static = Path(__file__).parent / "static"

    def _auth_client_key(request: Request) -> str:
        client_ip = (request.client.host if request.client else "") or "unknown"
        if not is_trusted_proxy_ip(client_ip):
            return client_ip
        viewer = extract_viewer_ip(client_ip, request.headers.get("x-forwarded-for", ""))
        if viewer:
            return viewer
        for hdr_name in ("cf-connecting-ip", "true-client-ip", "x-real-ip"):
            val = (request.headers.get(hdr_name) or "").split(",")[0].strip().strip("[]")
            if val:
                return val
        return client_ip

    def _auth_is_locked(ip_key: str) -> bool:
        now = time.time()
        with auth_guard_lock:
            entry = auth_failures.get(ip_key)
            if not entry:
                return False
            locked_until = float(entry.get("locked_until", 0.0))
            if locked_until > now:
                return True
            if locked_until > 0.0 or now - float(entry.get("last_fail", 0.0)) > AUTH_WINDOW_SECONDS:
                auth_failures.pop(ip_key, None)
            return False

    def _auth_record_failure(ip_key: str) -> None:
        now = time.time()
        with auth_guard_lock:
            if len(auth_failures) >= 1024 and ip_key not in auth_failures:
                stale_keys = [
                    k
                    for k, v in auth_failures.items()
                    if float(v.get("locked_until", 0.0)) <= now
                    and now - float(v.get("last_fail", 0.0)) > AUTH_WINDOW_SECONDS
                ]
                for k in stale_keys or list(auth_failures.keys())[:256]:
                    auth_failures.pop(k, None)
            entry = auth_failures.get(ip_key)
            if not entry or now - float(entry.get("last_fail", 0.0)) > AUTH_WINDOW_SECONDS:
                entry = {"count": 0, "locked_until": 0.0, "last_fail": now}
                auth_failures[ip_key] = entry
            count = int(entry.get("count", 0)) + 1
            entry["last_fail"] = now
            if count >= AUTH_MAX_ATTEMPTS:
                entry["count"] = 0
                entry["locked_until"] = now + AUTH_COOLDOWN_SECONDS
            else:
                entry["count"] = count

    def _auth_clear_failures(ip_key: str) -> None:
        with auth_guard_lock:
            auth_failures.pop(ip_key, None)

    def _is_https_request(request: Request) -> bool:
        if request.url.scheme == "https":
            return True
        client_ip = (request.client.host if request.client else "") or ""
        if is_trusted_proxy_ip(client_ip):
            xfp = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
            if xfp == "https":
                return True
        return False

    def _set_remote_session_cookie(response: Response, request: Request) -> None:
        tok = store.sign_remote_session()
        response.set_cookie(
            key=REMOTE_COOKIE_NAME,
            value=tok,
            max_age=REMOTE_SESSION_TTL,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request),
            path="/",
        )

    def _extract_bearer_token(request: Request) -> str:
        auth_hdr = (request.headers.get("authorization") or "").strip()
        if auth_hdr[:7].lower() == "bearer ":
            return auth_hdr[7:].strip()
        return ""

    def _has_valid_admin_token(request: Request) -> bool:
        if is_demo or not store.token:
            return False
        bearer = _extract_bearer_token(request)
        if not bearer:
            return False
        return hmac.compare_digest(bearer.encode("utf-8"), store.token.encode("utf-8"))

    def _has_valid_remote_cookie(request: Request) -> bool:
        raw_cookie = (request.cookies.get(REMOTE_COOKIE_NAME) or "").strip()
        return bool(raw_cookie) and store.verify_remote_session(raw_cookie)

    def _extract_shortcut_password(request: Request) -> str:
        q_key = (request.query_params.get("key") or "").strip()
        if q_key:
            return q_key
        h_pw = (request.headers.get("x-cue-password") or "").strip()
        if h_pw:
            return h_pw
        return _extract_bearer_token(request)

    def _is_same_origin(request: Request, origin: str) -> bool:
        sfs = (request.headers.get("sec-fetch-site") or "").strip().lower()
        if sfs and sfs not in ("same-origin", "none"):
            return False
        parsed = urlsplit(origin)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        o_host = parsed.hostname.lower()
        o_port = parsed.port or (443 if parsed.scheme == "https" else 80)

        def _norm_netloc(raw_host: str, default_scheme: str) -> tuple[str, int]:
            u = urlsplit(f"{default_scheme}://{raw_host.strip()}")
            h = (u.hostname or "").lower()
            p = u.port or (443 if default_scheme == "https" else 80)
            return h, p

        req_host = (request.headers.get("host") or "").strip()
        if req_host:
            rh, rp = _norm_netloc(req_host, parsed.scheme)
            if (o_host, o_port) == (rh, rp):
                return True

        client_ip = (request.client.host if request.client else "") or ""
        if is_trusted_proxy_ip(client_ip):
            xfh = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
            xfp = (request.headers.get("x-forwarded-proto") or parsed.scheme).split(",")[0].strip().lower()
            if xfh:
                fh, fp = _norm_netloc(xfh, xfp if xfp in ("http", "https") else parsed.scheme)
                if o_host == fh and (o_port == fp or ":" not in xfh):
                    return True
        return False

    class _CollapseSlashesMiddleware:
        def __init__(self, asgi_app):
            self.app = asgi_app

        async def __call__(self, scope, receive, send):
            if scope.get("type") == "http":
                raw_path = scope.get("path", "")
                norm_path = re.sub(r"/+", "/", raw_path) if "//" in raw_path else raw_path
                if _DUP_SHORTCUT_RE.fullmatch(norm_path):
                    norm_path = "/api/cue/shortcut"
                if norm_path != raw_path:
                    scope = dict(scope)
                    scope["path"] = norm_path
                    if "raw_path" in scope and isinstance(scope["raw_path"], (bytes, bytearray)):
                        rp_bytes = bytes(scope["raw_path"])
                        q_idx = rp_bytes.find(b"?")
                        p_part = rp_bytes[:q_idx] if q_idx >= 0 else rp_bytes
                        q_part = rp_bytes[q_idx:] if q_idx >= 0 else b""
                        norm_p_bytes = re.sub(rb"/+", b"/", p_part)
                        if _DUP_SHORTCUT_BYTES_RE.fullmatch(norm_p_bytes):
                            norm_p_bytes = b"/api/cue/shortcut"
                        scope["raw_path"] = norm_p_bytes + q_part
            await self.app(scope, receive, send)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        client_ip = (request.client.host if request.client else "") or ""
        viewer_ip = extract_viewer_ip(client_ip, request.headers.get("x-forwarded-for", ""))
        ctx_tok = VIEWER_IP_CTX.set(viewer_ip)
        response: Response | None = None
        try:
            req_path = request.url.path
            if req_path.startswith("/api/"):
                origin = request.headers.get("origin")
                if origin and not _is_same_origin(request, origin):
                    response = JSONResponse({"detail": "不允许跨站请求"}, status_code=403)
                elif request.method in ("POST", "PUT", "PATCH"):
                    size = 0
                    chunks = []
                    try:
                        async for chunk in request.stream():
                            size += len(chunk)
                            if size > 12 * 1024 * 1024:
                                if (
                                    req_path == "/api/cue/shortcut"
                                    and (request.query_params.get("format") or "").strip().lower() == "text"
                                ):
                                    response = Response(
                                        "发送内容过大，请在快捷指令中先提取屏幕文字后再试",
                                        media_type="text/plain; charset=utf-8",
                                    )
                                else:
                                    response = JSONResponse({"detail": "请求过大"}, status_code=413)
                                break
                            chunks.append(chunk)
                    except ClientDisconnect:
                        return Response(status_code=499)
                    if response is None:
                        request._body = b"".join(chunks)

            if (
                response is None
                and not is_demo
                and req_path not in ("/healthz", "/api/auth/login", "/api/auth/logout", "/static/auth.js", "/static/icon.svg")
                and is_external_request(request)
                and not _has_valid_admin_token(request)
            ):
                if not store.has_remote_password():
                    if req_path.startswith("/api/"):
                        response = JSONResponse(
                            {
                                "detail": "外网访问未开启，请先在局域网设置页设置个人访问密码",
                                "auth_required": True,
                                "password_configured": False,
                            },
                            status_code=403,
                        )
                    else:
                        response = HTMLResponse(_render_external_blocked_html(), status_code=403)
                elif not _has_valid_remote_cookie(request):
                    authed_via_shortcut_key = False
                    if req_path == "/api/cue/shortcut":
                        cand_pw = _extract_shortcut_password(request)
                        if cand_pw:
                            ip_key = _auth_client_key(request)
                            if _auth_is_locked(ip_key):
                                response = JSONResponse(
                                    {"detail": "密码错误次数过多，请 1 分钟后再试"},
                                    status_code=429,
                                )
                            elif store.check_remote_password(cand_pw):
                                _auth_clear_failures(ip_key)
                                authed_via_shortcut_key = True
                            else:
                                _auth_record_failure(ip_key)
                                response = JSONResponse(
                                    {
                                        "detail": "访问密码不正确",
                                        "auth_required": True,
                                        "password_configured": True,
                                    },
                                    status_code=401,
                                )
                    if response is None and not authed_via_shortcut_key:
                        if req_path.startswith("/api/"):
                            response = JSONResponse(
                                {
                                    "detail": "请先输入外网访问密码",
                                    "auth_required": True,
                                    "password_configured": True,
                                },
                                status_code=401,
                            )
                        else:
                            response = HTMLResponse(_render_external_login_html(), status_code=401)

            if response is None:
                response = await call_next(request)
        finally:
            VIEWER_IP_CTX.reset(ctx_tok)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        req_p = request.url.path
        if req_p.startswith("/api/mikan/page/"):
            response.headers["X-Frame-Options"] = "SAMEORIGIN"
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                "img-src 'self' data: https://mikanime.tv https://*.mikanime.tv; "
                "font-src 'self' data:; connect-src 'none'; frame-src 'none'; "
                "frame-ancestors 'self'; base-uri 'none'; form-action 'none'"
            )
        else:
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
            )
        if (
            req_p.startswith("/api/posters/")
            or req_p.startswith("/static/posters/")
            or req_p.startswith("/api/featured/image/")
        ) and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=604800"
        elif req_p.startswith("/static/") and req_p.endswith((".js", ".css", ".svg")) and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=86400"
        elif req_p.startswith("/api/mikan/page/") and response.status_code == 200:
            response.headers["Cache-Control"] = "private, max-age=300"
        else:
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(DemoModeBlocked)
    async def demo_blocked_error(request, exc):
        return JSONResponse({"detail": str(exc), "demo_mode": True}, status_code=403)

    @app.exception_handler(ValueError)
    async def validation_error(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # Framework defaults echo invalid input, potentially including supplied credentials.
        return JSONResponse({"detail": "参数格式不正确，请检查必填字段和输入类型"}, status_code=422)

    @app.get("/healthz")
    def health():
        return {"ok": True, "status": "ok", "app": "X_Cue", "version": __version__, "demo_mode": is_demo}

    @app.post("/api/auth/login")
    def auth_login(body: AuthLoginBody, request: Request):
        _guard_demo()
        if not store.has_remote_password():
            return JSONResponse(
                {
                    "detail": "外网访问未开启，请先在局域网设置页设置个人访问密码",
                    "auth_required": True,
                    "password_configured": False,
                },
                status_code=403,
            )
        ip_key = _auth_client_key(request)
        if _auth_is_locked(ip_key):
            return JSONResponse({"detail": "密码错误次数过多，请 1 分钟后再试"}, status_code=429)
        if not store.check_remote_password(body.password):
            _auth_record_failure(ip_key)
            return JSONResponse({"detail": "访问密码不正确"}, status_code=401)
        _auth_clear_failures(ip_key)
        resp = JSONResponse({"ok": True})
        _set_remote_session_cookie(resp, request)
        return resp

    @app.post("/api/auth/logout")
    def auth_logout():
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(key=REMOTE_COOKIE_NAME, path="/")
        return resp

    @app.get("/api/overview")
    def overview():
        if is_demo:
            return {
                "counts": {},
                "connections": [],
                "subscriptions": 0,
                "events": [],
                "worker": {"enabled": False, "last_tick": 0, "message": ""},
                "demo_mode": True,
            }
        return {
            "counts": dict(Counter(t["status"] for t in store.tasks())),
            "connections": store.connections(),
            "subscriptions": len(store.subscriptions()),
            "events": store.events(),
            "worker": {"enabled": worker, "last_tick": engine.last_tick, "message": engine.worker_error},
        }

    @app.get("/api/connections")
    def connections():
        return [] if is_demo else store.connections()

    @app.post("/api/connections")
    def connection_save(body: Connection):
        _guard_demo()
        payload = body.model_dump(exclude_none=True)
        cfg = dict(payload.get("config", {}))
        if body.kind == "xunlei":
            if set(cfg) - {"url", "account", "root", "download_path", "auto_category", "min_free_gb"}:
                raise ValueError("不支持的迅雷配置字段")
            if not str(cfg.get("url", "")).strip():
                raise ValueError("请填写官方迅雷客户端的本地地址")
            adapter_cfg = {
                key: cfg[key]
                for key in ("url", "download_path", "auto_category", "min_free_gb")
                if key in cfg
            }
            adapter = XunleiDirect(adapter_cfg)
            try:
                info = adapter.user_info()
                cfg["url"] = adapter.base_url
                cfg["account"] = info["account"]
                if "download_path" in cfg:
                    cfg["download_path"] = info.get("download_path") or ""
                if "auto_category" in cfg:
                    cfg["auto_category"] = "1" if adapter.auto_category else ""
                if "min_free_gb" in cfg:
                    cfg["min_free_gb"] = f"{adapter.min_free_gb:g}"
            finally:
                adapter.close()
            cfg["root"] = "/"
        else:
            if set(cfg) - {"url", "token", "root", "strip_prefix", "username", "password"}:
                raise ValueError("不支持的连接配置字段")
            if body.kind == "cd2":
                if not str(cfg.get("root", "")).strip().startswith("/"):
                    raise ValueError("请填写 CD2 内的完整入库路径")
                cfg["root"] = normalize_cloud_path(cfg["root"], default="/")
        payload["config"] = cfg
        with engine.lock:
            return store.save_connection(payload)

    @app.delete("/api/connections/{cid}")
    def connection_delete(cid: str):
        _guard_demo()
        with engine.lock:
            store.delete_connection(cid)
        return {"ok": True}

    @app.post("/api/connections/{cid}/test")
    def connection_test(cid: str):
        _guard_demo()
        c = store.connection(cid, private=True)
        if not c or c.get("broken"):
            raise ValueError("连接不存在或凭据已损坏，请重新保存配置")
        adapter = None
        try:
            if c["kind"] == "xunlei":
                adapter = XunleiDirect(c["config"])
                info = adapter.user_info()
                quota = (
                    "不限"
                    if info.get("quota_unlimited")
                    else f"剩余 {max(0, int(info.get('quota_limit', 0)) - int(info.get('quota_usage', 0)))}"
                )
                directory = f"，下载到 {info['download_path']}" if info.get("download_path") else ""
                return {
                    "ok": True,
                    "message": f"已连上迅雷（{info['account']} · {info['device']}），今日任务配额：{quota}{directory}",
                }
            if c["kind"] == "cd2":
                adapter = CD2(c["config"])
                entries = adapter.ls(c["config"].get("root", "/"))
                return {"ok": True, "message": f"目录可读，共 {len(entries)} 个条目；写入能力在下载时验证"}
            if c["kind"] == "prowlarr":
                adapter = ProwlarrSource(c["config"])
                info = adapter.probe()
                return {
                    "ok": True,
                    "message": (
                        f"已连上 Prowlarr，启用索引器 {info['enabled_indexers']}/{info['total_indexers']}"
                    ),
                    "probe": info,
                }
            adapter = engine.source(c)
            adapter.search("__cinebridge_connection_test__")
            return {"ok": True, "message": "资源源可访问"}
        except Exception as exc:
            msg = str(exc) if is_safe_user_error(exc) else "连接测试失败，请检查网络与登录状态"
            raise ValueError(msg) from None
        finally:
            if adapter:
                if hasattr(adapter, "close"):
                    adapter.close()
                elif hasattr(adapter, "http"):
                    adapter.http.close()

    @app.post("/api/prowlarr/connect")
    def prowlarr_connect(body: ProwlarrConnect):
        """One-click save + probe for a self-hosted Prowlarr connection."""
        _guard_demo()
        existing = None
        if body.connection_id:
            existing = store.connection(body.connection_id, private=True)
            if not existing or existing.get("kind") != "prowlarr":
                raise ValueError("要更新的 Prowlarr 连接不存在")
        token = str(body.token or "").strip()
        if not token and existing:
            token = str((existing.get("config") or {}).get("token") or "").strip()
        if not token:
            raise ValueError("请填写 Prowlarr API Key")
        base_url = str(body.url or "").strip().rstrip("/")
        if not base_url:
            raise ValueError("请填写 Prowlarr 地址")
        adapter = ProwlarrSource({"url": base_url, "token": token})
        try:
            info = adapter.probe()
        finally:
            adapter.close()
        name = str(body.name or "").strip() or (existing.get("name") if existing else "") or "Prowlarr"
        payload = {
            "name": name[:100],
            "kind": "prowlarr",
            "config": {"url": base_url, "token": token},
            "enabled": True,
        }
        if existing:
            payload["id"] = existing["id"]
        with engine.lock:
            saved = store.save_connection(payload)
        return {
            "ok": True,
            "message": (
                f"Prowlarr 已接入，启用索引器 {info['enabled_indexers']}/{info['total_indexers']}"
            ),
            "connection": store.connection(saved["id"]),
            "probe": info,
        }

    @app.get("/api/search")
    def search(q: str = "", alt: str = "", force: bool = False):
        q_clean = q.strip()
        if not 1 <= len(q_clean) <= 100:
            raise ValueError("请输入 1 至 100 字的关键词")
        alternates = []
        for value in str(alt or "").split("|"):
            text = value.strip()
            if text and len(text) <= 100 and text not in alternates:
                alternates.append(text)
        if alternates:
            return engine.search(q_clean, alternates[:4], force=force)
        return engine.search(q_clean, force=force)

    @app.post("/api/torrent/stats")
    def torrent_stats(body: TorrentStatsBody):
        stats = fetch_tracker_stats(body.info_hashes)
        return {"stats": stats, "source": "open.tracker.cl", "approximate": True}

    @app.post("/api/import")
    def import_resource(body: Import):
        _guard_demo()
        if body.torrent:
            try:
                magnet = torrent_magnet(base64.b64decode(body.torrent, validate=True))
            except Exception:
                raise ValueError("种子文件无效或暂不支持") from None
        else:
            magnet, _ = normalize_magnet(body.magnet)
        item = dict(
            parse_release(body.title),
            raw_title=body.title.strip(),
            magnet=magnet,
            size=0,
            format="magnet",
        )
        if body.year:
            item["year"] = body.year
        return store.cache_resource(item, "import")

    @app.post("/api/resources/{rid}/resolve")
    def resolve_resource(rid: str):
        try:
            mag = engine.resolve(rid)
            return {"magnet": mag, "info_hash": magnet_hash(mag)}
        except Exception as exc:
            if is_safe_user_error(exc):
                raise ValueError(str(exc)) from None
            raise ValueError("资源解析失败，请检查资源源和种子格式") from None

    @app.get("/api/tasks")
    def tasks():
        return [] if is_demo else store.tasks()

    @app.post("/api/tasks")
    def task_create(body: Task):
        _guard_demo()
        try:
            task = engine.enqueue_resource(body.resource_id, body.downloader_id, target=body.target)
            engine.wake()
            return task
        except Exception as exc:
            if is_safe_user_error(exc):
                raise ValueError(str(exc)) from None
            raise ValueError("无法创建任务，请检查资源和下载连接") from None

    @app.delete("/api/tasks/{tid}")
    def task_delete(tid: str):
        _guard_demo()
        with engine.lock:
            store.delete_task(tid)
        return {"ok": True}

    @app.post("/api/tasks/{tid}/{action}")
    def task_action(tid: str, action: Literal["cancel", "retry"], body: RetryOptions | None = None):
        _guard_demo()
        woke = False
        with engine.lock:
            task = store.task(tid)
            if not task:
                raise ValueError("任务不存在")
            if action == "retry" and task["status"] in ("failed", "cancelled"):
                store.update_task(tid, status="queued", progress=0, message="已安排重新提交")
                woke = True
            elif (
                action == "retry" and task["status"] == "needs_review" and body and body.confirm_not_submitted
            ):
                store.update_task(tid, status="queued", progress=0, message="用户已核对远端无此任务，安排重新提交")
                woke = True
            elif action == "cancel" and task["status"] == "queued":
                store.update_task(tid, status="cancelled", message="已取消本地待提交任务")
                store.release_watchlist_task(tid)
            else:
                raise ValueError("当前状态不允许此操作；已提交的任务请在官方迅雷客户端或下载端中处理")
            updated = store.task(tid)
        if woke:
            engine.wake()
        return updated

    @app.post("/api/tasks/cancel-queued")
    def tasks_cancel_queued():
        _guard_demo()
        cancelled = 0
        with engine.lock:
            for task in store.tasks():
                if task.get("status") != "queued":
                    continue
                store.update_task(task["id"], status="cancelled", message="批量取消了本地待提交任务")
                store.release_watchlist_task(task["id"])
                cancelled += 1
        return {"ok": True, "cancelled": cancelled}

    @app.post("/api/tasks/retry-failed")
    def tasks_retry_failed():
        _guard_demo()
        retried = 0
        with engine.lock:
            for task in store.tasks():
                if task.get("status") != "failed":
                    continue
                store.update_task(task["id"], status="queued", progress=0, message="批量重试，已重新排队")
                retried += 1
        if retried:
            engine.wake()
        return {"ok": True, "retried": retried}

    @app.get("/api/xunlei/download-dirs")
    def xunlei_download_dirs():
        _guard_demo()
        conn = _active_xunlei_connection()
        if not conn:
            raise ValueError("请先连接迅雷")
        adapter = XunleiDirect(conn["config"])
        try:
            rows = adapter.download_dirs()
            return {
                "ok": True,
                "connection_id": conn["id"],
                "download_path": conn["config"].get("download_path", ""),
                "auto_category": bool(conn["config"].get("auto_category")),
                "min_free_gb": adapter.min_free_gb,
                "dirs": rows,
            }
        finally:
            adapter.close()

    @app.get("/api/xunlei/tasks")
    def xunlei_tasks():
        _guard_demo()
        conn = _active_xunlei_connection()
        if not conn:
            raise ValueError("请先连接迅雷")
        adapter = XunleiDirect(conn["config"])
        try:
            rows = adapter.download_tasks()
        finally:
            adapter.close()
        _attach_xunlei_speeds(conn["id"], rows)
        return {"ok": True, "connection_id": conn["id"], "tasks": rows}

    @app.post("/api/xunlei/tasks/batch-delete")
    def xunlei_tasks_batch_delete(body: XunleiBatchDelete):
        _guard_demo()
        conn = _active_xunlei_connection()
        if not conn:
            raise ValueError("请先连接迅雷")
        task_ids = list(dict.fromkeys(str(item or "").strip() for item in body.task_ids if str(item or "").strip()))
        if not task_ids:
            raise ValueError("请选择要删除的迅雷任务")
        adapter = XunleiDirect(conn["config"])
        deleted = 0
        failed = []
        hashes = []
        try:
            for task_id in task_ids:
                try:
                    removed = adapter.delete_remote_task(task_id)
                except Exception:
                    failed.append(task_id)
                    continue
                deleted += 1
                info_hash = str(removed.get("info_hash") or "").lower()
                if info_hash:
                    hashes.append(info_hash)
        finally:
            adapter.close()
        cancelled_local = 0
        if hashes:
            wanted = set(hashes)
            with engine.lock:
                for task in store.tasks():
                    if (
                        task.get("downloader_id") == conn["id"]
                        and str(task.get("info_hash") or "").lower() in wanted
                        and task.get("status") not in ("completed", "cancelled")
                    ):
                        store.update_task(task["id"], status="cancelled", message="已从迅雷批量删除任务")
                        store.release_watchlist_task(task["id"])
                        cancelled_local += 1
        return {
            "ok": True,
            "deleted": deleted,
            "failed": failed,
            "cancelled_local": cancelled_local,
        }

    @app.delete("/api/xunlei/tasks/{task_id}")
    def xunlei_task_delete(task_id: str):
        _guard_demo()
        conn = _active_xunlei_connection()
        if not conn:
            raise ValueError("请先连接迅雷")
        adapter = XunleiDirect(conn["config"])
        try:
            removed = adapter.delete_remote_task(task_id)
        finally:
            adapter.close()
        info_hash = str(removed.get("info_hash") or "").lower()
        cancelled_local = 0
        if info_hash:
            with engine.lock:
                for task in store.tasks():
                    if (
                        task.get("downloader_id") == conn["id"]
                        and str(task.get("info_hash") or "").lower() == info_hash
                        and task.get("status") not in ("completed", "cancelled")
                    ):
                        store.update_task(task["id"], status="cancelled", message="已从迅雷删除任务")
                        store.release_watchlist_task(task["id"])
                        cancelled_local += 1
        return {"ok": True, "task": removed, "cancelled_local": cancelled_local}

    @app.get("/api/library")
    def library():
        return [] if is_demo else [t for t in store.tasks() if t["status"] == "completed"]

    @app.get("/api/library/browse")
    def browse_library(connection_id: str, path: str = ""):
        _guard_demo()
        c = store.connection(connection_id, private=True)
        if not c or c["kind"] != "cd2" or not c["enabled"]:
            raise ValueError("片库浏览仅支持 CD2；迅雷模式请在官方迅雷客户端查看下载目录")
        root = posixpath.normpath(c["config"].get("root", "/"))
        requested = posixpath.normpath(path or root)
        if requested != root and not requested.startswith(root.rstrip("/") + "/"):
            raise ValueError("只能浏览已配置的片库目录")
        adapter = CD2(c["config"])
        try:
            items = adapter.ls(requested)
            items = sorted(items, key=lambda f: (not f["is_dir"], f["name"].casefold()))
            return {
                "path": requested,
                "root": root,
                "parent": posixpath.dirname(requested) if requested != root else "",
                "items": items,
            }
        except Exception:
            raise ValueError("片库暂时无法读取，请检查 CD2 连接") from None
        finally:
            adapter.close()

    @app.get("/api/subscriptions")
    def subscriptions():
        return [] if is_demo else store.subscriptions()

    @app.post("/api/subscriptions")
    def subscription_save(body: Subscription):
        _guard_demo()
        with engine.lock:
            if body.auto_download:
                c = store.connection(body.downloader_id)
                if not c or c["kind"] not in DRIVE_KINDS or not c["enabled"]:
                    raise ValueError("自动下载需要已启用的迅雷或 CD2 连接")
            if body.id:
                old = store.subscription(body.id)
                if not old:
                    raise ValueError("订阅不存在")
                if old["user_id"] != body.user_id or set(old["statuses"]) != set(body.statuses):
                    raise ValueError("变更账号或片单范围请新建订阅，避免混用历史基线")
            return store.save_subscription(body.model_dump(exclude_none=True))

    @app.post("/api/subscriptions/{sid}/sync")
    def subscription_sync(sid: str):
        _guard_demo()
        engine.sync(sid)
        return store.subscription(sid)

    @app.get("/api/watchlist")
    def watchlist():
        if is_demo:
            return []
        out = []
        for row in store.watchlist():
            cover = row.pop("cover", "")
            row["poster"] = f"/api/posters/{row['subject_id']}" if cover else None
            out.append(row)
        return out

    @app.get("/api/playlists")
    def playlists():
        return [] if is_demo else store.custom_playlists()

    @app.post("/api/playlists")
    def playlist_create(body: PlaylistBody):
        _guard_demo()
        return store.create_custom_playlist(body.name)

    @app.post("/api/playlists/{list_id}")
    def playlist_rename(list_id: str, body: PlaylistBody):
        _guard_demo()
        return store.rename_custom_playlist(list_id, body.name)

    @app.delete("/api/playlists/{list_id}")
    def playlist_delete(list_id: str):
        _guard_demo()
        store.delete_custom_playlist(list_id)
        return {"ok": True}

    @app.post("/api/playlists/{list_id}/items")
    def playlist_item_add(list_id: str, body: PlaylistItemBody):
        _guard_demo()
        item = store.add_custom_playlist_item(
            list_id,
            body.title,
            body.year,
            body.poster,
            body.query,
            monitor=body.monitor,
            auto_download=body.auto_download,
        )
        if body.monitor or body.auto_download:
            engine.trigger_search_async()
        return item

    @app.post("/api/playlists/{list_id}/order")
    def playlist_reorder(list_id: str, body: PlaylistOrderBody):
        _guard_demo()
        return store.reorder_custom_playlist_items(list_id, body.item_ids)

    @app.post("/api/playlists/{list_id}/items/{item_id}/monitor")
    def playlist_item_monitor(list_id: str, item_id: str, body: PlaylistMonitorBody):
        _guard_demo()
        item = store.set_custom_playlist_item_monitor(
            list_id, item_id, monitor=body.monitor, auto_download=body.auto_download
        )
        if item.get("monitor"):
            engine.trigger_search_async()
        return item

    @app.delete("/api/playlists/{list_id}/items/{item_id}")
    def playlist_item_remove(list_id: str, item_id: str):
        _guard_demo()
        store.remove_custom_playlist_item(list_id, item_id)
        return {"ok": True}

    @app.post("/api/watchlist/watch-all")
    def watchlist_watch_all():
        _guard_demo()
        with engine.lock:
            updated = store.watch_all_baseline()
        engine.trigger_search_async()
        return {"ok": True, "updated": updated}

    @app.post("/api/watchlist/{wid}/watch")
    def watchlist_watch_one(wid: str):
        _guard_demo()
        with engine.lock:
            row = store.watch_item(wid)
        cover = row.pop("cover", "")
        row["poster"] = f"/api/posters/{row['subject_id']}" if cover else None
        engine.trigger_search_async()
        return row

    poster_dir = store.directory / "posters"
    poster_guard = threading.Lock()
    poster_locks: dict[str, threading.Lock] = {}
    poster_failures: dict[str, float] = {}
    poster_sem = threading.BoundedSemaphore(4)
    poster_fail_ttl = 60.0

    def image_type(data):
        if data[:3] == b"\xff\xd8\xff":
            return "image/jpeg"
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return "image/png"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return "image/gif"
        return None

    def poster_response(path: Path) -> FileResponse | None:
        try:
            if not path.is_file() or path.stat().st_size <= 16:
                path.unlink(missing_ok=True)
                return None
            with open(path, "rb") as f:
                head = f.read(16)
            mtype = image_type(head)
            if not mtype:
                path.unlink(missing_ok=True)
                return None
            return FileResponse(path, media_type=mtype)
        except OSError:
            return None

    def _poster_lock(subject_id: str) -> threading.Lock:
        with poster_guard:
            lock = poster_locks.get(subject_id)
            if lock is None:
                if len(poster_locks) >= 512:
                    idle = [k for k, lk in poster_locks.items() if not lk.locked()]
                    for k in idle[:256]:
                        poster_locks.pop(k, None)
                lock = threading.Lock()
                poster_locks[subject_id] = lock
            return lock

    @app.get("/api/posters/{subject_id}")
    def poster(subject_id: str):
        if not re.fullmatch(r"[0-9]{1,20}", subject_id):
            return JSONResponse({"detail": "海报不存在"}, status_code=404)
        path = poster_dir / f"{subject_id}.jpg"
        cached_resp = poster_response(path)
        if cached_resp is not None:
            return cached_resp
        now = time.time()
        with poster_guard:
            fail_ts = poster_failures.get(subject_id, 0.0)
            if fail_ts and now - fail_ts < poster_fail_ttl:
                return JSONResponse({"detail": "海报暂时无法获取"}, status_code=502)

        with _poster_lock(subject_id):
            cached_resp = poster_response(path)
            if cached_resp is not None:
                return cached_resp
            now = time.time()
            with poster_guard:
                fail_ts = poster_failures.get(subject_id, 0.0)
                if fail_ts and now - fail_ts < poster_fail_ttl:
                    return JSONResponse({"detail": "海报暂时无法获取"}, status_code=502)
            cover = store.watchlist_cover(subject_id)
            if not cover:
                return JSONResponse({"detail": "海报不存在"}, status_code=404)
            if not poster_sem.acquire(timeout=2.0):
                return JSONResponse({"detail": "海报请求繁忙，请稍后重试"}, status_code=503)
            try:
                data = fetch_poster(cover)
                if not image_type(data):
                    raise ValueError("海报格式不正确")
            except Exception:
                with poster_guard:
                    if len(poster_failures) >= 512:
                        cutoff = time.time() - poster_fail_ttl
                        stale = [k for k, ts in poster_failures.items() if ts <= cutoff]
                        for k in stale or list(poster_failures.keys())[:128]:
                            poster_failures.pop(k, None)
                    poster_failures[subject_id] = time.time()
                return JSONResponse({"detail": "海报暂时无法获取"}, status_code=502)
            finally:
                poster_sem.release()
            poster_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd, tmp = tempfile.mkstemp(dir=poster_dir, suffix=".part")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                    f.flush()
                    try:
                        os.fsync(f.fileno())
                    except OSError:
                        pass
                os.replace(tmp, path)
            except Exception:
                Path(tmp).unlink(missing_ok=True)
                raise
            with poster_guard:
                poster_failures.pop(subject_id, None)
            final_resp = poster_response(path)
            return final_resp or JSONResponse({"detail": "海报暂时无法获取"}, status_code=502)

    featured_image_dir = store.directory / "featured_images"

    def _featured_image_response(cache_path: Path, cache_key: str, fetcher):
        cached_resp = poster_response(cache_path)
        if cached_resp is not None:
            return cached_resp
        now = time.time()
        with poster_guard:
            fail_ts = poster_failures.get(cache_key, 0.0)
            if fail_ts and now - fail_ts < poster_fail_ttl:
                return JSONResponse({"detail": "精选图片暂时无法获取"}, status_code=502)
        with _poster_lock(cache_key):
            cached_resp = poster_response(cache_path)
            if cached_resp is not None:
                return cached_resp
            now = time.time()
            with poster_guard:
                fail_ts = poster_failures.get(cache_key, 0.0)
                if fail_ts and now - fail_ts < poster_fail_ttl:
                    return JSONResponse({"detail": "精选图片暂时无法获取"}, status_code=502)
            if not poster_sem.acquire(timeout=2.0):
                return JSONResponse({"detail": "图片请求繁忙，请稍后重试"}, status_code=503)
            try:
                data = fetcher()
                if not image_type(data):
                    raise ValueError("图片格式不正确")
            except Exception:
                with poster_guard:
                    if len(poster_failures) >= 512:
                        cutoff = time.time() - poster_fail_ttl
                        stale = [key for key, ts in poster_failures.items() if ts <= cutoff]
                        for key in stale or list(poster_failures.keys())[:128]:
                            poster_failures.pop(key, None)
                    poster_failures[cache_key] = time.time()
                return JSONResponse({"detail": "精选图片暂时无法获取"}, status_code=502)
            finally:
                poster_sem.release()
            cache_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd, tmp = tempfile.mkstemp(dir=cache_path.parent, suffix=".part")
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    with contextlib.suppress(OSError):
                        os.fsync(handle.fileno())
                os.replace(tmp, cache_path)
            except Exception:
                Path(tmp).unlink(missing_ok=True)
                raise
            with poster_guard:
                poster_failures.pop(cache_key, None)
            final_resp = poster_response(cache_path)
            return final_resp or JSONResponse({"detail": "精选图片暂时无法获取"}, status_code=502)

    @app.get("/api/featured/image/anilist/{rel:path}")
    def featured_anilist_image(rel: str):
        if not valid_anilist_image_rel(rel):
            return JSONResponse({"detail": "图片不存在"}, status_code=404)
        cache_path = featured_image_dir / "anilist" / rel
        return _featured_image_response(cache_path, f"anilist:{rel}", lambda: fetch_anilist_image(rel))

    @app.get("/api/featured/image/simkl/{kind}/{token:path}")
    def featured_simkl_image(kind: str, token: str):
        if kind not in ("poster", "fanart") or not valid_simkl_image_token(token):
            return JSONResponse({"detail": "图片不存在"}, status_code=404)
        cache_path = featured_image_dir / "simkl" / kind / token
        return _featured_image_response(
            cache_path,
            f"simkl:{kind}:{token}",
            lambda: fetch_simkl_image(kind, token),
        )

    @app.get("/api/featured/image/douban/{rel:path}")
    def featured_douban_image(rel: str):
        if not valid_douban_image_rel(rel):
            return JSONResponse({"detail": "图片不存在"}, status_code=404)
        cache_path = featured_image_dir / "douban" / rel
        return _featured_image_response(
            cache_path,
            f"douban:{rel}",
            lambda: fetch_douban_image(rel),
        )

    @app.get("/api/mikan/image/{rel:path}")
    def mikan_poster_image(rel: str):
        if not valid_mikan_image_rel(rel):
            return JSONResponse({"detail": "图片不存在"}, status_code=404)
        cache_path = featured_image_dir / "mikan" / rel
        return _featured_image_response(cache_path, f"mikan:{rel}", lambda: fetch_mikan_image(rel))

    def _active_drive(conns_list=None):
        all_conns = conns_list if conns_list is not None else store.connections()
        conns = [c for c in all_conns if c["kind"] in DRIVE_KINDS and c["enabled"]]
        xunleis = [c for c in conns if c["kind"] == "xunlei"]
        return xunleis[0] if xunleis else (conns[0] if conns else None)

    def _active_xunlei_connection():
        for conn in store.connections(private=True):
            if conn["kind"] == "xunlei" and conn["enabled"]:
                return conn
        return None

    xunlei_speed_samples: dict[tuple[str, str], tuple[float, float, int]] = {}

    def _attach_xunlei_speeds(connection_id: str, tasks: list[dict]) -> None:
        """Derive speed/ETA from progress samples; Xunlei's task list has no speed field."""
        now = time.time()
        seen: set[tuple[str, str]] = set()
        for task in tasks:
            task.setdefault("speed_bps", None)
            task.setdefault("eta_seconds", None)
            task_id = str(task.get("id") or "")
            if not task_id:
                continue
            key = (connection_id, task_id)
            seen.add(key)
            status = task.get("status")
            progress = task.get("progress")
            size = int(task.get("file_size") or 0)
            if status == "downloading" and progress is not None and size > 0:
                downloaded = size * float(progress) / 100.0
                previous = xunlei_speed_samples.get(key)
                if previous and now - previous[0] >= 0.5:
                    elapsed = now - previous[0]
                    speed = max(0.0, (downloaded - previous[1]) / elapsed)
                    task["speed_bps"] = round(speed)
                    if speed > 0:
                        task["eta_seconds"] = max(0, round((size - downloaded) / speed))
                    elif downloaded >= size:
                        task["eta_seconds"] = 0
                xunlei_speed_samples[key] = (now, downloaded, size)
            elif status == "finished":
                task["speed_bps"] = 0
                task["eta_seconds"] = 0
                xunlei_speed_samples.pop(key, None)
            elif status == "paused":
                task["speed_bps"] = 0
                xunlei_speed_samples.pop(key, None)
        for key in [k for k in xunlei_speed_samples if k[0] == connection_id and k not in seen]:
            xunlei_speed_samples.pop(key, None)

    shortcut_file = Path(__file__).parent / "shortcuts" / "cue.shortcut"
    lan_ip_cache: dict[str, object] = {"ts": 0.0, "ip": ""}

    def _compute_lan_url(request: Request | None) -> str:
        if is_demo:
            return ""
        in_container = is_container_env()
        if request is not None:
            client_ip = (request.client.host if request.client else "") or ""
            trusted_proxy = is_trusted_proxy_ip(client_ip)
            base_scheme = request.url.scheme if request.url.scheme in ("http", "https") else "http"
            xfp = (
                (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
                if trusted_proxy
                else ""
            )
            eff_scheme = xfp if xfp in ("http", "https") else base_scheme
            candidates: list[tuple[str, str]] = []
            if trusted_proxy:
                xfh = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
                if xfh:
                    candidates.append((xfh, eff_scheme))
            req_host = (request.headers.get("host") or "").strip()
            if req_host:
                candidates.append((req_host, eff_scheme))
            for cand_raw, cand_scheme in candidates:
                h_name, h_port = parse_host_header(cand_raw)
                if h_name and is_usable_lan_host(h_name, in_container=in_container):
                    host_fmt = f"[{h_name}]" if ":" in h_name else h_name
                    default_port = 443 if cand_scheme == "https" else 80
                    if h_port is not None and h_port != default_port:
                        return f"{cand_scheme}://{host_fmt}:{h_port}"
                    return f"{cand_scheme}://{host_fmt}"

        now = time.time()
        if now - float(lan_ip_cache["ts"]) > 30.0:
            lan_ip_cache["ip"] = detect_lan_ip()
            lan_ip_cache["ts"] = now
        lan_ip = str(lan_ip_cache["ip"] or "")
        if not lan_ip:
            return ""
        port = 8766
        if request is not None:
            raw_host = (request.headers.get("host") or "").strip()
            if raw_host:
                parsed_h = urlsplit(f"http://{raw_host}")
                if parsed_h.port:
                    port = parsed_h.port
                elif (parsed_h.hostname or "").lower() not in ("testserver", ""):
                    srv = request.scope.get("server")
                    port = int(srv[1]) if (srv and srv[1]) else 80
        return f"http://{lan_ip}:{port}"

    @app.get("/api/cue/state")
    def cue_state(request: Request = None):
        has_shortcut = shortcut_file.is_file()
        _is_external = is_external_request(request) if request is not None else False
        if is_demo:
            has_source = bool(engine.default_gateway)
            return {
                "version": __version__,
                "demo_mode": True,
                "shortcut_available": has_shortcut,
                "lan_url": "",
                "remote_password_enabled": False,
                "is_external_request": False,
                "mode": "magnet",
                "quality_pref": DEFAULT_QUALITY_PREF,
                "setup_done": True,
                "has_xunlei": False,
                "has_source": has_source,
                "drive": None,
                "sources": [],
                "connections": [],
                "douban": None,
                "watchlist": [],
                "playlists": [],
                "tasks": [],
                "worker": {"enabled": False, "last_tick": 0, "message": ""},
                "mikan": {
                    "auto_download": False,
                    "poll_interval": 600,
                    "last_poll": 0,
                    "downloader_available": False,
                    "quality_pref": "1080p",
                    "subscriptions": [],
                },
            }
        conns = store.connections()
        sources = [c for c in conns if c["kind"] not in DRIVE_KINDS and c["enabled"]]
        drive = _active_drive(conns)
        subs = store.subscriptions()
        mode = store.get_setting("mode", "")
        if not mode:
            mode = "xunlei" if drive else ""
        setup_done = store.get_setting("setup_done", "") == "1" or bool(drive) or mode == "magnet"
        wl = []
        for row in store.watchlist():
            cover = row.pop("cover", "")
            row["poster"] = f"/api/posters/{row['subject_id']}" if cover else None
            wl.append(row)
        has_source = bool(sources) or bool(engine.default_gateway)
        return {
            "version": __version__,
            "demo_mode": False,
            "shortcut_available": has_shortcut,
            "lan_url": _compute_lan_url(request),
            "remote_password_enabled": store.has_remote_password(),
            "is_external_request": _is_external,
            "mode": mode or ("xunlei" if drive else "magnet"),
            "quality_pref": store.get_setting("quality_pref", "") or DEFAULT_QUALITY_PREF,
            "setup_done": setup_done,
            "has_xunlei": bool(drive and drive.get("kind") == "xunlei"),
            "has_source": has_source,
            "drive": drive,
            "sources": sources,
            "connections": conns,
            "douban": subs[0] if subs else None,
            "watchlist": wl,
            "playlists": store.custom_playlists(),
            "tasks": store.tasks(),
            "worker": {"enabled": worker, "last_tick": engine.last_tick, "message": engine.worker_error},
            "mikan": engine.mikan.public_state(),
            "tmdb": engine.featured.localizer.public_config(),
        }

    @app.get("/api/cue/background")
    def cue_background():
        if is_demo:
            return {
                "demo_mode": True,
                "worker": {"enabled": worker, "last_tick": engine.last_tick, "message": engine.worker_error},
                "tasks": {"counts": {}, "total": 0},
                "localization": {},
                "monitors": {"total": 0, "counts": {}, "items": []},
                "mikan": {},
                "generated_at": time.time(),
            }
        payload = {}
        with contextlib.suppress(Exception):
            payload = engine.featured.get_payload() or {}
        localization = payload.get("localization") or {}
        task_rows = store.tasks()
        monitor_items = []
        for playlist in store.custom_playlists():
            for item in playlist.get("items") or []:
                if not item.get("monitor"):
                    continue
                monitor_items.append(
                    {
                        "title": str(item.get("title") or "")[:120],
                        "status": str(item.get("status") or "waiting"),
                        "auto_download": bool(item.get("auto_download")),
                        "last_search": item.get("last_search") or 0,
                        "last_error": str(item.get("last_error") or "")[:160],
                    }
                )
        mikan = engine.mikan.public_state()
        subscriptions = list(mikan.get("subscriptions") or [])
        return {
            "worker": {"enabled": worker, "last_tick": engine.last_tick, "message": engine.worker_error},
            "tasks": {
                "total": len(task_rows),
                "counts": dict(Counter(task.get("status") for task in task_rows)),
            },
            "localization": localization,
            "monitors": {
                "total": len(monitor_items),
                "counts": dict(Counter(item["status"] for item in monitor_items)),
                "items": monitor_items[:8],
            },
            "mikan": {
                "total": len(subscriptions),
                "enabled": sum(1 for sub in subscriptions if sub.get("enabled")),
                "errors": sum(1 for sub in subscriptions if sub.get("last_error")),
                "last_poll": mikan.get("last_poll") or 0,
                "poll_interval": mikan.get("poll_interval") or 0,
                "subscriptions": subscriptions[:8],
            },
            "generated_at": time.time(),
        }

    @app.post("/api/cue/localization/retry")
    def cue_localization_retry(body: LocalizationRetry):
        _guard_demo()
        result = engine.featured.localization_action(body.mode)
        return result

    @app.get("/api/cue/featured")
    def cue_featured(request: Request, force: bool = False, group: str = ""):
        group_name = str(group or "").strip().lower()
        if group_name not in ("movie", "tv", "anime", "douban", "douban_annual"):
            group_name = ""
        payload = engine.featured.get_payload(force=force, group=group_name or None)
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        etag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
        headers = {"ETag": etag, "Cache-Control": "private, max-age=0, must-revalidate", "Vary": "Accept-Encoding"}
        if not force and request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        return Response(content=body, media_type="application/json; charset=utf-8", headers=headers)

    @app.post("/api/cue/featured/detail")
    def cue_featured_detail(body: FeaturedDetailBody):
        item = body.model_dump()
        item["search_titles"] = [str(value)[:200] for value in (body.search_titles or []) if str(value).strip()]
        return engine.featured.localizer.detail_metadata(item)

    @app.post("/api/cue/tmdb-token")
    def set_cue_tmdb_token(body: TmdbTokenBody):
        _guard_demo()
        result = engine.featured.localizer.set_local_tmdb_token(body.token)
        localization = None
        if engine.featured.auto_enrich:
            with contextlib.suppress(Exception):
                localization = engine.featured.get_payload().get("localization")
        tmdb = engine.featured.localizer.public_config()
        if result.get("warning"):
            message = result["warning"]
        elif not str(body.token or "").strip():
            message = "已清除本地 TMDB 令牌" + ("，已恢复环境变量配置" if tmdb.get("source") == "env" else "")
        elif result.get("changed"):
            message = "TMDB 令牌已保存并生效"
        else:
            message = "TMDB 令牌已保存"
        return {
            "ok": True,
            "message": message,
            "tmdb": tmdb,
            "localization": localization,
            "cleared_entries": result.get("cleared", 0),
        }

    @app.post("/api/mikan/subscriptions")
    def mikan_add_subscription(body: MikanSubscriptionBody):
        _guard_demo()
        subscription = engine.mikan.add_subscription(
            body.input,
            name=body.name,
            auto_download=body.auto_download,
            download_existing=body.download_existing,
            target=body.target,
            subgroup_name=body.subgroup_name,
        )
        return {
            "ok": True,
            "message": (
                "已加入追番，正在下载已有剧集"
                if body.download_existing and body.auto_download
                else "已加入追番，后续新剧集才会自动下载"
            ),
            "subscription": subscription,
            "mikan": engine.mikan.public_state(),
        }

    @app.post("/api/mikan/subscriptions/{sid}")
    def mikan_update_subscription(sid: str, body: MikanSubscriptionUpdate):
        _guard_demo()
        subscription = engine.mikan.update_subscription(
            sid,
            enabled=body.enabled,
            auto_download=body.auto_download,
            name=body.name,
        )
        return {"ok": True, "subscription": subscription, "mikan": engine.mikan.public_state()}

    @app.delete("/api/mikan/subscriptions/{sid}")
    def mikan_delete_subscription(sid: str):
        _guard_demo()
        engine.mikan.delete_subscription(sid)
        return {"ok": True, "mikan": engine.mikan.public_state()}

    @app.post("/api/mikan/check")
    def mikan_check():
        _guard_demo()
        state = engine.mikan.poll(force=True)
        return {"ok": True, "mikan": state}

    @app.get("/api/mikan/browse")
    def mikan_browse(year: int | None = None, season: str = ""):
        return engine.mikan.browse_season(year=year, season=season)

    @app.get("/api/mikan/bangumi/{bangumi_id}/groups")
    def mikan_bangumi_groups(bangumi_id: str):
        groups = engine.mikan.subgroups(bangumi_id)
        return {"ok": True, "bangumi_id": str(int(bangumi_id)), "groups": groups}

    @app.get("/api/mikan/page/{bangumi_id}")
    def mikan_page(bangumi_id: str):
        raw = engine.mikan.page_html(bangumi_id)
        response = HTMLResponse(render_mikan_embed(raw, bangumi_id))
        response.headers["Cache-Control"] = "private, max-age=300"
        return response

    @app.post("/api/mikan/settings")
    def mikan_settings(body: MikanSettingsBody):
        _guard_demo()
        state = engine.mikan.set_auto_download(body.auto_download)
        return {"ok": True, "mikan": state}

    @app.post("/api/cue/remote-access")
    def cue_remote_access(body: RemoteAccessBody, request: Request):
        _guard_demo()
        _is_external = is_external_request(request)
        has_pw = store.has_remote_password()
        if _is_external and not _has_valid_admin_token(request):
            if not has_pw:
                return JSONResponse(
                    {"detail": "首次开启外网访问密码仅限在家庭局域网或本机操作"},
                    status_code=403,
                )
            if not _has_valid_remote_cookie(request):
                return JSONResponse(
                    {"detail": "请先输入外网访问密码", "auth_required": True, "password_configured": True},
                    status_code=401,
                )
        with engine.lock:
            if body.enabled:
                pw = (body.password or "").strip()
                if not (4 <= len(pw) <= 128):
                    raise ValueError("个人访问密码长度须在 4 至 128 位之间")
                store.set_remote_password(pw)
                resp = JSONResponse(
                    {
                        "ok": True,
                        "remote_password_enabled": True,
                        "is_external_request": _is_external,
                    }
                )
                if _is_external and not _has_valid_admin_token(request):
                    _set_remote_session_cookie(resp, request)
                return resp
            store.clear_remote_password()
            resp = JSONResponse(
                {
                    "ok": True,
                    "remote_password_enabled": False,
                    "is_external_request": _is_external,
                }
            )
            resp.delete_cookie(key=REMOTE_COOKIE_NAME, path="/")
            return resp

    @app.post("/api/cue/mode")
    def cue_set_mode(body: CueModeBody, request: Request):
        _guard_demo()
        promote_drive_id = ""
        with engine.lock:
            store.set_setting("mode", body.mode)
            if body.setup_done:
                store.set_setting("setup_done", "1")
            drive = _active_drive()
            for old_sub in store.subscriptions():
                sub = dict(old_sub)
                if body.mode == "xunlei" and drive:
                    sub["auto_download"] = True
                    sub["downloader_id"] = drive["id"]
                    promote_drive_id = drive["id"]
                elif body.mode == "magnet":
                    sub["auto_download"] = False
                store.save_subscription(sub)
        if promote_drive_id:
            engine.promote_ready_magnets_to_drive(promote_drive_id)
            engine.trigger_search_async()
        return cue_state(request)

    @app.post("/api/cue/quality")
    def cue_set_quality(body: CueQualityBody, request: Request):
        _guard_demo()
        changed = False
        with engine.lock:
            current = store.get_setting("quality_pref", "") or DEFAULT_QUALITY_PREF
            if current != body.quality_pref:
                store.set_setting("quality_pref", body.quality_pref)
                # 让仍处于等待中的片单立即按新画质偏好重新选片，而不是等下一轮 6 小时节流。
                with store.write_db() as db:
                    db.execute("UPDATE watchlist SET last_search=0 WHERE status='waiting'")
                changed = True
        if changed:
            engine.trigger_search_async()
        return cue_state(request)

    @app.post("/api/cue/douban")
    def cue_save_douban(body: CueDoubanBody):
        _guard_demo()
        uid = extract_douban_user_id(body.input)
        with engine.lock:
            drive = _active_drive()
            mode = store.get_setting("mode", "") or ("xunlei" if drive else "magnet")
            auto_dl = bool(drive) and mode == "xunlei"
            subs = store.subscriptions()
            if subs and subs[0]["user_id"] == uid:
                sub = store.save_subscription(
                    {
                        **subs[0],
                        "enabled": body.enabled,
                        "auto_download": auto_dl,
                        "downloader_id": drive["id"] if auto_dl else "",
                    }
                )
            else:
                for old in subs:
                    store.delete_subscription(old["id"])
                sub = store.save_subscription(
                    {
                        "name": "我的豆瓣想看",
                        "user_id": uid,
                        "statuses": ["wish"],
                        "auto_download": auto_dl,
                        "import_history": False,
                        "downloader_id": drive["id"] if auto_dl else "",
                        "enabled": body.enabled,
                    }
                )
        sync_error = ""
        if body.enabled:
            try:
                if getattr(engine.sync, "__func__", None) is Engine.sync:
                    engine.sync_with_fast_preview(sub["id"])
                else:
                    engine.sync(sub["id"])
            except Exception as exc:
                sync_error = str(exc)
        return {"subscription": store.subscription(sub["id"]), "sync_error": sync_error}

    @app.delete("/api/cue/douban")
    def cue_delete_douban():
        _guard_demo()
        with engine.lock:
            for old in store.subscriptions():
                store.delete_subscription(old["id"])
        return {"ok": True}

    @app.delete("/api/cue/xunlei")
    def cue_unbind_xunlei(request: Request):
        _guard_demo()
        with engine.lock:
            store.unbind_xunlei()
            if not _active_drive():
                store.set_setting("mode", "magnet")
        return cue_state(request)

    @app.post("/api/cue/shortcut")
    async def api_cue_shortcut(request: Request, format: str = "json"):
        as_text = (format or "").strip().lower() == "text"
        ctype = (request.headers.get("content-type") or "").lower()
        raw_bytes = await request.body()

        def _err_out(msg: str):
            if as_text:
                return Response(msg, media_type="text/plain; charset=utf-8")
            return {"ok": False, "action": "error", "message": msg, "detail": msg}

        if "multipart/form-data" not in ctype and _looks_like_binary_media(raw_bytes, ctype):
            return _err_out("检测到原始截图文件，请在快捷指令中添加“从图像中提取文本”后再发送到 X_Cue")

        q_val, t_val, auto_enq = "", "", True
        saw_binary_part = False
        try:
            if "application/json" in ctype or raw_bytes.lstrip().startswith(b"{"):
                import json as _json

                payload = _json.loads(raw_bytes.decode("utf-8", errors="replace") or "{}")
                if not isinstance(payload, dict):
                    raise ValueError("invalid json payload")
                body = ShortcutBody(**payload)
                q_val, t_val, auto_enq = body.query, body.text, body.auto_enqueue
            elif "multipart/form-data" in ctype:
                from email.parser import BytesParser
                from email.policy import default as _email_default

                mime_raw = f"Content-Type: {request.headers.get('content-type')}\r\n\r\n".encode("latin-1", "ignore") + raw_bytes
                msg_obj = BytesParser(policy=_email_default).parsebytes(mime_raw)
                fields: dict[str, str] = {}
                if msg_obj.is_multipart():
                    for part in msg_obj.iter_parts():
                        if part.get_content_disposition() == "form-data":
                            pname = part.get_param("name", header="content-disposition")
                            pbytes = part.get_payload(decode=True) or b""
                            pct = part.get_content_type() or ""
                            if _looks_like_binary_media(pbytes, pct):
                                saw_binary_part = True
                                continue
                            if pname:
                                fields[str(pname)] = pbytes.decode("utf-8", errors="replace")
                q_val = (fields.get("query") or "")[:300]
                t_val = (fields.get("text") or "")[:20000]
                if "auto_enqueue" in fields:
                    auto_enq = fields["auto_enqueue"].strip().lower() not in ("0", "false", "no")
            else:
                from urllib.parse import parse_qs as _pqs

                parsed_form = _pqs(raw_bytes.decode("utf-8", errors="replace"), keep_blank_values=True)
                q_val = (parsed_form.get("query") or [""])[0][:300]
                t_val = (parsed_form.get("text") or [""])[0][:20000]
                if "auto_enqueue" in parsed_form:
                    auto_enq = (parsed_form["auto_enqueue"][0] or "").strip().lower() not in ("0", "false", "no")
                if not q_val and not t_val and raw_bytes:
                    t_val = raw_bytes.decode("utf-8", errors="replace")[:20000]
        except Exception:
            return _err_out("请求格式无法识别，请更新快捷指令后重试")

        if not q_val and not t_val and saw_binary_part:
            return _err_out("检测到原始截图文件，请在快捷指令中添加“从图像中提取文本”后再发送到 X_Cue")

        cands = extract_shortcut_candidates(q_val, t_val)
        if is_demo:
            cands = cands[:2]
        if not cands:
            return _err_out("未在当前画面识别到电影或剧集名称，请切到有片名的画面重试")

        def _execute_shortcut():
            chosen = None
            matched_query = ""
            last_err = ""
            quality_pref = DEFAULT_QUALITY_PREF if is_demo else (
                store.get_setting("quality_pref", "") or DEFAULT_QUALITY_PREF
            )
            for cand in cands:
                res = engine.search(cand)
                items = res.get("items") or []
                if not items:
                    if res.get("errors"):
                        last_err = res["errors"][0].get("message") or ""
                    continue
                strict = choose_candidate(cand, None, items, quality_pref=quality_pref)
                if strict:
                    chosen = strict
                    matched_query = cand
                    break
            if not chosen:
                return _err_out(last_err or f"暂未找到《{cands[0]}》的高清片源")

            clean_title = clean_folder_title(chosen.get("title") or matched_query)
            res_num = int(chosen.get("resolution") or 0)
            res_label = "4K UHD" if res_num >= 2160 else (f"{res_num}P" if res_num >= 720 else "高清")
            drive = None if is_demo else _active_drive()
            saved_mode = "" if is_demo else store.get_setting("mode", "")
            mode = "magnet" if is_demo else (saved_mode or ("xunlei" if drive else "magnet"))

            if not is_demo and auto_enq and mode == "xunlei" and drive:
                try:
                    task = engine.enqueue_resource(chosen["id"], drive["id"])
                    engine.wake()
                except Exception as exc:
                    return _err_out(str(exc) if is_safe_user_error(exc) else "提交迅雷下载任务失败")
                msg = f"已自动提交迅雷下载：《{clean_title}》（{res_label}）"
                if as_text:
                    return Response(msg, media_type="text/plain; charset=utf-8")
                return {
                    "ok": True,
                    "action": "queued_xunlei",
                    "query": matched_query,
                    "title": clean_title,
                    "resource_name": chosen.get("name") or clean_title,
                    "resolution": res_num,
                    "magnet": task["magnet"],
                    "task_id": task["id"],
                    "message": msg,
                }

            try:
                mag = chosen.get("magnet") or engine.resolve(chosen["id"])
            except Exception as exc:
                return _err_out(str(exc) if is_safe_user_error(exc) else "提取高清磁力链失败")
            if not is_demo and auto_enq and saved_mode == "xunlei" and not drive:
                msg = f"尚未连接迅雷，已改为提取《{clean_title}》（{res_label}）高清磁力链"
            else:
                msg = f"已找到《{clean_title}》（{res_label}）高清磁力链"
            if as_text:
                return Response(f"{msg}\n{mag}", media_type="text/plain; charset=utf-8")
            return {
                "ok": True,
                "action": "magnet",
                "query": matched_query,
                "title": clean_title,
                "resource_name": chosen.get("name") or clean_title,
                "resolution": res_num,
                "magnet": mag,
                "message": msg,
            }

        return await run_in_threadpool(_execute_shortcut)

    @app.get("/api/cue/shortcut.shortcut")
    def api_cue_shortcut_download():
        if not shortcut_file.is_file():
            return JSONResponse({"detail": "快捷指令文件不存在"}, status_code=404)
        return FileResponse(
            shortcut_file,
            media_type="application/octet-stream",
            filename="X_Cue.shortcut",
        )

    @app.get("/api/diagnostics")
    def diagnostics():
        if is_demo:
            return {
                "app": "X_Cue",
                "version": __version__,
                "demo_mode": True,
                "mode": "magnet",
                "connections": [],
                "subscriptions": 0,
                "tasks_summary": {},
                "worker_error": "",
                "recent_events": [],
            }
        conns = store.connections()
        return {
            "app": "X_Cue",
            "version": __version__,
            "mode": store.get_setting("mode", ""),
            "connections": [
                {
                    "kind": c["kind"],
                    "name": "迅雷（官方 NAS 客户端）" if c["kind"] == "xunlei" else c["name"],
                    "enabled": bool(c["enabled"]),
                    "root": c["config"].get("root", ""),
                }
                for c in conns
            ],
            "subscriptions": len(store.subscriptions()),
            "tasks_summary": dict(Counter(t["status"] for t in store.tasks())),
            "worker_error": engine.worker_error,
            "recent_events": [e["message"] for e in store.events()[:12]],
        }

    @app.get("/")
    def index():
        return FileResponse(static / "index.html")

    app.mount("/static", StaticFiles(directory=static), name="static")
    app.add_middleware(_CollapseSlashesMiddleware)
    return app
