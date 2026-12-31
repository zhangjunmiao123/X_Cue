"""Public protocol adapters. No bundled resource endpoints or user credentials."""

import hashlib
import ipaddress
import json
import os
import posixpath
import re
import socket
import ssl
import threading
import time
import unicodedata
import urllib.request
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from .core import VIEWER_IP_CTX, normalize_magnet, torrent_magnet


class DoubanRateLimitError(ValueError):
    """Raised when Douban triggers 302 sec.douban.com, 403/418/429 throttling, or a captcha page."""


def _safe_int(val, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(val)
    except (ValueError, TypeError):
        return default


def _safe_opt_int(val) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None

_POOL_LIMITS = httpx.Limits(max_keepalive_connections=10, max_connections=20, keepalive_expiry=60)
_POOL_TIMEOUT = httpx.Timeout(22.0, connect=8.0)
_POOL_LOCK = threading.Lock()
_SHARED_CLIENT: httpx.Client | None = None
_PROXY_CLIENTS: dict[tuple[str, str], httpx.Client] = {}

BUILTIN_GATEWAY_MIRRORS = (
    "https://cue-api.nyork.cn",
    "https://cue.mukicheung.com",
)
_PREFERRED_GATEWAY_BASE = BUILTIN_GATEWAY_MIRRORS[0]
_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")
_COMMON_LOCAL_HTTP_PROXY_PORTS = (7897, 7890, 7891, 10809, 1080, 20171)


def _classify_resolved_ip(host: str) -> str:
    """Detect Clash/Surge Fake-IP (198.18.0.0/15) or DNS sinkhole (127.0.0.0/8, 0.0.0.0)."""
    if not host:
        return ""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return "dns_error"
    saw_poison = False
    for info in infos:
        addr = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(addr.split("%")[0])
            if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
                ip_obj = ip_obj.ipv4_mapped
        except ValueError:
            continue
        if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _FAKE_IP_NET:
            return "fake_ip"
        if ip_obj.is_loopback or ip_obj.is_unspecified:
            saw_poison = True
    return "poisoned" if saw_poison else ""


def _normalize_http_proxy_url(raw: str) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    if "://" not in val:
        val = "http://" + val
    u = urlsplit(val)
    if u.scheme in ("http", "https") and u.hostname and u.port:
        return f"{u.scheme}://{u.netloc}"
    # Windows v2rayN often exposes SOCKS on 10808 and HTTP on 10809
    if u.scheme.startswith("socks") and u.hostname in ("127.0.0.1", "localhost") and u.port == 10808:
        return f"http://{u.hostname}:10809"
    return ""


def _probe_tcp_port(host: str, port: int, timeout: float = 0.12) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _discover_system_http_proxy(allow_port_probe: bool = False) -> str:
    try:
        sys_proxies = urllib.request.getproxies() or {}
    except Exception:
        sys_proxies = {}
    candidates = [
        sys_proxies.get("https", ""),
        sys_proxies.get("http", ""),
        sys_proxies.get("all", ""),
        os.environ.get("HTTPS_PROXY", ""),
        os.environ.get("https_proxy", ""),
        os.environ.get("HTTP_PROXY", ""),
        os.environ.get("http_proxy", ""),
        os.environ.get("ALL_PROXY", ""),
        os.environ.get("all_proxy", ""),
    ]
    for raw in candidates:
        norm = _normalize_http_proxy_url(raw)
        if norm:
            return norm
    if allow_port_probe:
        probe_hosts = ["127.0.0.1"]
        if os.path.exists("/.dockerenv"):
            probe_hosts.append("host.docker.internal")
        for ph in probe_hosts:
            for port in _COMMON_LOCAL_HTTP_PROXY_PORTS:
                if _probe_tcp_port(ph, port):
                    return f"http://{ph}:{port}"
    return ""


def _get_proxy_client(proxy_url: str, ua: str = "CineBridge/0.1 (self-hosted media organizer)") -> httpx.Client:
    key = (proxy_url, ua)
    with _POOL_LOCK:
        existing = _PROXY_CLIENTS.get(key)
        if existing is None or existing.is_closed:
            existing = httpx.Client(
                verify=_TLS_CTX,
                timeout=_POOL_TIMEOUT,
                limits=_POOL_LIMITS,
                follow_redirects=False,
                trust_env=False,
                proxy=proxy_url,
                headers={"User-Agent": ua},
            )
            _PROXY_CLIENTS[key] = existing
        return existing


def _compact_tls_context() -> ssl.SSLContext:
    """Avoid OpenSSL 3.5+ oversized PQ (MLKEM768) fragmented ClientHello timeouts on Cloudflare edges."""
    ctx = ssl.create_default_context()
    try:
        ctx.set_ecdh_curve("X25519")
    except Exception:
        pass
    return ctx


_TLS_CTX = _compact_tls_context()


def client():
    return httpx.Client(
        verify=_TLS_CTX,
        timeout=_POOL_TIMEOUT,
        limits=_POOL_LIMITS,
        follow_redirects=False,
        trust_env=False,
        headers={"User-Agent": "CineBridge/0.1 (self-hosted media organizer)"},
    )


_DEFAULT_CLIENT_FN = client


def _shared_http() -> httpx.Client:
    global _SHARED_CLIENT
    with _POOL_LOCK:
        if _SHARED_CLIENT is None or _SHARED_CLIENT.is_closed:
            _SHARED_CLIENT = _DEFAULT_CLIENT_FN()
        return _SHARED_CLIENT


class _PooledHttpProxy:
    """Thread-safe proxy to the shared keep-alive httpx.Client; .close() is a safe no-op."""

    def get(self, *args, **kwargs):
        return _shared_http().get(*args, **kwargs)

    def post(self, *args, **kwargs):
        return _shared_http().post(*args, **kwargs)

    def stream(self, *args, **kwargs):
        return _shared_http().stream(*args, **kwargs)

    def request(self, *args, **kwargs):
        return _shared_http().request(*args, **kwargs)

    def close(self):
        pass


def pooled_client():
    if client is not _DEFAULT_CLIENT_FN:
        return client()
    return _PooledHttpProxy()


def limited_get(http, url, headers=None, limit=8 * 1024 * 1024):
    with http.stream("GET", url, headers=headers or {}) as response:
        response.raise_for_status()
        if response.is_redirect:
            raise ValueError("资源地址发生重定向，请配置最终地址")
        result = bytearray()
        for block in response.iter_bytes():
            result.extend(block)
            if len(result) > limit:
                raise ValueError("响应超过大小限制")
        return bytes(result)


POSTER_HOST = re.compile(r"img\d*\.doubanio\.com")


def safe_poster_url(value):
    """Return a Douban image CDN URL or an empty string; never raise."""
    try:
        u = urlsplit((value or "").strip())
        if (
            u.scheme != "https"
            or not u.hostname
            or not POSTER_HOST.fullmatch(u.hostname)
            or u.port not in (None, 443)
            or u.username
            or u.password
            or not u.path.startswith("/")
        ):
            return ""
        return u._replace(fragment="").geturl().replace("/s_ratio_poster/", "/m_ratio_poster/")
    except (ValueError, AttributeError):
        return ""


BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"
)


def _stream_poster_once(h_client, url: str, limit: int) -> bytes:
    headers = {"Referer": "https://movie.douban.com/", "User-Agent": BROWSER_UA, "Accept": "image/*"}
    poster_timeout = httpx.Timeout(6.0, connect=3.0)
    with h_client.stream("GET", url, headers=headers, timeout=poster_timeout) as response:
        if response.status_code != 200:
            raise ValueError("海报下载失败")
        ctype = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if not ctype.startswith("image/"):
            raise ValueError("海报类型不正确")
        result = bytearray()
        for block in response.iter_bytes():
            result.extend(block)
            if len(result) > limit:
                raise ValueError("海报超过大小限制")
        if not result:
            raise ValueError("海报为空")
        return bytes(result)


def fetch_poster(url, http=None, limit=5 * 1024 * 1024):
    """Download a Douban poster. Only validated doubanio hosts are contacted; no redirects."""
    url = safe_poster_url(url)
    if not url:
        raise ValueError("海报地址不受信任")
    custom = http is not None or client is not _DEFAULT_CLIENT_FN
    own = http is None
    if custom:
        h_inst = http or pooled_client()
        try:
            return _stream_poster_once(h_inst, url, limit)
        finally:
            if own:
                h_inst.close()

    host = urlsplit(url).hostname or ""
    if _classify_resolved_ip(host) == "fake_ip":
        p_url = _discover_system_http_proxy(allow_port_probe=True)
        if p_url:
            try:
                return _stream_poster_once(_get_proxy_client(p_url, ua=BROWSER_UA), url, limit)
            except httpx.TransportError:
                pass
    h_inst = pooled_client()
    try:
        return _stream_poster_once(h_inst, url, limit)
    except httpx.TransportError:
        p_url = _discover_system_http_proxy(allow_port_probe=True)
        if p_url:
            return _stream_poster_once(_get_proxy_client(p_url, ua=BROWSER_UA), url, limit)
        raise ValueError("海报下载失败") from None
    finally:
        h_inst.close()


def douban_cover(item):
    try:
        img = item.select_one(".pic img") or item.select_one('img[src*="doubanio.com"]')
        return safe_poster_url(img.get("src", "")) if img else ""
    except Exception:
        return ""


def parse_release(name):
    raw_name = re.sub(r"\.torrent$", "", name or "", flags=re.I)
    work = raw_name
    lead_m = re.match(r"^\s*(\d{3,6})[\s._-]+(?=[A-Za-z\u4e00-\u9fff\[【])", work)
    if lead_m:
        work = work[lead_m.end() :]

    tech_split = re.search(
        r"(?i)(?:^|[\s._\-\[\]【】()]|(?<=[\u4e00-\u9fff]))(2160p|4k|uhd|1080[pi]|720p|480p|blu-?ray|bdmv|remux|web-?dl|webrip|hdtv|s\d{2}(?:e\d{2})?)(?![A-Za-z0-9])",
        work,
    )
    tech_pos = tech_split.start() if tech_split else len(work)

    year = None
    cut_pos = None
    for ym in re.finditer(r"(?<!\d)((?:19|20)\d{2})(?!\d)", work):
        yr_val = int(ym.group(1))
        if not (1888 <= yr_val <= 2100):
            continue
        if ym.start() == 0:
            # Leading year-like title such as "1917.2019.2160p" or "1917 2160p": keep title intact
            continue
        if ym.start() <= tech_pos + 12:
            year = yr_val
            cut_pos = ym.start()

    if cut_pos is not None:
        raw_title = work[:cut_pos]
    elif tech_split and tech_split.start() > 0:
        raw_title = work[: tech_split.start()]
    else:
        raw_title = work

    clean_title = raw_title.replace(".", " ").strip(" ._-()[]")
    if not clean_title:
        clean_title = work.split(".")[0].replace("_", " ").strip(" ._-()[]") or raw_name.strip()

    res_m = re.search(r"(?i)(2160|1080|720)p(?![A-Za-z0-9])", raw_name)
    if res_m:
        res_num = int(res_m.group(1))
    elif re.search(
        r"(?i)(?:^|[\s._\-\[\]【】()]|(?<=[\u4e00-\u9fff]))(?:4k|uhd)(?=$|(?![A-Za-z0-9]))",
        raw_name,
    ):
        res_num = 2160
    else:
        res_num = 0

    return {
        "title": clean_title,
        "year": year,
        "resolution": res_num,
        "name": raw_name,
    }


class AlistSource:
    _sessions = {}
    _session_lock = threading.Lock()

    def __init__(self, config, http=None):
        self.config = dict(config)
        self.http = http or pooled_client()
        identity = json.dumps([config.get(k, "") for k in ("url", "username", "password", "token")])
        self.session_key = hashlib.sha256(identity.encode()).hexdigest()
        with self._session_lock:
            self.token = self._sessions.get(self.session_key, config.get("token", ""))

    @staticmethod
    def _json(resp, msg="资源源返回了非 JSON 响应，请检查服务地址"):
        try:
            obj = resp.json()
        except json.JSONDecodeError:
            raise ValueError(msg) from None
        if not isinstance(obj, dict):
            raise ValueError(msg)
        return obj

    def api(self, path, body):
        def request():
            return self.http.post(
                self.config["url"].rstrip("/") + path, json=body, headers={"Authorization": self.token}
            )

        r = request()
        expired = r.status_code == 401 or (r.is_success and self._json(r).get("code") == 401)
        if expired and self.config.get("username") and "password" in self.config:
            login = self.http.post(
                self.config["url"].rstrip("/") + "/api/auth/login",
                json={k: self.config[k] for k in ("username", "password")},
            )
            login.raise_for_status()
            obj = self._json(login, "搜索服务登录响应异常，请检查服务地址")
            token = (obj.get("data") or {}).get("token")
            if obj.get("code") != 200 or not token:
                raise ValueError("搜索服务登录已失效，请检查账号配置")
            self.token = token
            with self._session_lock:
                if len(self._sessions) > 64:
                    self._sessions.clear()
                self._sessions[self.session_key] = token
            r = request()
        r.raise_for_status()
        obj = self._json(r)
        if obj.get("code") != 200:
            raise ValueError("资源源请求失败，请检查令牌、权限和索引状态")
        return obj.get("data") or {}

    def search(self, query):
        result, fetched = [], 0
        for page in range(1, 51):
            data = self.api(
                "/api/fs/search",
                {
                    "parent": self.config.get("root", "/"),
                    "keywords": query,
                    "scope": 2,
                    "page": page,
                    "per_page": 100,
                    "password": "",
                },
            )
            items = data.get("content") or []
            for item in items:
                if item.get("is_dir") or not item.get("name", "").lower().endswith(".torrent"):
                    continue
                path = posixpath.join(item.get("parent", "/"), item["name"])
                result.append(
                    dict(
                        parse_release(item["name"]),
                        path=path,
                        size=0,
                        torrent_bytes=item.get("size", 0),
                        format="torrent",
                    )
                )
            fetched += len(items)
            if fetched >= data.get("total", fetched) or not items:
                return result
        raise ValueError("搜索结果超过 5000 条，请缩小关键词")

    def resolve(self, resource):
        path = resource["path"]
        prefix = self.config.get("strip_prefix", "").rstrip("/")
        if prefix and path.startswith(prefix + "/"):
            path = path[len(prefix) :]
        data = self.api("/api/fs/get", {"path": path, "password": ""})
        url = data.get("raw_url", "")
        if urlsplit(url).scheme not in ("https", "http"):
            raise ValueError("资源源未返回可下载的种子")
        # Never forward the source API token to a download host.
        return torrent_magnet(limited_get(self.http, url))


class JsonSource:
    def __init__(self, config, http=None):
        self.config = config
        self.http = http or pooled_client()

    def search(self, query):
        headers = {"Authorization": "Bearer " + self.config["token"]} if self.config.get("token") else {}
        try:
            data = json.loads(limited_get(self.http, self.config["url"], headers))
        except json.JSONDecodeError:
            raise ValueError("资源目录不是有效的 JSON 格式") from None
        items = data.get("items", []) if isinstance(data, dict) else data
        if not isinstance(items, list) or len(items) > 10000:
            raise ValueError("资源目录格式错误或超过 10000 条")
        result = []
        for item in items:
            if not isinstance(item, dict):
                continue
            if query.casefold() not in str(item.get("title", "")).casefold():
                continue
            try:
                norm_mag, _ = normalize_magnet(item.get("magnet", ""))
            except ValueError:
                continue
            result.append(
                {
                    "title": str(item["title"])[:200],
                    "name": str(item.get("name", item["title"]))[:500],
                    "year": _safe_opt_int(item.get("year")),
                    "resolution": _safe_int(item.get("resolution"), 0),
                    "size": _safe_int(item.get("size"), 0),
                    "magnet": norm_mag,
                    "format": "magnet",
                }
            )
        return result

    def resolve(self, resource):
        norm_mag, _ = normalize_magnet(resource["magnet"])
        return norm_mag


class GatewaySource:
    """Client for the public search/resolve protocol; no upstream configuration."""

    def __init__(self, config, http=None):
        self.config = config
        self._custom_http = http is not None or client is not _DEFAULT_CLIENT_FN
        self.http = http or pooled_client()

    def _candidate_bases(self) -> list[str]:
        configured = self.config["url"].rstrip("/")
        if self._custom_http or configured not in BUILTIN_GATEWAY_MIRRORS:
            return [configured]
        pref = _PREFERRED_GATEWAY_BASE
        ordered = [pref] if pref in BUILTIN_GATEWAY_MIRRORS else []
        for m in BUILTIN_GATEWAY_MIRRORS:
            if m not in ordered:
                ordered.append(m)
        return ordered

    def _post_once(self, http_client, url: str, body: dict, req_headers: dict) -> dict:
        with http_client.stream("POST", url, json=body, headers=req_headers) as response:
            messages = {
                400: "搜索关键词包含不支持的字符，请换个词试试",
                401: "网关授权已失效，请更新访问令牌",
                410: "资源已过期，请重新搜索后再试",
                429: "请求过于频繁，请稍后再试",
                422: "结果过多，请缩小搜索关键词",
            }
            if response.status_code in messages:
                raise ValueError(messages[response.status_code])
            response.raise_for_status()
            if response.is_redirect:
                raise ValueError("网关地址发生重定向")
            raw = bytearray()
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw) > 8 * 1024 * 1024:
                    raise ValueError("网关响应超过大小限制")
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                raise ValueError("云端网关响应格式异常，请稍后重试") from None

    def api(self, path, body, base_override=""):
        global _PREFERRED_GATEWAY_BASE
        tok = (self.config.get("token") or "").strip()
        req_headers = {"Authorization": "Bearer " + tok} if tok else {}
        viewer_ip = VIEWER_IP_CTX.get("")
        if viewer_ip:
            req_headers["X-Cue-Viewer-IP"] = viewer_ip

        bases = [base_override.rstrip("/")] if base_override else self._candidate_bases()
        if self._custom_http:
            url = bases[0] + path
            for attempt in range(2):
                try:
                    return self._post_once(self.http, url, body, req_headers)
                except (httpx.ConnectTimeout, httpx.ConnectError, httpx.RemoteProtocolError):
                    if attempt == 0:
                        time.sleep(0.15)
                        continue
                    raise ValueError("云端网关暂不可用，请稍后重试") from None
                except httpx.HTTPError:
                    raise ValueError("云端网关暂不可用，请稍后重试") from None

        # Runtime adaptive path: handle Fake-IP (198.18.0.0/15), DNS poisoning on *.nyork.cn, and OS System Proxy
        plans: list[tuple[str, httpx.Client]] = []
        proxy_url: str | None = None

        for base in bases:
            host = urlsplit(base).hostname or ""
            ip_state = _classify_resolved_ip(host)
            if ip_state == "fake_ip":
                if proxy_url is None:
                    proxy_url = _discover_system_http_proxy(allow_port_probe=True)
                if proxy_url:
                    plans.append((base, _get_proxy_client(proxy_url)))
                plans.append((base, self.http))
            elif ip_state == "poisoned" and len(bases) > 1:
                continue
            else:
                plans.append((base, self.http))

        # Append OS proxy fallback for all bases in case direct route is blocked or reset
        if proxy_url is None:
            proxy_url = _discover_system_http_proxy(allow_port_probe=False)
        if proxy_url:
            p_client = _get_proxy_client(proxy_url)
            for base in bases:
                if (base, p_client) not in plans:
                    plans.append((base, p_client))
        if not plans:
            for base in bases:
                plans.append((base, self.http))

        for idx, (base, h_client) in enumerate(plans):
            url = base + path
            for attempt in range(2 if idx == 0 else 1):
                try:
                    out = self._post_once(h_client, url, body, req_headers)
                    if base in BUILTIN_GATEWAY_MIRRORS:
                        _PREFERRED_GATEWAY_BASE = base
                    return out
                except (httpx.ConnectTimeout, httpx.ConnectError, httpx.RemoteProtocolError):
                    if attempt == 0 and idx == 0 and len(plans) == 1:
                        time.sleep(0.15)
                        continue
                    break
                except httpx.HTTPError:
                    break
        raise ValueError("云端网关暂不可用，请稍后重试") from None

    def search(self, query):
        data = self.api("/v1/search", {"query": query})
        items = data.get("items") if isinstance(data, dict) else None
        configured = str(self.config.get("url") or "").rstrip("/")
        if (
            isinstance(items, list)
            and not items
            and not self._custom_http
            and configured in BUILTIN_GATEWAY_MIRRORS
        ):
            for mirror in BUILTIN_GATEWAY_MIRRORS:
                if mirror == configured:
                    continue
                try:
                    data = self.api("/v1/search", {"query": query}, base_override=mirror)
                except ValueError:
                    continue
                items = data.get("items") if isinstance(data, dict) else None
                if isinstance(items, list) and items:
                    break
        if not isinstance(items, list) or len(items) > 5000:
            raise ValueError("网关资源列表格式错误")
        result = []
        for item in items:
            if not isinstance(item, dict):
                continue
            if not isinstance(item.get("ref"), str) or not 1 <= len(item["ref"]) <= 8192:
                raise ValueError("网关资源标识无效")
            title_str = str(item.get("title") or item.get("name") or "")[:200]
            if not title_str:
                continue
            entry = {
                "title": title_str,
                "name": str(item.get("name", title_str))[:500],
                "year": _safe_opt_int(item.get("year")),
                "resolution": _safe_int(item.get("resolution"), 0),
                "size": _safe_int(item.get("size"), 0),
                "torrent_bytes": _safe_int(item.get("torrent_bytes"), 0),
                "format": "torrent",
                "ref": item["ref"],
            }
            raw_mag = item.get("magnet")
            if isinstance(raw_mag, str) and raw_mag.strip()[:8].lower() == "magnet:?":
                try:
                    norm_mag, _ = normalize_magnet(raw_mag)
                    entry["magnet"] = norm_mag
                except ValueError:
                    pass
            result.append(entry)
        return result

    def resolve(self, resource):
        value = self.api("/v1/resolve", {"ref": resource["ref"]}).get("magnet", "")
        norm_mag, _ = normalize_magnet(value)
        return norm_mag


class ProwlarrSource:
    """Optional self-hosted Prowlarr /api/v1/search aggregator source."""

    def __init__(self, config, http=None):
        self.config = dict(config or {})
        self.http = http or pooled_client()
        self.base = str(self.config.get("url") or "").strip().rstrip("/")
        if self.base.endswith("/api/v1"):
            self.base = self.base[:-7].rstrip("/")
        self.token = str(self.config.get("token") or "").strip()

    def search(self, query):
        if not self.base:
            raise ValueError("请先配置 Prowlarr 地址")
        if not self.token:
            raise ValueError("请先在 Prowlarr 设置中填写 API Key")
        url = self.base + "/api/v1/search"
        try:
            response = self.http.get(
                url,
                params={"query": query, "type": "search", "limit": 100, "offset": 0},
                headers={"Accept": "application/json", "X-Api-Key": self.token},
                timeout=45.0,
            )
        except httpx.TimeoutException:
            raise ValueError("Prowlarr 搜索超时，请减少索引器或稍后重试") from None
        except httpx.HTTPError:
            raise ValueError("Prowlarr 暂时无法连接，请检查地址或网络") from None
        if response.status_code in (401, 403):
            raise ValueError("Prowlarr API Key 无效或没有权限")
        if response.status_code == 429:
            raise ValueError("Prowlarr 请求过于频繁，请稍后重试")
        if response.status_code >= 400:
            raise ValueError(f"Prowlarr 请求失败（HTTP {response.status_code}）")
        try:
            payload = response.json()
        except ValueError:
            raise ValueError("Prowlarr 返回格式异常") from None
        rows = payload if isinstance(payload, list) else payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise ValueError("Prowlarr 返回格式异常")
        base_parts = urlsplit(self.base)
        result = []
        download_fallbacks = 0
        for row in rows[:1000]:
            if not isinstance(row, dict):
                continue
            title_raw = str(row.get("title") or "").strip()[:500]
            if not title_raw:
                continue
            magnet = ""
            raw_magnet = str(row.get("magnetUrl") or "").strip()
            if raw_magnet[:8].lower() == "magnet:?":
                try:
                    magnet, _ = normalize_magnet(raw_magnet)
                except ValueError:
                    magnet = ""
            if not magnet:
                info_hash = str(row.get("infoHash") or "").strip().lower()
                if re.fullmatch(r"[0-9a-f]{40}", info_hash):
                    raw = f"magnet:?xt=urn:btih:{info_hash}&dn={quote(title_raw)}"
                    try:
                        magnet, _ = normalize_magnet(raw)
                    except ValueError:
                        magnet = ""
            if not magnet:
                download_url = str(row.get("downloadUrl") or "").strip()
                parsed = urlsplit(download_url) if download_url else None
                # Only follow Prowlarr's own download proxy. Following arbitrary
                # indexer URLs would risk leaking the API key or becoming an SSRF hop.
                if (
                    parsed
                    and download_fallbacks < 25
                    and parsed.scheme in ("http", "https")
                    and parsed.scheme == base_parts.scheme
                    and parsed.netloc.casefold() == base_parts.netloc.casefold()
                ):
                    download_fallbacks += 1
                    try:
                        download_response = self.http.get(
                            download_url,
                            headers={"Accept": "application/x-bittorrent, */*", "X-Api-Key": self.token},
                            timeout=30.0,
                        )
                        if download_response.status_code == 200 and 0 < len(download_response.content) <= 8 * 1024 * 1024:
                            magnet, _ = normalize_magnet(torrent_magnet(download_response.content))
                    except Exception:
                        magnet = ""
            if not magnet:
                continue
            metadata = parse_release(title_raw)
            result.append(
                {
                    "title": str(metadata.get("title") or title_raw)[:200],
                    "name": title_raw,
                    "year": metadata.get("year"),
                    "resolution": _safe_int(metadata.get("resolution"), 0),
                    "size": _safe_int(row.get("size"), 0),
                    "format": "torrent",
                    "ref": str(row.get("guid") or row.get("infoHash") or raw_magnet)[:512],
                    "magnet": magnet,
                    "indexer": str(row.get("indexer") or "")[:100],
                    "seeders": _safe_opt_int(row.get("seeders")),
                    "leechers": _safe_opt_int(row.get("leechers")),
                    "published_at": str(row.get("publishDate") or row.get("pubDate") or "")[:64],
                }
            )
        return result

    def probe(self):
        """Validate the API key and report the enabled indexer count."""
        if not self.base:
            raise ValueError("请先配置 Prowlarr 地址")
        if not self.token:
            raise ValueError("请先在 Prowlarr 设置中填写 API Key")
        url = self.base + "/api/v1/indexer"
        try:
            response = self.http.get(
                url,
                headers={"Accept": "application/json", "X-Api-Key": self.token},
                timeout=20.0,
            )
        except httpx.TimeoutException:
            raise ValueError("Prowlarr 连接超时，请检查地址或网络") from None
        except httpx.HTTPError:
            raise ValueError("Prowlarr 暂时无法连接，请检查地址或网络") from None
        if response.status_code in (401, 403):
            raise ValueError("Prowlarr API Key 无效或没有权限")
        if response.status_code == 429:
            raise ValueError("Prowlarr 请求过于频繁，请稍后重试")
        if response.status_code >= 400:
            raise ValueError(f"Prowlarr 请求失败（HTTP {response.status_code}）")
        try:
            payload = response.json()
        except ValueError:
            raise ValueError("Prowlarr 返回格式异常") from None
        rows = payload if isinstance(payload, list) else payload.get("indexers") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise ValueError("Prowlarr 返回格式异常")
        enabled = [
            row
            for row in rows
            if isinstance(row, dict) and bool(row.get("enable", row.get("enabled", True)))
        ]
        return {
            "ok": True,
            "base_url": self.base,
            "total_indexers": len([row for row in rows if isinstance(row, dict)]),
            "enabled_indexers": len(enabled),
            "indexers": [
                str(row.get("name") or "未命名索引器")[:80]
                for row in enabled[:12]
            ],
        }

    def resolve(self, resource):
        raw = str((resource or {}).get("magnet") or "").strip()
        if raw[:8].lower() == "magnet:?":
            norm, _ = normalize_magnet(raw)
            return norm
        raise ValueError("Prowlarr 返回的结果缺少磁力链，请更换索引器后重试")

    def close(self):
        self.http.close()


def normalize(text):
    return re.sub(r"[^\w]|_", "", unicodedata.normalize("NFKC", text or "").casefold())


def is_valid_douban_uid(uid: str) -> bool:
    if not uid or not (1 <= len(uid) <= 80):
        return False
    if uid.startswith(".") or uid.endswith(".") or ".." in uid:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9._-]{1,80}", uid))


def _resolve_douban_shortlink(short_url: str, http=None) -> str:
    own = http is None
    host_in = urlsplit(short_url).hostname or ""
    proxy_url = ""
    if own and _classify_resolved_ip(host_in) == "fake_ip":
        proxy_url = _discover_system_http_proxy(allow_port_probe=True)
    client_inst = http or httpx.Client(
        verify=_TLS_CTX,
        timeout=httpx.Timeout(5.0, connect=3.0),
        follow_redirects=False,
        trust_env=False,
        proxy=proxy_url or None,
        headers={"User-Agent": BROWSER_UA},
    )
    try:
        try:
            with client_inst.stream("GET", short_url) as resp:
                loc = (resp.headers.get("location") or "").strip()
        except httpx.TransportError:
            if not own or proxy_url:
                return ""
            fb_proxy = _discover_system_http_proxy(allow_port_probe=True)
            if not fb_proxy:
                return ""
            with httpx.Client(
                verify=_TLS_CTX,
                timeout=httpx.Timeout(5.0, connect=3.0),
                follow_redirects=False,
                trust_env=False,
                proxy=fb_proxy,
                headers={"User-Agent": BROWSER_UA},
            ) as fb_client:
                with fb_client.stream("GET", short_url) as resp:
                    loc = (resp.headers.get("location") or "").strip()
        if not loc:
            return ""
        u = urlsplit(loc)
        host = (u.hostname or "").lower()
        if u.scheme not in ("http", "https") or not (host == "douban.com" or host.endswith(".douban.com")):
            raise ValueError("短链目标不是有效的豆瓣主页地址")
        return loc
    except ValueError:
        raise
    except Exception:
        return ""
    finally:
        if own:
            client_inst.close()


def extract_douban_user_id(raw: str, http=None) -> str:
    text = (raw or "").strip()
    if not text:
        raise ValueError("没识别出豆瓣 ID，直接粘贴豆瓣主页链接或数字 ID 就行")

    short_m = re.search(r"https?://douc\.cc/[A-Za-z0-9_-]{1,32}", text)
    if short_m:
        expanded = _resolve_douban_shortlink(short_m.group(0), http=http)
        if expanded:
            text = f"{expanded} {text}"

    # 1) 手机豆瓣 App dispatch 分享链接: douban.com/doubanapp/dispatch?uri=/user/123456 或 %2Fpeople%2Fmy.name
    for url_m in re.finditer(r"https?://[^\s\"'<>]+", text):
        u = urlsplit(url_m.group(0))
        host = (u.hostname or "").lower()
        if host == "douban.com" or host.endswith(".douban.com"):
            for uri_val in parse_qs(u.query).get("uri", []):
                decoded_uri = unquote(uri_val)
                dm = re.search(r"/(?:people|user)/([A-Za-z0-9._-]{1,80})", decoded_uri)
                if dm:
                    cand = dm.group(1).strip(".")
                    if is_valid_douban_uid(cand):
                        return cand

    # 2) URL 编码形态兜底、douban:// 协议与常规网页/移动版 /people/ 或 /user/
    decoded_text = unquote(text)
    for target in (text, decoded_text):
        for pat in (
            r"douban://douban\.com/(?:people|user)/([A-Za-z0-9._-]{1,80})",
            r"(?:^|https?://)(?:[A-Za-z0-9-]+\.)?douban\.com/(?:people|user)/([A-Za-z0-9._-]{1,80})",
        ):
            m = re.search(pat, target)
            if m:
                cand = m.group(1).strip(".")
                if is_valid_douban_uid(cand):
                    return cand

    # 3) 若含非豆瓣网址，直接拒绝而不是误当成 ID
    if "://" in text or "/" in text.strip("/"):
        raise ValueError("没识别出豆瓣 ID，直接粘贴豆瓣主页链接或数字 ID 就行")

    cleaned = text.strip("/@ \t\r\n")
    if is_valid_douban_uid(cleaned):
        return cleaned
    raise ValueError("没识别出豆瓣 ID，直接粘贴豆瓣主页链接或数字 ID 就行")


_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def _parse_cn_or_int(token: str) -> int | None:
    t = (token or "").strip()
    if not t:
        return None
    if t.isdigit():
        return int(t)
    if t == "十":
        return 10
    if "十" in t:
        parts = t.split("十", 1)
        tens = _CN_DIGITS.get(parts[0], 1) if parts[0] else 1
        ones = _CN_DIGITS.get(parts[1], 0) if parts[1] else 0
        return tens * 10 + ones
    if len(t) == 1 and t in _CN_DIGITS:
        return _CN_DIGITS[t]
    return None


def _extract_seasons(text: str) -> set[int]:
    s = unicodedata.normalize("NFKC", text or "")
    seasons: set[int] = set()
    for m in re.finditer(r"全\s*([一二两三四五六七八九十\d]{1,3})\s*季", s):
        n = _parse_cn_or_int(m.group(1))
        if n and 1 <= n <= 50:
            seasons.update(range(1, n + 1))
    for m in re.finditer(
        r"第?\s*([一二两三四五六七八九十\d]{1,2})\s*[-~至到]\s*第?\s*([一二两三四五六七八九十\d]{1,2})\s*季",
        s,
    ):
        a, b = _parse_cn_or_int(m.group(1)), _parse_cn_or_int(m.group(2))
        if a and b and 1 <= a <= b <= 50:
            seasons.update(range(a, b + 1))
    for m in re.finditer(r"第\s*([一二两三四五六七八九十\d]{1,3})\s*季", s):
        n = _parse_cn_or_int(m.group(1))
        if n and 1 <= n <= 50:
            seasons.add(n)
    for m in re.finditer(r"(?i)(?<![A-Za-z0-9])S(\d{1,2})\s*[-~]\s*S?(\d{1,2})(?![A-Za-z0-9])", s):
        a, b = int(m.group(1)), int(m.group(2))
        if 1 <= a <= b <= 50:
            seasons.update(range(a, b + 1))
    for m in re.finditer(
        r"(?i)(?:^|[\s._\-\[\]【】()]|(?<=[\u4e00-\u9fff]))S(\d{1,2})(?:E\d{1,3}|(?![A-Za-z0-9]))",
        s,
    ):
        n = int(m.group(1))
        if 1 <= n <= 50:
            seasons.add(n)
    for m in re.finditer(r"(?i)(?:(?<![A-Za-z0-9])|(?<=[\u4e00-\u9fff]))Season\s*(\d{1,2})(?![A-Za-z0-9])", s):
        n = int(m.group(1))
        if 1 <= n <= 50:
            seasons.add(n)
    return seasons


def _strip_season_words(text: str) -> str:
    s = re.sub(r"全\s*[一二两三四五六七八九十\d]{1,4}\s*[季集话期]", " ", text or "")
    s = re.sub(r"(?:更新?至|更至)\s*\d{1,4}\s*[集话期]", " ", s)
    s = re.sub(
        r"第?\s*[一二两三四五六七八九十\d]{1,2}\s*[-~至到]\s*第?\s*[一二两三四五六七八九十\d]{1,2}\s*季",
        " ",
        s,
    )
    s = re.sub(r"第\s*[一二两三四五六七八九十\d]{1,3}\s*季", " ", s)
    s = re.sub(
        r"(?i)(?:(?<![A-Za-z0-9])|(?<=[\u4e00-\u9fff]))(?:Season\s*\d{1,2}|S\d{1,2}(?:\s*[-~]\s*S?\d{1,2})?)(?![A-Za-z0-9])",
        " ",
        s,
    )
    return re.sub(r"\s+", " ", s).strip()


_CAND_MOD_BRACKET_RE = re.compile(
    r"[\[【][^\]】]*(?:字幕|音轨|国语|国英|粤语|双语|简繁|中字|中英|特效|帧|高码|版本|杜比|HDR|原盘|BDMV|ISO|DIY|全\s*\d+\s*[集期话季]|更至|更新|完结|集|4ksj|cmct|rarbg|dreamhd|parkhd|chd|frds|www\.|\.com|\.cn|\.net|\d+(?:\.\d+)?\s*[GGT M]B?)[^\]】]*[\]】]",
    re.I,
)
_CAND_TECH_STOP_RE = re.compile(
    r"(?i)(?:^|[\s._\-()]|(?<=[\u4e00-\u9fff]))(?:2160p|1080[pi]|720p|480p|4K|UHD|ULTRAHD|Blu-?Ray|BDMV|BDRip|WEB-?DL|WEBRip|HDTV|REMUX|HEVC|AVC|x264|x265|H\.?26[45]|Atmos|TrueHD|DTS(?:-HD)?|DDP?\d|DoVi|HDR\d*\+?|120fps|60fps|Repack|Proper|Complete)(?![A-Za-z0-9])"
)
_EDITION_SUFFIX_RE = re.compile(
    r"(?:导演剪辑版|加长版|未删减版|大师修复版|4K修复版|修复版|重制版|纪念版|终极版|剧场版)?$"
)
_RAW_DISC_RE = re.compile(
    r"(?i)(?:(?<![A-Za-z0-9])(?:BDMV|ISO|BDISO|DVDISO|DISC\s*\d+)(?![A-Za-z0-9])|蓝光原盘|蓝光\s*ISO|\.iso(?![A-Za-z0-9]))"
)
_SINGLE_EP_RE = re.compile(
    r"(?i)(?:(?:(?<![A-Za-z0-9])|(?<=[\u4e00-\u9fff]))(?:S\d{1,2}E\d{1,3}(?:\s*[-~]\s*E?\d{1,3})?|EP?\s*\d{1,3})(?![A-Za-z0-9])|第\s*\d{1,4}\s*[集话期])"
)
_FULL_PACK_RE = re.compile(
    r"(?i)(?:全\s*[一二两三四五六七八九十\d]{1,4}\s*[集话期季]|完结|合集|(?<![A-Za-z0-9])Complete(?![A-Za-z0-9])|(?<![A-Za-z0-9])S\d{1,2}\s*[-~]\s*S?\d{1,2}(?![A-Za-z0-9]))"
)


def _is_raw_disc(name: str) -> bool:
    return bool(_RAW_DISC_RE.search(name or ""))


def _is_single_episode(name: str) -> bool:
    text = name or ""
    return bool(_SINGLE_EP_RE.search(text)) and not bool(_FULL_PACK_RE.search(text))


def _extract_size_bytes(r: dict) -> int:
    sz = int(r.get("size") or 0)
    if sz > 0:
        return sz
    m = re.search(r"(\d+(?:\.\d+)?)\s*(TB|GB|MB|T|G|M)(?![A-Za-z])", str(r.get("name") or ""), re.I)
    if not m:
        return 0
    val = float(m.group(1))
    unit = m.group(2).upper()
    if unit.startswith("T"):
        return int(val * (1024**4))
    if unit.startswith("G"):
        return int(val * (1024**3))
    return int(val * (1024**2))


def _extract_resolution(r: dict) -> int:
    res = int(r.get("resolution") or 0)
    if res > 0:
        return res
    name = str(r.get("name") or "")
    if re.search(r"(?i)(?:(?<![A-Za-z0-9])|(?<=[\u4e00-\u9fff]))(?:2160p|4k|uhd)(?![A-Za-z0-9])", name):
        return 2160
    if re.search(r"(?i)(?:(?<![A-Za-z0-9])|(?<=[\u4e00-\u9fff]))1080[pi](?![A-Za-z0-9])", name):
        return 1080
    if re.search(r"(?i)(?:(?<![A-Za-z0-9])|(?<=[\u4e00-\u9fff]))720p(?![A-Za-z0-9])", name):
        return 720
    return 0


def _zh_contains_equivalent_number(zh_text: str, num_token: str) -> bool:
    digits = re.sub(r"\D", "", num_token or "")
    if not digits:
        return False
    if digits in zh_text:
        return True
    num_val = int(digits)
    for m in re.finditer(r"[零一二两三四五六七八九十]{1,3}", zh_text):
        if _parse_cn_or_int(m.group(0)) == num_val:
            return True
    return False


def _split_bilingual_segment(seg: str) -> list[tuple[str, str]]:
    """Split '中文片名 English Title' pairs, including single-letter ('A Quiet Place', 'I Robot', 'X-Men')
    and numeric-leading English titles ('十二怒汉 12 Angry Men', '三体 3 Body Problem', '100%狼 100% Wolf').
    """
    if not re.search(r"[\u4e00-\u9fff]", seg):
        return []
    pairs: list[tuple[str, str]] = []
    # 1) Numeric-leading English translation: '<zh_prefix> <digits[%]> <English words...>'
    m_num_en = re.match(
        r"^(.+?[\u4e00-\u9fff季部篇）)】!?！？])\s+(\d+%?\s+[A-Za-z][A-Za-z0-9\s'&:,.\-/!?]*)$",
        seg,
    )
    if m_num_en:
        zh_p, en_p = m_num_en.group(1).strip(" :："), m_num_en.group(2).strip()
        first_num = en_p.split()[0]
        if len(re.findall(r"[A-Za-z]", en_p)) >= 2 and _zh_contains_equivalent_number(zh_p, first_num):
            pairs.append((zh_p, en_p))

    # 2) Letter-leading English translation (after whitespace or colon following CJK/digit/closing bracket)
    m_en = re.match(
        r"^(.+?[\u4e00-\u9fff\d%季部篇）)】!?！？])(?:\s+|[：:]\s*)([A-Za-z'\"][A-Za-z0-9\s'\"&:,.\-/!?]*)$",
        seg,
    )
    if m_en:
        zh_p, en_p = m_en.group(1).strip(" :："), m_en.group(2).strip()
        if zh_p and len(re.findall(r"[A-Za-z]", en_p)) >= 2:
            pair = (zh_p, en_p)
            if pair not in pairs:
                pairs.append(pair)
    return pairs


def _candidate_title_variants(raw_text: str, target_norm: str) -> list[str]:
    s = unicodedata.normalize("NFKC", str(raw_text or "")).strip()
    if not s:
        return []
    s = re.sub(r"\.(?:torrent|mkv|mp4|avi|iso|ts|m2ts)$", "", s, flags=re.I)
    # 剥离前导论坛帖号（如 2200.沙丘2 / 0835.第九区4k），但保护本身以该数字开头的片名（如 1917 / 2046）
    lead_m = re.match(r"^\s*(\d{3,6})[\s._-]+(?=[A-Za-z\u4e00-\u9fff\[【])", s)
    if lead_m and not target_norm.startswith(lead_m.group(1)):
        s = s[lead_m.end() :]

    s = _CAND_MOD_BRACKET_RE.sub(" ", s)
    # 若开头是 [佐杜洛夫斯基的沙丘].Jodorowskys... 这种片名括号，解开括号保留片名
    if re.match(r"^[\[【][^\]】]+[\]】]", s):
        s = re.sub(r"^[\[【]([^\]】]+)[\]】]", r"\1 ", s, count=1)
    s = re.sub(r"[\[【][^\]】]*[\]】]", " ", s)
    # 剥离无括号集数包尾缀（如 S01全10集 / 第一季 全10集 / 更新至12集）
    s = re.sub(r"(?:全\s*[一二两三四五六七八九十\d]{1,4}\s*[集话期]|更新?至\s*\d{1,4}\s*[集话期])", " ", s)
    # 剥离紧贴在汉字后面的画质词（如 第九区4k -> 第九区）
    s = re.sub(
        r"(?<=[\u4e00-\u9fff])(?:4k|2160p|1080p|720p|uhd|hdr\d*\+?|dovi|bdmv|remux|bd|hd)(?=$|[\s._\-/]|[A-Za-z])",
        " ",
        s,
        flags=re.I,
    )
    # 在技术规格词处截断
    m_tech = _CAND_TECH_STOP_RE.search(s)
    if m_tech and m_tech.start() > 0:
        s = s[: m_tech.start()]
    # 在年份处截断（仅当目标片名本身不含该年份数字，保护《银翼杀手2049》《1917》）
    for ym in re.finditer(r"(?:^|[\s._\-()])((?:19|20)\d{2})(?=$|[\s._\-()])", s):
        yr_str = ym.group(1)
        if yr_str not in target_norm and ym.start() > 0:
            s = s[: ym.start()]
            break

    s = re.sub(r"-\d{4,6}$", "", s)
    variants: list[str] = []
    for part in s.split("/"):
        seg = re.sub(r"[._]+", " ", part)
        seg = re.sub(r"\s+", " ", seg).strip(" ._-()[]【】")
        if not seg:
            continue
        variants.append(seg)
        for zh_part, en_part in _split_bilingual_segment(seg):
            if zh_part:
                variants.append(zh_part)
            if en_part:
                variants.append(en_part)
    # 增加剥离常见版本修饰词（如导演剪辑版/修复版）的变体，但不剥离数字/续集词
    extra: list[str] = []
    for v in variants:
        stripped_ed = _EDITION_SUFFIX_RE.sub("", v).strip()
        if stripped_ed and stripped_ed != v:
            extra.append(stripped_ed)
    variants.extend(extra)
    return variants


def _candidate_matches(title: str, year: int | None, r: dict) -> bool:
    norm_target = normalize(title)
    if not norm_target:
        return False

    full_cand_text = f"{r.get('title', '')} {r.get('name', '')}"
    t_seasons = _extract_seasons(title)
    c_seasons = _extract_seasons(full_cand_text)

    if t_seasons:
        if c_seasons and not (t_seasons & c_seasons):
            return False
        if not c_seasons and 1 not in t_seasons:
            return False
    else:
        # 目标无季号时，排除明确标为第 2 季及以上的剧集
        if c_seasons and not (1 in c_seasons and len(c_seasons) == 1) and any(x >= 2 for x in c_seasons):
            return False

    # 年份校验：双方均有年份时允许 ±1 年误差（电影节首映年 vs 院线上映年）；跨年多季合集（S01-S05）命中目标季时放宽首季年份差
    r_year = r.get("year")
    if not r_year:
        ym = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", str(r.get("name") or ""))
        if ym and ym.group(1) not in norm_target:
            r_year = int(ym.group(1))
    is_multi_season_pack = bool(t_seasons and len(c_seasons) > 1 and (t_seasons & c_seasons))
    if year and r_year and not is_multi_season_pack and abs(int(r_year) - int(year)) > 1:
        return False

    norm_base_target = normalize(_strip_season_words(title))
    season_verified = bool(t_seasons and c_seasons and (t_seasons & c_seasons))

    all_variants: list[str] = []
    for field in (r.get("name", ""), r.get("title", "")):
        all_variants.extend(_candidate_title_variants(field, norm_target))

    for v in all_variants:
        nv = normalize(v)
        if not nv:
            continue
        if nv == norm_target:
            return True
        if season_verified and norm_base_target and normalize(_strip_season_words(v)) == norm_base_target:
            return True
    return False


QUALITY_PREFS = ("auto", "1080p", "1080p_only")
DEFAULT_QUALITY_PREF = "1080p"


def choose_candidate(
    title,
    year,
    candidates,
    allow_single_episode: bool = True,
    quality_pref: str = "auto",
):
    quality_pref = quality_pref if quality_pref in QUALITY_PREFS else "auto"
    eligible = [
        r
        for r in candidates
        if _candidate_matches(title, year, r)
        and (allow_single_episode or not _is_single_episode(f"{r.get('name', '')} {r.get('title', '')}"))
    ]
    if quality_pref == "1080p_only":
        eligible = [r for r in eligible if _extract_resolution(r) == 1080]
    if not eligible:
        return None

    def rank_key(r):
        name = f"{r.get('name', '')} {r.get('title', '')}"
        not_raw_disc = not _is_raw_disc(name)
        not_single_ep = not _is_single_episode(name)
        res = _extract_resolution(r)
        # 1080P 优先时先避免剧集单集，再把 1080P 提到原盘降权之前；
        # 没有 1080P 时仍按分辨率回落，只有 1080p_only 才会拒绝其他分辨率。
        prefer_1080 = 1 if (quality_pref == "1080p" and res == 1080) else 0
        r_year = r.get("year")
        exact_year = (int(r_year) == int(year)) if (year and r_year) else False
        has_cn_sub = bool(re.search(r"中字|中文字幕|简繁|双语|国英|国粤|特效字幕", name))
        has_hdr_dv = bool(re.search(r"(?i)杜比视界|dolby\s*vision|\bdovi\b|hdr", name))
        sz = _extract_size_bytes(r)
        # 单文件 4K 倾向合理高码率体积（4GB~65GB 优先于超大或未知 0 字节）
        reasonable_size = 1 if (4 * 1024**3 <= sz <= 65 * 1024**3) else (0 if sz > 0 else -1)
        tail = (res, exact_year, has_cn_sub, has_hdr_dv, reasonable_size, sz)
        if quality_pref == "1080p":
            return (not_single_ep, prefer_1080, not_raw_disc) + tail
        return (not_raw_disc, not_single_ep) + tail

    return max(eligible, key=rank_key)


class DoubanSource:
    def __init__(self, http=None, sleep=time.sleep, allow_truncate=False):
        self._custom_http = http is not None
        if http is None:
            host_state = _classify_resolved_ip("movie.douban.com")
            proxy_url = _discover_system_http_proxy(allow_port_probe=(host_state == "fake_ip")) if host_state == "fake_ip" else ""
            self.http = httpx.Client(
                verify=_TLS_CTX,
                timeout=_POOL_TIMEOUT,
                limits=_POOL_LIMITS,
                follow_redirects=False,
                trust_env=False,
                proxy=proxy_url or None,
                headers={
                    "User-Agent": BROWSER_UA,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                },
            )
        else:
            self.http = http
        self.sleep = sleep
        self.allow_truncate = allow_truncate
        self.snapshot = {}
        self.nickname = ""

    def _stream_douban_once(self, h_client, url: str, limit: int) -> str:
        with h_client.stream("GET", url) as response:
            if response.status_code in (403, 418, 429):
                raise DoubanRateLimitError("豆瓣暂时限制访问（反爬保护），已自动退避，请稍后再试")
            if response.is_redirect or response.status_code in (301, 302, 303, 307, 308):
                loc = (response.headers.get("location") or "").lower()
                if "sec.douban.com" in loc or "captcha" in loc or "misc/sorry" in loc:
                    raise DoubanRateLimitError("豆瓣触发安全验证，已暂停同步并自动退避；请稍后再试")
                if "accounts.douban.com" in loc or "/login" in loc or "passport" in loc:
                    raise ValueError("豆瓣片单需要登录或未公开，请确认豆瓣主页片单对所有人可见")
                raise ValueError("豆瓣页面发生异常跳转，已停止同步")
            response.raise_for_status()
            buf = bytearray()
            for block in response.iter_bytes():
                buf.extend(block)
                if len(buf) > limit:
                    raise ValueError("豆瓣页面响应超过大小限制")
            return bytes(buf).decode("utf-8", errors="replace")

    def _fetch_html(self, url: str, limit: int = 2 * 1024 * 1024) -> str:
        try:
            return self._stream_douban_once(self.http, url, limit)
        except httpx.TransportError:
            if self._custom_http:
                raise
            proxy_url = _discover_system_http_proxy(allow_port_probe=True)
            if not proxy_url:
                raise
            with httpx.Client(
                verify=_TLS_CTX,
                timeout=_POOL_TIMEOUT,
                limits=_POOL_LIMITS,
                follow_redirects=False,
                trust_env=False,
                proxy=proxy_url,
                headers={
                    "User-Agent": BROWSER_UA,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                },
            ) as p_http:
                return self._stream_douban_once(p_http, url, limit)

    def fetch(self, user_id, statuses, max_pages=100, on_preview=None):
        if not is_valid_douban_uid(user_id):
            raise ValueError("豆瓣用户 ID 格式不正确")
        items = {}
        self.snapshot = {"visible": 0, "declared": 0, "visibility_gap": False}
        self.nickname = ""
        preview_emitted = False
        for idx_status, status in enumerate(statuses):
            if status not in ("wish", "do", "collect"):
                raise ValueError("未知豆瓣片单类型")
            is_last_status = idx_status == len(statuses) - 1
            url = f"https://movie.douban.com/people/{quote(user_id)}/{status}"
            visited = set()
            status_ids = set()
            tombstones = 0
            declared_total = None
            verified_last_page = False
            for page in range(max_pages):
                if url in visited:
                    raise ValueError("豆瓣分页循环，结果不完整")
                visited.add(url)
                text = self._fetch_html(url)
                soup = BeautifulSoup(text, "html.parser")
                if page == 0:
                    heading = soup.find("h1") or soup.find("title")
                    heading_text = heading.get_text(" ", strip=True) if heading else ""
                    total = re.search(r"(?:想看|在看|看过).*?[（(](\d+)[)）]", heading_text)
                    declared_total = int(total[1]) if total else None
                    nick_m = re.match(
                        r"^(.+?)\s*(?:想看|在看|看过)的(?:电影|影视|电视剧|剧集)", heading_text
                    )
                    if nick_m:
                        nick = nick_m.group(1).strip()
                        if nick and nick != "我":
                            self.nickname = nick[:60]
                if re.search(r"captcha|安全验证|异常请求|访问豆瓣的方式有点像机器人", text, re.I):
                    raise DoubanRateLimitError("豆瓣要求验证，已停止同步；请稍后在豆瓣处理")
                containers = soup.select(".grid-view .item, .list-view .item") or soup.select(".item")
                count = 0
                page_tombstones = 0
                for item in containers:
                    a_links = item.select('a[href*="/subject/"]')
                    a = (
                        item.select_one('.title a[href*="/subject/"]')
                        or item.select_one('.info a[href*="/subject/"]')
                        or next((el for el in a_links if el.get_text(" ", strip=True)), None)
                        or (a_links[0] if a_links else None)
                    )
                    if not a:
                        item_txt = item.get_text(" ", strip=True)
                        if re.search(r"条目不存在|已不存在|已删除|不可见|私密", item_txt) or (
                            soup.select_one(".grid-view, .list-view") and not item.select_one(".title a")
                        ):
                            tombstones += 1
                            page_tombstones += 1
                            self.snapshot["visibility_gap"] = True
                            continue
                        raise ValueError("豆瓣条目解析不完整，未更新基线")
                    match = re.search(r"/subject/(\d+)/", a.get("href", ""))
                    if not match:
                        raise ValueError("豆瓣条目 ID 无效")
                    raw_title = a.get_text(" ", strip=True)
                    if not raw_title:
                        raw_title = (a.get("title") or "").strip()
                    if not raw_title:
                        for el in a_links:
                            cand_t = el.get_text(" ", strip=True) or (el.get("title") or "").strip()
                            if cand_t:
                                raw_title = cand_t
                                break
                    if not raw_title:
                        img_alt = item.select_one("img[alt]")
                        if img_alt:
                            raw_title = (img_alt.get("alt") or "").strip()
                    titles = [v.strip() for v in raw_title.split(" / ") if v.strip()]
                    primary_title = titles[0] if titles else raw_title.strip()
                    if not primary_title:
                        tombstones += 1
                        page_tombstones += 1
                        self.snapshot["visibility_gap"] = True
                        continue
                    intro = item.select_one(".intro")
                    year = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", intro.get_text() if intro else "")
                    items.setdefault(
                        match[1],
                        {
                            "subject_id": match[1],
                            "title": primary_title,
                            "year": int(year[1]) if year else None,
                            "douban_status": status,
                            "cover": douban_cover(item),
                            "marked_date": (
                                item.select_one(".date").get_text(strip=True)
                                if item.select_one(".date")
                                else ""
                            ),
                        },
                    )
                    status_ids.add(match[1])
                    count += 1
                if (
                    not count
                    and not page_tombstones
                    and not (soup.select_one(".grid-view") or "还没有" in text or "尚未" in text)
                ):
                    raise ValueError("无法读取豆瓣公开片单，未更新基线")
                next_link = soup.select_one('.next a[href], a[rel="next"][href]')
                if on_preview and not preview_emitted and (page >= 2 or (not next_link and is_last_status)):
                    preview_emitted = True
                    on_preview(
                        list(items.values()),
                        dict(self.snapshot),
                        self.nickname,
                        not bool(next_link) and is_last_status,
                    )
                if not next_link:
                    paginator = soup.select_one(".paginator .thispage[data-total-page]")
                    if paginator:
                        try:
                            total_pages = int(paginator["data-total-page"])
                            current_page = int(paginator.get_text(strip=True))
                        except (ValueError, TypeError):
                            raise ValueError("豆瓣分页信息不完整") from None
                        if current_page != page + 1 or current_page != total_pages:
                            raise ValueError("豆瓣分页提前结束，结果不完整")
                        verified_last_page = True
                    elif page == 0 and tombstones > 0:
                        verified_last_page = True
                    break
                next_url = urljoin(url, next_link["href"])
                u = urlsplit(next_url)
                expected_prefix = f"/people/{user_id}/{status}"
                if (
                    u.scheme != "https"
                    or u.netloc != "movie.douban.com"
                    or not (
                        u.path.startswith(f"/people/{quote(user_id)}/{status}")
                        or unquote(u.path).startswith(expected_prefix)
                    )
                ):
                    raise ValueError("豆瓣分页地址异常")
                url = next_url
                if page + 1 == max_pages:
                    if self.allow_truncate and (status_ids or tombstones):
                        self.snapshot["visibility_gap"] = True
                        self.snapshot["truncated"] = True
                        verified_last_page = True
                        break
                    raise ValueError("豆瓣分页超过限制，结果不完整")
                self.sleep(0.5)
            if declared_total is not None and len(status_ids) != declared_total:
                accounted = len(status_ids) + tombstones
                if (
                    not verified_last_page
                    or len(status_ids) > declared_total
                    or accounted == 0
                ):
                    raise ValueError("豆瓣页面总数与已解析条目不一致，结果不完整；未更新基线")
                self.snapshot["visibility_gap"] = True
            self.snapshot["declared"] += declared_total if declared_total is not None else len(status_ids)
        self.snapshot["visible"] = len(items)
        return list(items.values())
