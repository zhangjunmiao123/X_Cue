import base64
import contextlib
import contextvars
import hashlib
import hmac
import ipaddress
import json
import os
import posixpath
import re
import secrets
import socket
import sqlite3
import tempfile
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from urllib.parse import unquote, urlsplit

from cryptography.fernet import Fernet, InvalidToken

VIEWER_IP_CTX: contextvars.ContextVar[str] = contextvars.ContextVar("cue_viewer_ip", default="")
_TRUSTED_V4_NETS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("100.64.0.0/10"),
)
_TRUSTED_V6_NETS = (
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)
_DOCKER_BRIDGE_NET = ipaddress.ip_network("172.16.0.0/12")
_LAN_V4_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("100.64.0.0/10"),
)
_LAN_V6_NETS = (ipaddress.ip_network("fc00::/7"),)
_LOCAL_HOST_SUFFIXES = (
    ".local",
    ".lan",
    ".home",
    ".internal",
    ".arpa",
    ".ts.net",
    ".localhost",
)
_SAFE_HOSTNAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$")
REMOTE_PBKDF2_ITERATIONS = 200_000
REMOTE_SESSION_TTL = 30 * 86400


def is_trusted_proxy_ip(raw_ip: str) -> bool:
    s = (raw_ip or "").strip()
    if not s:
        return False
    if s == "testclient":
        return True
    try:
        addr = ipaddress.ip_address(s)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    if isinstance(addr, ipaddress.IPv4Address):
        return any(addr in net for net in _TRUSTED_V4_NETS)
    return any(addr in net for net in _TRUSTED_V6_NETS)


def extract_viewer_ip(client_ip: str, x_forwarded_for: str) -> str:
    if not is_trusted_proxy_ip(client_ip) or not x_forwarded_for:
        return ""
    valid_ips: list[str] = []
    for part in x_forwarded_for.split(","):
        cand = part.strip()
        if not cand:
            continue
        try:
            addr = ipaddress.ip_address(cand)
        except ValueError:
            continue
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        valid_ips.append(str(addr))
    for ip_str in reversed(valid_ips):
        if not is_trusted_proxy_ip(ip_str):
            return ip_str
    return valid_ips[-1] if valid_ips else ""


def is_container_env(
    dockerenv_path: str | Path = "/.dockerenv",
    containerenv_path: str | Path = "/run/.containerenv",
    cgroup_path: str | Path = "/proc/1/cgroup",
) -> bool:
    with contextlib.suppress(OSError):
        if Path(dockerenv_path).exists() or Path(containerenv_path).exists():
            return True
    with contextlib.suppress(OSError):
        cgroup_raw = Path(cgroup_path).read_text(encoding="utf-8", errors="ignore").lower()
        if any(token in cgroup_raw for token in ("docker", "containerd", "kubepods", "lxc")):
            return True
    return False


def detect_lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("223.5.5.5", 80))
        ip = s.getsockname()[0]
        addr = ipaddress.ip_address(ip)
        if addr.is_loopback or addr.is_unspecified:
            return ""
        if isinstance(addr, ipaddress.IPv4Address) and addr in _DOCKER_BRIDGE_NET and is_container_env():
            return ""
        return ip
    except (OSError, ValueError):
        return ""
    finally:
        s.close()


def parse_host_header(raw_host: str) -> tuple[str, int | None]:
    raw = (raw_host or "").strip()
    if not raw or any(ch in raw for ch in ("/", "\\", "?", "#", "@", " ", "\t", "\r", "\n")):
        return "", None
    try:
        parsed = urlsplit(f"http://{raw}")
        host = (parsed.hostname or "").strip().lower().rstrip(".")
        port = parsed.port
    except ValueError:
        return "", None
    return host, port


def is_external_host(raw_host: str) -> bool:
    raw = (raw_host or "").strip()
    if not raw:
        return False
    host, _ = parse_host_header(raw)
    if not host:
        return True
    try:
        addr = ipaddress.ip_address(host)
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        return not is_trusted_proxy_ip(str(addr))
    except ValueError:
        pass
    if host in ("localhost", "testserver", "testclient"):
        return False
    if "." not in host:
        return not bool(_SAFE_HOSTNAME_RE.fullmatch(host))
    if host.endswith(_LOCAL_HOST_SUFFIXES):
        return False
    return True


def is_usable_lan_host(hostname: str, in_container: bool | None = None) -> bool:
    h = (hostname or "").strip().lower().rstrip(".")
    if not h or h in ("localhost", "testserver", "testclient", "0.0.0.0", "::", "::1"):
        return False
    try:
        addr = ipaddress.ip_address(h)
    except ValueError:
        if not _SAFE_HOSTNAME_RE.fullmatch(h):
            return False
        if "." not in h:
            return True
        return h.endswith(_LOCAL_HOST_SUFFIXES)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    if addr.is_loopback or addr.is_unspecified:
        return False
    container_flag = is_container_env() if in_container is None else in_container
    if isinstance(addr, ipaddress.IPv4Address):
        if container_flag and addr in _DOCKER_BRIDGE_NET:
            return False
        return any(addr in net for net in _LAN_V4_NETS)
    return any(addr in net for net in _LAN_V6_NETS)


def hash_remote_password(password: str, salt: bytes | None = None) -> str:
    pw = (password or "").strip()
    if not (4 <= len(pw) <= 128):
        raise ValueError("个人访问密码长度须在 4 至 128 位之间")
    salt_bytes = salt if salt is not None else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt_bytes, REMOTE_PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${salt_bytes.hex()}${dk.hex()}"


def verify_remote_password(password: str, stored_hash: str) -> bool:
    cand = (password or "").strip()
    if not cand or len(cand) > 256 or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected_dk = bytes.fromhex(parts[2])
    except ValueError:
        return False
    if not salt or not expected_dk:
        return False
    actual_dk = hashlib.pbkdf2_hmac("sha256", cand.encode("utf-8"), salt, REMOTE_PBKDF2_ITERATIONS)
    return hmac.compare_digest(actual_dk, expected_dk)


def is_safe_user_error(exc: BaseException) -> bool:
    if not isinstance(exc, ValueError) or isinstance(exc, (json.JSONDecodeError, UnicodeDecodeError)):
        return False
    msg = str(exc).strip()
    if not msg:
        return False
    low = msg.lower()
    return not low.startswith(
        (
            "invalid literal for int()",
            "could not convert string to float",
            "fernet key must be",
            "expecting value:",
            "extra data:",
            "unterminated string",
        )
    )


def normalize_cloud_path(raw: str, default: str = "/Cue影音") -> str:
    val = str(raw if raw is not None else "").strip()
    if not val:
        val = default
    if "\\" in val or ".." in val.split("/"):
        raise ValueError("目标目录须为合法的绝对云盘路径")
    stripped = val.strip("/")
    return "/" if not stripped else posixpath.normpath("/" + stripped)


def normalize_magnet(value: str) -> tuple[str, str]:
    if not isinstance(value, str):
        raise ValueError("需要有效的 BitTorrent v1 磁力链接")
    raw = value.strip()
    if len(raw) > 16384 or raw[:8].lower() != "magnet:?":
        raise ValueError("需要有效的 BitTorrent v1 磁力链接")
    q_str = raw[8:]
    info_hash = ""
    btih_span: tuple[int, int] | None = None
    for m in re.finditer(r"(?:^|[&;])([xX][tT])=([^&;]*)", q_str):
        xt_raw = unquote(m.group(2))
        if xt_raw.lower().startswith("urn:btih:"):
            h = xt_raw[9:].strip()
            if re.fullmatch(r"[a-fA-F0-9]{40}", h):
                info_hash = h.lower()
                btih_span = m.span()
                break
            if re.fullmatch(r"[a-zA-Z2-7]{32}", h):
                info_hash = base64.b32decode(h.upper()).hex()
                btih_span = m.span()
                break
    if not info_hash or btih_span is None:
        raise ValueError("磁力链接缺少有效的 BTIH；暂不支持纯 v2 种子")
    s_idx, e_idx = btih_span
    sep = q_str[s_idx] if q_str[s_idx] in ("&", ";") else ""
    canonical = f"magnet:?{q_str[:s_idx]}{sep}xt=urn:btih:{info_hash}{q_str[e_idx:]}"
    return canonical, info_hash


def magnet_hash(value):
    _, h = normalize_magnet(value)
    return h


def torrent_magnet(data):
    if len(data) > 8 * 1024 * 1024:
        raise ValueError("种子文件超过 8 MiB")
    info_span = None

    def parse(pos, depth=0):
        nonlocal info_span
        if depth > 64 or pos >= len(data):
            raise ValueError("无效种子")
        start = pos
        kind = data[pos : pos + 1]
        if kind == b"i":
            end = data.find(b"e", pos)
            raw = data[pos + 1 : end]
            if end < 0 or not re.fullmatch(rb"0|-?[1-9][0-9]*", raw):
                raise ValueError("无效整数")
            return int(raw), end + 1
        if kind in (b"d", b"l"):
            value = {} if kind == b"d" else []
            pos += 1
            while pos < len(data) and data[pos : pos + 1] != b"e":
                key, pos = parse(pos, depth + 1)
                if kind == b"d":
                    if not isinstance(key, bytes) or key in value:
                        raise ValueError("无效或重复的字典键")
                    item_start = pos
                    item, pos = parse(pos, depth + 1)
                    value[key] = item
                    if depth == 0 and key == b"info":
                        info_span = (item_start, pos)
                else:
                    value.append(key)
            if pos >= len(data):
                raise ValueError("种子数据不完整")
            return value, pos + 1
        colon = data.find(b":", pos, pos + 20)
        if colon < 0 or not re.fullmatch(rb"0|[1-9][0-9]*", data[start:colon]):
            raise ValueError("无效字符串长度")
        end = colon + 1 + int(data[start:colon])
        if end > len(data):
            raise ValueError("种子数据不完整")
        return data[colon + 1 : end], end

    value, end = parse(0)
    if end != len(data) or not isinstance(value, dict) or not isinstance(value.get(b"info"), dict):
        raise ValueError("缺少 info 字典或有尾随数据")
    if b"pieces" not in value[b"info"]:
        raise ValueError("暂不支持纯 v2 种子")
    return "magnet:?xt=urn:btih:" + hashlib.sha1(data[slice(*info_span)]).hexdigest()


def private_file(path, value, validator=None):
    p = Path(path)
    if p.exists():
        with contextlib.suppress(OSError):
            os.chmod(p, 0o600)
        existing = p.read_text(encoding="utf-8").strip()
        if existing:
            if validator is not None:
                validator(existing)
            return existing
    fd, tmp_name = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.")
    try:
        with contextlib.suppress(OSError):
            os.chmod(tmp_name, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(value)
            f.flush()
            with contextlib.suppress(OSError):
                os.fsync(f.fileno())
        os.replace(tmp_name, p)
        with contextlib.suppress(OSError):
            os.chmod(p, 0o600)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    return value


def acquire_instance_lock(lock_path):
    """Acquire a non-blocking cross-platform single-instance file lock (POSIX fcntl / Windows msvcrt)."""
    fh = open(lock_path, "a+", encoding="utf-8")
    try:
        if os.name == "nt":
            import msvcrt

            fh.seek(0, os.SEEK_END)
            if fh.tell() == 0:
                fh.write("0")
                fh.flush()
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fh
    except OSError:
        fh.close()
        raise RuntimeError("该数据目录已有 Cue 实例在运行，只支持单进程部署") from None


def safe_folder(title):
    return re.sub(r'[\x00-\x1f/\\:*?"<>|]', "_", title).strip(" .")[:100] or "Untitled"


_TECH_CUT_RE = re.compile(
    r"(?i)(?:^|[\s._\-\[\]【】()]|(?<=[\u4e00-\u9fff]))(?:2160p|1080[pi]|720p|480p|UHD|ULTRAHD|Blu-?Ray|BDMV|BDRip|WEB-?DL|WEBRip|HDTV|REMUX|HEVC|AVC|x264|x265|H\.?26[45]|Atmos|TrueHD|DTS(?:-HD)?|DDP?\d|DoVi|HDR\d*\+?|120fps|60fps)(?![A-Za-z0-9])"
)
_BRACKET_MOD_RE = re.compile(
    r"[\[【][^\]】]*(?:字幕|音轨|国语|国英|粤语|双语|简繁|特效|帧率|高码|版本|杜比|HDR|原盘|BDMV|ISO|DIY|4ksj|cmct|rarbg|dreamhd|parkhd|www\.|\.com|\.cn|\.net|\d+(?:\.\d+)?\s*[GM]B?)[^\]】]*[\]】]",
    re.I,
)


def clean_folder_title(title: str) -> str:
    s = str(title or "").strip()
    if not s:
        return "Untitled"
    s = re.sub(r"\.(?:torrent|mkv|mp4|avi|iso|ts|m2ts)$", "", s, flags=re.I)
    s = re.sub(r"^\d{3,6}[\s._-]+(?=[A-Za-z\u4e00-\u9fff\[【])", "", s)
    s = _BRACKET_MOD_RE.sub(" ", s)
    if re.match(r"^[\[【][^\]】]+[\]】]", s):
        s = re.sub(r"^[\[【]([^\]】]+)[\]】]", r"\1 ", s, count=1)
    s = re.sub(r"[\[【][^\]】]*[\]】]", " ", s)
    m_tech = _TECH_CUT_RE.search(s)
    if m_tech and m_tech.start() > 0:
        s = s[: m_tech.start()]
    s = re.sub(r"(?<=[\u4e00-\u9fff])(?:4k|2160p|1080[pi]|uhd|bd)(?![A-Za-z0-9])", "", s, flags=re.I)
    s = re.sub(r"[._]+", " ", s)
    s = re.sub(r"-\d{4,6}$", "", s)
    s = re.sub(r"\s+", " ", s).strip(" ._-()[]【】")
    return s or str(title).strip() or "Untitled"


class Store:
    DEMO_CACHE_MAX = 4096

    def __init__(self, directory, demo_mode: bool | None = None):
        self.directory = Path(directory)
        self.demo_mode = (
            demo_mode
            if demo_mode is not None
            else os.environ.get("CUE_DEMO_MODE", "").strip().lower() in ("1", "true", "yes")
        )
        self._demo_lock = threading.Lock()
        self._demo_resources: OrderedDict[str, dict] = OrderedDict()
        perm_msg = (
            f"数据目录无写入权限（{self.directory}）。Docker 部署请使用具名卷（如 cue-data:/data），"
            f"或将宿主机挂载目录授权给容器运行用户 UID 10001（chown -R 10001:10001 目录 或 chmod 700）。"
        )
        try:
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            with contextlib.suppress(OSError):
                os.chmod(self.directory, 0o700)

            def _check_fernet(k: str) -> None:
                try:
                    Fernet(k.encode())
                except Exception as exc:
                    raise ValueError("密钥文件 master.key 已损坏，请从备份恢复或检查数据目录") from exc

            key_str = private_file(
                self.directory / "master.key", Fernet.generate_key().decode(), validator=_check_fernet
            )
            self.cipher = Fernet(key_str.encode())
            self.token = private_file(self.directory / "admin.token", secrets.token_urlsafe(32))
            self.path = self.directory / "cinebridge.db"
            self._last_resource_cleanup = 0.0
            with self.db() as db:
                db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS connections(id TEXT PRIMARY KEY, name TEXT NOT NULL,
                  kind TEXT NOT NULL, config TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, title TEXT NOT NULL, magnet TEXT NOT NULL,
                  info_hash TEXT NOT NULL, downloader_id TEXT NOT NULL, folder TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'queued', progress REAL NOT NULL DEFAULT 0,
                  message TEXT NOT NULL DEFAULT '', files TEXT NOT NULL DEFAULT '[]',
                  target TEXT NOT NULL DEFAULT '',
                  created REAL NOT NULL, updated REAL NOT NULL, UNIQUE(info_hash,downloader_id));
                CREATE TABLE IF NOT EXISTS resources(id TEXT PRIMARY KEY, source_id TEXT NOT NULL,
                  title TEXT NOT NULL, data TEXT NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS subscriptions(id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS watchlist(id TEXT PRIMARY KEY, subscription_id TEXT NOT NULL,
                  subject_id TEXT NOT NULL, title TEXT NOT NULL, year INTEGER, status TEXT NOT NULL,
                  task_id TEXT, last_search REAL NOT NULL DEFAULT 0, UNIQUE(subscription_id,subject_id));
                CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT,
                  created REAL NOT NULL, message TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS custom_lists(id TEXT PRIMARY KEY, name TEXT NOT NULL,
                  created REAL NOT NULL, updated REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS custom_list_items(id TEXT PRIMARY KEY, list_id TEXT NOT NULL,
                  title TEXT NOT NULL, year INTEGER NOT NULL DEFAULT 0, poster TEXT NOT NULL DEFAULT '',
                  query TEXT NOT NULL DEFAULT '',
                  monitor INTEGER NOT NULL DEFAULT 0, auto_download INTEGER NOT NULL DEFAULT 0,
                  status TEXT NOT NULL DEFAULT '', best_magnet TEXT NOT NULL DEFAULT '',
                  best_name TEXT NOT NULL DEFAULT '', best_resolution INTEGER NOT NULL DEFAULT 0,
                  last_search REAL NOT NULL DEFAULT 0, task_id TEXT NOT NULL DEFAULT '',
                  last_error TEXT NOT NULL DEFAULT '',
                  sort_order INTEGER NOT NULL DEFAULT 0,
                  created REAL NOT NULL, UNIQUE(list_id, title, year));
                CREATE INDEX IF NOT EXISTS idx_resources_source_created ON resources(source_id, created DESC);
                CREATE INDEX IF NOT EXISTS idx_resources_created ON resources(created);
                CREATE INDEX IF NOT EXISTS idx_tasks_created ON tasks(created DESC);
                CREATE INDEX IF NOT EXISTS idx_watchlist_subject ON watchlist(subject_id);
                CREATE INDEX IF NOT EXISTS idx_custom_list_items_list ON custom_list_items(list_id, created);
                """)
                columns = {r[1] for r in db.execute("PRAGMA table_info(watchlist)")}
                if "cover" not in columns:
                    db.execute("ALTER TABLE watchlist ADD COLUMN cover TEXT NOT NULL DEFAULT ''")
                if "best_magnet" not in columns:
                    db.execute("ALTER TABLE watchlist ADD COLUMN best_magnet TEXT NOT NULL DEFAULT ''")
                if "best_name" not in columns:
                    db.execute("ALTER TABLE watchlist ADD COLUMN best_name TEXT NOT NULL DEFAULT ''")
                if "best_resolution" not in columns:
                    db.execute("ALTER TABLE watchlist ADD COLUMN best_resolution INTEGER NOT NULL DEFAULT 0")
                task_columns = {r[1] for r in db.execute("PRAGMA table_info(tasks)")}
                if "target" not in task_columns:
                    db.execute("ALTER TABLE tasks ADD COLUMN target TEXT NOT NULL DEFAULT ''")
                custom_item_columns = {r[1] for r in db.execute("PRAGMA table_info(custom_list_items)")}
                if "query" not in custom_item_columns:
                    db.execute("ALTER TABLE custom_list_items ADD COLUMN query TEXT NOT NULL DEFAULT ''")
                for column, ddl in (
                    ("monitor", "INTEGER NOT NULL DEFAULT 0"),
                    ("auto_download", "INTEGER NOT NULL DEFAULT 0"),
                    ("status", "TEXT NOT NULL DEFAULT ''"),
                    ("best_magnet", "TEXT NOT NULL DEFAULT ''"),
                    ("best_name", "TEXT NOT NULL DEFAULT ''"),
                    ("best_resolution", "INTEGER NOT NULL DEFAULT 0"),
                    ("last_search", "REAL NOT NULL DEFAULT 0"),
                    ("task_id", "TEXT NOT NULL DEFAULT ''"),
                    ("last_error", "TEXT NOT NULL DEFAULT ''"),
                    ("sort_order", "INTEGER NOT NULL DEFAULT 0"),
                ):
                    if column not in custom_item_columns:
                        db.execute(f"ALTER TABLE custom_list_items ADD COLUMN {column} {ddl}")
        except PermissionError as exc:
            raise PermissionError(perm_msg) from exc
        except sqlite3.OperationalError as exc:
            if "readonly" in str(exc).lower() or not os.access(self.directory, os.W_OK):
                raise PermissionError(perm_msg) from exc
            raise
        for db_file in (self.path, Path(f"{self.path}-wal"), Path(f"{self.path}-shm")):
            if db_file.exists():
                with contextlib.suppress(OSError):
                    os.chmod(db_file, 0o600)
        if not self.demo_mode:
            self.cleanup_resources()

    def seed_public_gateway(self, url):
        """Connect the public search gateway once on first start; deleting it is respected."""
        marker = self.directory / "public-gateway.seeded"
        if not url or marker.exists():
            return
        if not any(c["kind"] == "gateway" for c in self.connections()):
            self.save_connection({"name": "云端检索", "kind": "gateway", "config": {"url": url, "token": ""}, "enabled": True})
        marker.write_text(url + "\n", encoding="utf-8")

    @contextlib.contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=15000")
        try:
            with db:
                yield db
        finally:
            db.close()

    @contextlib.contextmanager
    def write_db(self):
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=15000")
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            db.execute("COMMIT")
        except BaseException:
            with contextlib.suppress(sqlite3.Error):
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def event(self, message):
        with self.db() as db:
            db.execute("INSERT INTO events(created,message) VALUES (?,?)", (time.time(), message))
            db.execute("DELETE FROM events WHERE id < (SELECT MAX(id)-1000 FROM events)")

    def events(self):
        with self.db() as db:
            return [dict(x) for x in db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 30")]

    def get_setting(self, key, default=""):
        with self.db() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key, value):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", (key, str(value)))

    def get_secret_setting(self, key, default=""):
        raw = self.get_setting(key, "")
        if not raw:
            return default
        try:
            return self.cipher.decrypt(raw.encode()).decode()
        except (InvalidToken, ValueError, TypeError, UnicodeDecodeError):
            return default

    def set_secret_setting(self, key, value):
        value = str(value or "")
        encrypted = self.cipher.encrypt(value.encode()).decode() if value else ""
        self.set_setting(key, encrypted)

    def all_settings(self):
        with self.db() as db:
            return {r[0]: r[1] for r in db.execute("SELECT key,value FROM settings")}

    def has_remote_password(self) -> bool:
        return bool(self.get_setting("remote_password_hash", ""))

    def set_remote_password(self, password: str) -> str:
        pw_hash = hash_remote_password(password)
        new_secret = secrets.token_hex(32)
        with self.write_db() as db:
            db.execute(
                "INSERT OR REPLACE INTO settings(key,value) VALUES ('remote_password_hash', ?)",
                (pw_hash,),
            )
            db.execute(
                "INSERT OR REPLACE INTO settings(key,value) VALUES ('remote_auth_secret', ?)",
                (new_secret,),
            )
        return new_secret

    def clear_remote_password(self) -> str:
        new_secret = secrets.token_hex(32)
        with self.write_db() as db:
            db.execute("DELETE FROM settings WHERE key='remote_password_hash'")
            db.execute(
                "INSERT OR REPLACE INTO settings(key,value) VALUES ('remote_auth_secret', ?)",
                (new_secret,),
            )
        return new_secret

    def check_remote_password(self, password: str) -> bool:
        stored = self.get_setting("remote_password_hash", "")
        if not stored:
            return False
        return verify_remote_password(password, stored)

    def sign_remote_session(self, now: float | None = None, ttl: int = REMOTE_SESSION_TTL) -> str:
        secret = self.get_setting("remote_auth_secret", "")
        if not secret:
            secret = secrets.token_hex(32)
            self.set_setting("remote_auth_secret", secret)
        base_ts = int(time.time() if now is None else now)
        exp = base_ts + int(ttl)
        sig = hmac.new(secret.encode("utf-8"), f"cue-remote:{exp}".encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{exp}.{sig}"

    def verify_remote_session(self, token: str, now: float | None = None) -> bool:
        if not token or "." not in token:
            return False
        with self.db() as db:
            rows = dict(
                db.execute(
                    "SELECT key, value FROM settings WHERE key IN ('remote_password_hash', 'remote_auth_secret')"
                ).fetchall()
            )
        if not rows.get("remote_password_hash") or not rows.get("remote_auth_secret"):
            return False
        exp_str, _, sig_str = token.partition(".")
        if not exp_str.isdigit() or not sig_str:
            return False
        exp = int(exp_str)
        cur_ts = int(time.time() if now is None else now)
        if exp <= cur_ts or exp > cur_ts + REMOTE_SESSION_TTL + 86400:
            return False
        secret = rows["remote_auth_secret"]
        expected_sig = hmac.new(
            secret.encode("utf-8"), f"cue-remote:{exp}".encode("utf-8"), hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(sig_str, expected_sig)

    def save_connection(self, obj):
        from urllib.parse import urlsplit

        cid = obj.get("id") or uuid.uuid4().hex
        kind = obj["kind"]
        if kind not in ("alist", "json", "cd2", "gateway", "prowlarr", "xunlei"):
            raise ValueError("未知连接类型")
        with self.write_db() as db:
            config = dict(obj.get("config", {}))
            if obj.get("id"):
                old_row = db.execute("SELECT * FROM connections WHERE id=?", (cid,)).fetchone()
                old = self._decode_connection(old_row, private=True) if old_row else None
                if old and not old.get("broken") and old["kind"] == kind:
                    if kind == "xunlei":
                        if not config.get("account"):
                            config["account"] = old["config"].get("account", "")
                        # Preserve only when omitted; explicit empty values clear a field.
                        for field in ("download_path", "auto_category", "min_free_gb"):
                            if field not in config:
                                config[field] = old["config"].get(field, "")
                    else:
                        # Prowlarr only accepts url + token; preserving empty
                        # username/password keys would make its own validation fail.
                        preserve_fields = (
                            ("token",)
                            if kind in ("gateway", "prowlarr")
                            else ("token", "username", "password")
                        )
                        for field in preserve_fields:
                            if not config.get(field):
                                config[field] = old["config"].get(field, "")
            if kind == "xunlei":
                # Xunlei owns the directory list; X_Cue may optionally select one entry by path.
                # `root` stays absolute only to satisfy Cue's local task model.
                config["root"] = "/"
            else:
                url = urlsplit(config.get("url", ""))
                if (
                    url.scheme not in ("http", "https")
                    or not url.hostname
                    or url.username
                    or url.password
                    or url.fragment
                ):
                    raise ValueError("连接地址须为 HTTP(S)，凭据请填写在令牌字段")
                if kind == "gateway" and (url.scheme != "https" or url.query or set(config) - {"url", "token"}):
                    raise ValueError("云端网关须使用 HTTPS，仅填写网关地址和访问令牌")
                if kind in ("alist", "cd2", "prowlarr", "xunlei") and url.query:
                    raise ValueError("服务地址不能包含查询参数")
                if kind == "prowlarr" and set(config) - {"url", "token"}:
                    raise ValueError("Prowlarr 仅填写根地址和 API Key")
                if kind == "prowlarr" and not str(config.get("token") or "").strip():
                    raise ValueError("Prowlarr 需要填写 API Key")
                if kind == "cd2" and "root" in config:
                    config["root"] = normalize_cloud_path(config.get("root"), default="/")
            encrypted = self.cipher.encrypt(json.dumps(config).encode()).decode()
            db.execute(
                "INSERT INTO connections VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "name=excluded.name,kind=excluded.kind,config=excluded.config,enabled=excluded.enabled",
                (cid, obj["name"][:100], kind, encrypted, int(obj.get("enabled", True))),
            )
            saved_row = db.execute("SELECT * FROM connections WHERE id=?", (cid,)).fetchone()
        return self._decode_connection(saved_row, private=False)

    def _decode_connection(self, row, private=False):
        out = dict(row)
        try:
            cfg = json.loads(self.cipher.decrypt(out["config"].encode()))
            if not isinstance(cfg, dict):
                raise ValueError("invalid config")
            out["config"] = cfg
        except (InvalidToken, ValueError, TypeError):
            out["config"] = {}
            out["enabled"] = 0
            out["broken"] = True
            if not private:
                out["has_token"] = False
                out["has_cookie"] = False
                out["has_login"] = False
            return out
        if not private:
            out["has_token"] = bool(out["config"].pop("token", None))
            out["has_cookie"] = bool(out["config"].pop("cookie", None))
            out["has_login"] = bool(out["config"].pop("username", None))
            out["config"].pop("password", None)
        return out

    def connection(self, cid, private=False):
        with self.db() as db:
            row = db.execute("SELECT * FROM connections WHERE id=?", (cid,)).fetchone()
        return self._decode_connection(row, private) if row else None

    def connections(self, private=False):
        with self.db() as db:
            rows = db.execute("SELECT * FROM connections ORDER BY rowid").fetchall()
        return [self._decode_connection(row, private) for row in rows]

    def delete_connection(self, cid):
        with self.write_db() as db:
            if db.execute(
                "SELECT 1 FROM tasks WHERE downloader_id=? AND status NOT IN ('completed','cancelled')",
                (cid,),
            ).fetchone():
                raise ValueError("连接仍有关联任务，请先处理任务")
            for (raw_sub,) in db.execute("SELECT data FROM subscriptions ORDER BY rowid").fetchall():
                with contextlib.suppress(ValueError, TypeError):
                    sub = json.loads(raw_sub)
                    if isinstance(sub, dict) and sub.get("downloader_id") == cid:
                        raise ValueError("连接仍被订阅使用")
            db.execute("DELETE FROM connections WHERE id=?", (cid,))

    CUSTOM_LIST_MAX = 100
    CUSTOM_LIST_ITEM_MAX = 500

    @staticmethod
    def _clean_custom_list_name(name) -> str:
        value = re.sub(r"\s+", " ", str(name or "")).strip()
        if not 1 <= len(value) <= 40:
            raise ValueError("片单名称需为 1 至 40 个字符")
        return value

    @staticmethod
    def _safe_custom_list_poster(poster) -> str:
        value = str(poster or "").strip()
        if not value:
            return ""
        if len(value) > 512 or any(ord(ch) < 32 for ch in value) or "\\" in value:
            raise ValueError("海报地址格式不正确")
        parts = urlsplit(value)
        path = unquote(parts.path)
        if (
            parts.scheme
            or parts.netloc
            or parts.fragment
            or not (path.startswith("/api/") or path.startswith("/static/"))
            or ".." in path.split("/")
        ):
            raise ValueError("海报地址格式不正确")
        return value

    def _custom_list_items(self, db, list_id):
        rows = db.execute(
            "SELECT id, title, year, poster, query, monitor, auto_download, status, best_magnet, "
            "best_name, best_resolution, last_search, task_id, last_error, sort_order, created "
            "FROM custom_list_items WHERE list_id=? ORDER BY sort_order ASC, created ASC, rowid ASC",
            (list_id,),
        ).fetchall()
        return [
            {
                "id": row["id"],
                "title": row["title"],
                "year": row["year"] or None,
                "poster": row["poster"],
                "query": row["query"],
                "monitor": bool(row["monitor"]),
                "auto_download": bool(row["auto_download"]),
                "status": row["status"],
                "best_magnet": row["best_magnet"],
                "best_name": row["best_name"],
                "best_resolution": row["best_resolution"],
                "last_search": row["last_search"],
                "task_id": row["task_id"],
                "last_error": row["last_error"],
                "sort_order": row["sort_order"],
                "created": row["created"],
            }
            for row in rows
        ]

    def _custom_list_from_row(self, db, row):
        return {
            "id": row["id"],
            "name": row["name"],
            "created": row["created"],
            "updated": row["updated"],
            "items": self._custom_list_items(db, row["id"]),
        }

    def custom_playlists(self):
        with self.db() as db:
            rows = db.execute("SELECT * FROM custom_lists ORDER BY created ASC, rowid ASC").fetchall()
            return [self._custom_list_from_row(db, row) for row in rows]

    def custom_playlist(self, list_id):
        with self.db() as db:
            row = db.execute("SELECT * FROM custom_lists WHERE id=?", (list_id,)).fetchone()
            return self._custom_list_from_row(db, row) if row else None

    def create_custom_playlist(self, name):
        clean_name = self._clean_custom_list_name(name)
        now = time.time()
        list_id = uuid.uuid4().hex
        with self.write_db() as db:
            count = db.execute("SELECT COUNT(*) FROM custom_lists").fetchone()[0]
            if count >= self.CUSTOM_LIST_MAX:
                raise ValueError(f"最多创建 {self.CUSTOM_LIST_MAX} 个自建片单")
            for row in db.execute("SELECT name FROM custom_lists").fetchall():
                if str(row["name"]).casefold() == clean_name.casefold():
                    raise ValueError("已存在同名片单")
            db.execute(
                "INSERT INTO custom_lists(id, name, created, updated) VALUES (?,?,?,?)",
                (list_id, clean_name, now, now),
            )
            row = db.execute("SELECT * FROM custom_lists WHERE id=?", (list_id,)).fetchone()
            return self._custom_list_from_row(db, row)

    def rename_custom_playlist(self, list_id, name):
        clean_name = self._clean_custom_list_name(name)
        with self.write_db() as db:
            row = db.execute("SELECT * FROM custom_lists WHERE id=?", (list_id,)).fetchone()
            if not row:
                raise ValueError("片单不存在")
            for other in db.execute("SELECT id, name FROM custom_lists WHERE id<>?", (list_id,)).fetchall():
                if str(other["name"]).casefold() == clean_name.casefold():
                    raise ValueError("已存在同名片单")
            now = time.time()
            db.execute("UPDATE custom_lists SET name=?, updated=? WHERE id=?", (clean_name, now, list_id))
            saved = db.execute("SELECT * FROM custom_lists WHERE id=?", (list_id,)).fetchone()
            return self._custom_list_from_row(db, saved)

    def delete_custom_playlist(self, list_id):
        with self.write_db() as db:
            if not db.execute("SELECT 1 FROM custom_lists WHERE id=?", (list_id,)).fetchone():
                raise ValueError("片单不存在")
            db.execute("DELETE FROM custom_list_items WHERE list_id=?", (list_id,))
            db.execute("DELETE FROM custom_lists WHERE id=?", (list_id,))

    def add_custom_playlist_item(
        self,
        list_id,
        title,
        year=None,
        poster="",
        query="",
        monitor=False,
        auto_download=False,
    ):
        clean_title = re.sub(r"\s+", " ", str(title or "")).strip()
        if not 1 <= len(clean_title) <= 200:
            raise ValueError("影片名称需为 1 至 200 个字符")
        clean_query = re.sub(r"\s+", " ", str(query or "")).strip() or clean_title
        if len(clean_query) > 200:
            raise ValueError("检索词不能超过 200 个字符")
        try:
            clean_year = 0 if year in (None, "") else int(year)
        except (TypeError, ValueError):
            raise ValueError("影片年份格式不正确") from None
        if clean_year and not 1880 <= clean_year <= 2200:
            raise ValueError("影片年份格式不正确")
        clean_poster = self._safe_custom_list_poster(poster)
        monitor = bool(monitor or auto_download)
        auto_download = bool(auto_download and monitor)
        now = time.time()
        with self.write_db() as db:
            if not db.execute("SELECT 1 FROM custom_lists WHERE id=?", (list_id,)).fetchone():
                raise ValueError("片单不存在")
            count = db.execute(
                "SELECT COUNT(*) FROM custom_list_items WHERE list_id=?", (list_id,)
            ).fetchone()[0]
            if count >= self.CUSTOM_LIST_ITEM_MAX:
                raise ValueError(f"单个片单最多保存 {self.CUSTOM_LIST_ITEM_MAX} 部影片")
            duplicate = db.execute(
                "SELECT 1 FROM custom_list_items WHERE list_id=? AND title=? COLLATE NOCASE AND year=?",
                (list_id, clean_title, clean_year),
            ).fetchone()
            if duplicate:
                raise ValueError("这部影片已在片单中")
            item_id = uuid.uuid4().hex
            next_order = db.execute(
                "SELECT COALESCE(MAX(sort_order), -1) + 1 FROM custom_list_items WHERE list_id=?",
                (list_id,),
            ).fetchone()[0]
            db.execute(
                "INSERT INTO custom_list_items(id, list_id, title, year, poster, query, monitor, "
                "auto_download, status, sort_order, created) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    item_id,
                    list_id,
                    clean_title,
                    clean_year,
                    clean_poster,
                    clean_query,
                    1 if monitor else 0,
                    1 if auto_download else 0,
                    "waiting" if monitor else "",
                    next_order,
                    now,
                ),
            )
            db.execute("UPDATE custom_lists SET updated=? WHERE id=?", (now, list_id))
            return {
                "id": item_id,
                "title": clean_title,
                "year": clean_year or None,
                "poster": clean_poster,
                "query": clean_query,
                "monitor": monitor,
                "auto_download": auto_download,
                "status": "waiting" if monitor else "",
                "best_magnet": "",
                "best_name": "",
                "best_resolution": 0,
                "last_search": 0,
                "task_id": "",
                "last_error": "",
                "sort_order": next_order,
                "created": now,
            }

    def reorder_custom_playlist_items(self, list_id, item_ids):
        clean_ids = [str(item_id or "") for item_id in item_ids or []]
        if any(not item_id for item_id in clean_ids) or len(set(clean_ids)) != len(clean_ids):
            raise ValueError("片单排序包含无效条目")
        with self.write_db() as db:
            if not db.execute("SELECT 1 FROM custom_lists WHERE id=?", (list_id,)).fetchone():
                raise ValueError("片单不存在")
            current = [
                str(row["id"])
                for row in db.execute(
                    "SELECT id FROM custom_list_items WHERE list_id=? ORDER BY sort_order ASC, created ASC, rowid ASC",
                    (list_id,),
                ).fetchall()
            ]
            if set(clean_ids) != set(current):
                raise ValueError("片单条目已变化，请刷新后再调整顺序")
            now = time.time()
            for index, item_id in enumerate(clean_ids):
                db.execute(
                    "UPDATE custom_list_items SET sort_order=? WHERE id=? AND list_id=?",
                    (index, item_id, list_id),
                )
            db.execute("UPDATE custom_lists SET updated=? WHERE id=?", (now, list_id))
        return self.custom_playlist(list_id)

    def remove_custom_playlist_item(self, list_id, item_id):
        with self.write_db() as db:
            if not db.execute("SELECT 1 FROM custom_lists WHERE id=?", (list_id,)).fetchone():
                raise ValueError("片单不存在")
            deleted = db.execute(
                "DELETE FROM custom_list_items WHERE id=? AND list_id=?", (item_id, list_id)
            ).rowcount
            if not deleted:
                raise ValueError("片单条目不存在")
            db.execute("UPDATE custom_lists SET updated=? WHERE id=?", (time.time(), list_id))

    def set_custom_playlist_item_monitor(
        self, list_id, item_id, monitor=None, auto_download=None
    ):
        with self.write_db() as db:
            row = db.execute(
                "SELECT * FROM custom_list_items WHERE id=? AND list_id=?", (item_id, list_id)
            ).fetchone()
            if not row:
                raise ValueError("片单条目不存在")
            new_monitor = bool(row["monitor"]) if monitor is None else bool(monitor)
            new_auto = bool(row["auto_download"]) if auto_download is None else bool(auto_download)
            if auto_download is True and not new_monitor:
                new_monitor = True
            if not new_monitor:
                new_auto = False
            old_monitor = bool(row["monitor"])
            old_auto = bool(row["auto_download"])
            status = str(row["status"] or "")
            last_search = float(row["last_search"] or 0)
            if new_monitor and (not old_monitor or new_auto != old_auto):
                status = "waiting"
                last_search = 0
            elif not new_monitor:
                status = ""
                last_search = 0
            db.execute(
                "UPDATE custom_list_items SET monitor=?, auto_download=?, status=?, last_search=?, "
                "last_error=CASE WHEN ?=0 THEN '' ELSE last_error END WHERE id=?",
                (1 if new_monitor else 0, 1 if new_auto else 0, status, last_search, 1 if new_monitor else 0, item_id),
            )
            db.execute("UPDATE custom_lists SET updated=? WHERE id=?", (time.time(), list_id))
            saved = db.execute(
                "SELECT * FROM custom_list_items WHERE id=? AND list_id=?", (item_id, list_id)
            ).fetchone()
            return self._custom_list_item_from_row(saved)

    def _custom_list_item_from_row(self, row):
        return {
            "id": row["id"],
            "title": row["title"],
            "year": row["year"] or None,
            "poster": row["poster"],
            "query": row["query"],
            "monitor": bool(row["monitor"]),
            "auto_download": bool(row["auto_download"]),
            "status": row["status"],
            "best_magnet": row["best_magnet"],
            "best_name": row["best_name"],
            "best_resolution": row["best_resolution"],
            "last_search": row["last_search"],
            "task_id": row["task_id"],
            "last_error": row["last_error"],
            "created": row["created"],
        }

    def monitor_custom_playlist_items(self):
        with self.db() as db:
            rows = db.execute(
                "SELECT i.* FROM custom_list_items i JOIN custom_lists l ON l.id=i.list_id "
                "WHERE i.monitor=1 ORDER BY i.created ASC, i.rowid ASC"
            ).fetchall()
        return [self._custom_list_item_from_row(row) for row in rows]

    def enqueue(self, title, magnet, downloader_id, root, target=""):
        canonical_magnet, h = normalize_magnet(magnet)
        if not isinstance(root, str) or not root.startswith("/") or ".." in root.split("/") or "\\" in root:
            raise ValueError("目标目录须为绝对路径")
        norm_root = normalize_cloud_path(root, default="/")
        clean_name = clean_folder_title(title)
        folder = norm_root.rstrip("/") + "/" + safe_folder(clean_name) + " [" + h[:8] + "]"
        now = time.time()
        with self.write_db() as db:
            existing = db.execute(
                "SELECT id, status FROM tasks WHERE info_hash=? AND downloader_id=?", (h, downloader_id)
            ).fetchone()
            if existing:
                tid, old_status = existing[0], existing[1]
                if old_status in ("cancelled", "failed"):
                    db.execute(
                        "UPDATE tasks SET title=?,magnet=?,folder=?,target=?,status='queued',progress=0,message='已重新提交',updated=? WHERE id=?",
                        (title[:200], canonical_magnet, folder, str(target or ""), now, tid),
                    )
                elif old_status == "queued":
                    # 同一磁力尚未提交时，以用户最新一次确认的目录为准。
                    db.execute(
                        "UPDATE tasks SET target=?,updated=? WHERE id=?",
                        (str(target or ""), now, tid),
                    )
            else:
                tid = uuid.uuid4().hex
                db.execute(
                    "INSERT INTO tasks(id,title,magnet,info_hash,downloader_id,folder,target,created,updated) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (tid, title[:200], canonical_magnet, h, downloader_id, folder, str(target or ""), now, now),
                )
            saved = db.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
        return self._decode_task(saved)

    def delete_task(self, tid):
        with self.write_db() as db:
            row = db.execute("SELECT status FROM tasks WHERE id=?", (tid,)).fetchone()
            if not row:
                raise ValueError("任务不存在")
            if row[0] == "submitting":
                raise ValueError("任务正在提交中，请稍后再试")
            db.execute(
                "UPDATE watchlist SET task_id=NULL, "
                "status=CASE WHEN status='queued' THEN 'baseline' ELSE status END "
                "WHERE task_id=?",
                (tid,),
            )
            db.execute("DELETE FROM tasks WHERE id=?", (tid,))

    def release_watchlist_task(self, tid, next_status="baseline"):
        with self.write_db() as db:
            db.execute(
                "UPDATE watchlist SET task_id=NULL, status=? WHERE task_id=? AND status='queued'",
                (next_status, tid),
            )

    def unbind_xunlei(self):
        now = time.time()
        with self.write_db() as db:
            xunlei_ids = [
                r[0] for r in db.execute("SELECT id FROM connections WHERE kind='xunlei'").fetchall()
            ]
            for cid in xunlei_ids:
                active_tids = [
                    r[0]
                    for r in db.execute(
                        "SELECT id FROM tasks WHERE downloader_id=? AND status NOT IN ('completed','cancelled')",
                        (cid,),
                    ).fetchall()
                ]
                for tid in active_tids:
                    db.execute(
                        "UPDATE watchlist SET task_id=NULL, status='baseline' WHERE task_id=? AND status='queued'",
                        (tid,),
                    )
                db.execute(
                    "UPDATE tasks SET status='cancelled',message='已解绑迅雷连接',updated=? "
                    "WHERE downloader_id=? AND status NOT IN ('completed','cancelled')",
                    (now, cid),
                )
                db.execute("DELETE FROM connections WHERE id=?", (cid,))
            fallback_row = db.execute(
                "SELECT id FROM connections WHERE kind IN ('xunlei','cd2') AND enabled=1 ORDER BY rowid LIMIT 1"
            ).fetchone()
            fallback_drive_id = fallback_row[0] if fallback_row else ""
            for (raw_sub,) in db.execute("SELECT data FROM subscriptions ORDER BY rowid").fetchall():
                try:
                    sub = json.loads(raw_sub)
                except ValueError:
                    continue
                if sub.get("downloader_id") in xunlei_ids or (not fallback_drive_id and sub.get("auto_download")):
                    if fallback_drive_id and sub.get("auto_download"):
                        sub["downloader_id"] = fallback_drive_id
                    else:
                        sub["auto_download"] = False
                        sub["downloader_id"] = ""
                    db.execute("UPDATE subscriptions SET data=? WHERE id=?", (json.dumps(sub), sub["id"]))
        return xunlei_ids

    @staticmethod
    def _decode_task(row):
        out = dict(row)
        try:
            files = json.loads(out["files"])
            out["files"] = files if isinstance(files, list) else []
        except (ValueError, TypeError):
            out["files"] = []
        return out

    def task(self, tid):
        with self.db() as db:
            row = db.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
        return self._decode_task(row) if row else None

    def tasks(self):
        with self.db() as db:
            rows = db.execute("SELECT * FROM tasks ORDER BY created DESC").fetchall()
        return [self._decode_task(row) for row in rows]

    def update_task(self, tid, **fields):
        allowed = {"status", "progress", "message", "files"}
        if not fields or not fields.keys() <= allowed:
            raise ValueError("非法任务更新")
        if "files" in fields:
            fields["files"] = json.dumps(fields["files"])
        fields["updated"] = time.time()
        with self.db() as db:
            db.execute(
                "UPDATE tasks SET " + ",".join(k + "=?" for k in fields) + " WHERE id=?",
                (*fields.values(), tid),
            )

    def claim(self):
        with self.write_db() as db:
            row = db.execute("SELECT id FROM tasks WHERE status='queued' ORDER BY created LIMIT 1").fetchone()
            if not row:
                return None
            db.execute("UPDATE tasks SET status='submitting',updated=? WHERE id=?", (time.time(), row[0]))
            claimed = db.execute("SELECT * FROM tasks WHERE id=?", (row[0],)).fetchone()
        return self._decode_task(claimed) if claimed else None

    def recover(self):
        with self.write_db() as db:
            db.execute(
                "UPDATE tasks SET status='needs_review',message='服务重启，正在核对远端提交结果' WHERE status='submitting'"
            )

    @staticmethod
    def _prepare_resource(item, source_id, now):
        value = dict(item, source_id=source_id)
        raw_mag = value.get("magnet")
        if isinstance(raw_mag, str) and raw_mag.strip()[:8].lower() == "magnet:?":
            with contextlib.suppress(ValueError):
                norm_mag, h = normalize_magnet(raw_mag)
                value["magnet"] = norm_mag
                value["info_hash"] = h
        rid = hashlib.sha256((source_id + "\n" + json.dumps(item, sort_keys=True)).encode()).hexdigest()[:24]
        value["id"] = rid
        return value, (rid, source_id, item["title"], json.dumps(value), now)

    def cache_resource(self, item, source_id):
        return self.cache_resources([item], source_id)[0]

    def cache_resources(self, items, source_id, ttl_seconds=86400):
        now = time.time()
        values, rows = [], []
        for item in items:
            value, row = self._prepare_resource(item, source_id, now)
            values.append(value)
            rows.append(row)
        if self.demo_mode:
            with self._demo_lock:
                if ttl_seconds > 0 and now - self._last_resource_cleanup >= 300:
                    cutoff = now - ttl_seconds
                    stale = [
                        k
                        for k, v in self._demo_resources.items()
                        if v.get("source_id") != "import" and v.get("_created", 0.0) < cutoff
                    ]
                    for k in stale:
                        self._demo_resources.pop(k, None)
                    self._last_resource_cleanup = now
                for value in values:
                    rid = value["id"]
                    self._demo_resources[rid] = dict(value, _created=now)
                    self._demo_resources.move_to_end(rid)
                while len(self._demo_resources) > self.DEMO_CACHE_MAX:
                    self._demo_resources.popitem(last=False)
            return values
        if not rows and now - self._last_resource_cleanup < 300:
            return values
        with self.write_db() as db:
            if rows:
                db.executemany("INSERT OR REPLACE INTO resources VALUES (?,?,?,?,?)", rows)
            if ttl_seconds > 0 and now - self._last_resource_cleanup >= 300:
                db.execute(
                    "DELETE FROM resources WHERE source_id != 'import' AND created < ?",
                    (now - ttl_seconds,),
                )
                self._last_resource_cleanup = now
        return values

    def cleanup_resources(self, max_age=86400):
        now = time.time()
        if self.demo_mode:
            with self._demo_lock:
                cutoff = now - max_age
                stale = [
                    k
                    for k, v in self._demo_resources.items()
                    if v.get("source_id") != "import" and v.get("_created", 0.0) < cutoff
                ]
                for k in stale:
                    self._demo_resources.pop(k, None)
                self._last_resource_cleanup = now
                return len(stale)
        with self.write_db() as db:
            cur = db.execute(
                "DELETE FROM resources WHERE source_id != 'import' AND created < ?",
                (now - max_age,),
            )
            self._last_resource_cleanup = now
            return cur.rowcount

    def update_resource_magnet(self, rid, magnet):
        norm_mag, h = normalize_magnet(magnet)
        if self.demo_mode:
            with self._demo_lock:
                entry = self._demo_resources.get(rid)
                if not entry:
                    return None
                entry["magnet"] = norm_mag
                entry["info_hash"] = h
                self._demo_resources.move_to_end(rid)
                out = dict(entry)
                out.pop("_created", None)
                return out
        with self.write_db() as db:
            row = db.execute("SELECT data FROM resources WHERE id=?", (rid,)).fetchone()
            if not row:
                return None
            try:
                value = json.loads(row[0])
            except ValueError:
                return None
            if value.get("magnet") == norm_mag and value.get("info_hash") == h:
                return value
            value["magnet"] = norm_mag
            value["info_hash"] = h
            db.execute("UPDATE resources SET data=? WHERE id=?", (json.dumps(value), rid))
            return value

    def resource(self, rid):
        if self.demo_mode:
            with self._demo_lock:
                entry = self._demo_resources.get(rid)
                if entry is not None:
                    self._demo_resources.move_to_end(rid)
                    out = dict(entry)
                    out.pop("_created", None)
                    return out
        with self.db() as db:
            row = db.execute("SELECT data FROM resources WHERE id=?", (rid,)).fetchone()
        if not row:
            return None
        try:
            return json.loads(row[0])
        except ValueError:
            return None

    def imported_resources(self, query):
        needle = query.casefold()
        norm_needle = re.sub(r"[^\w]|_", "", needle)
        if self.demo_mode:
            with self._demo_lock:
                candidates = [
                    {k: v for k, v in entry.items() if k != "_created"}
                    for entry in reversed(self._demo_resources.values())
                    if entry.get("source_id") == "import"
                ]
        else:
            with self.db() as db:
                rows = db.execute(
                    "SELECT data FROM resources WHERE source_id='import' ORDER BY created DESC"
                ).fetchall()
            candidates = []
            for r in rows:
                with contextlib.suppress(ValueError, TypeError):
                    obj = json.loads(r[0])
                    if isinstance(obj, dict):
                        candidates.append(obj)
        out = []
        for obj in candidates:
            title = str(obj.get("title") or "")
            raw_title = str(obj.get("raw_title") or "")
            hay = f"{title} {raw_title}".casefold()
            norm_hay = re.sub(r"[^\w]|_", "", hay)
            if needle in hay or (norm_needle and norm_needle in norm_hay):
                out.append(obj)
        return out

    def save_subscription(self, obj):
        sid = obj.get("id") or uuid.uuid4().hex
        with self.write_db() as db:
            old_row = db.execute("SELECT data FROM subscriptions WHERE id=?", (sid,)).fetchone()
            old = {}
            if old_row:
                with contextlib.suppress(ValueError, TypeError):
                    parsed = json.loads(old_row[0])
                    if isinstance(parsed, dict):
                        old = parsed
            merged = {**old, **obj, "id": sid}
            merged.setdefault("initialized", False)
            merged.setdefault("enabled", True)
            merged.setdefault("last_poll", 0)
            merged.setdefault("message", "")
            db.execute("INSERT OR REPLACE INTO subscriptions VALUES (?,?)", (sid, json.dumps(merged)))
        return merged

    def subscription(self, sid):
        with self.db() as db:
            row = db.execute("SELECT data FROM subscriptions WHERE id=?", (sid,)).fetchone()
        if not row:
            return None
        try:
            return json.loads(row[0])
        except ValueError:
            return None

    def subscriptions(self):
        with self.db() as db:
            rows = db.execute("SELECT data FROM subscriptions ORDER BY rowid").fetchall()
        out = []
        for r in rows:
            with contextlib.suppress(ValueError, TypeError):
                obj = json.loads(r[0])
                if isinstance(obj, dict):
                    out.append(obj)
        return out

    def delete_subscription(self, sid):
        with self.write_db() as db:
            db.execute("DELETE FROM watchlist WHERE subscription_id=?", (sid,))
            db.execute("DELETE FROM subscriptions WHERE id=?", (sid,))

    def watchlist_cover(self, subject_id):
        with self.db() as db:
            row = db.execute(
                "SELECT cover FROM watchlist WHERE subject_id=? AND cover!='' ORDER BY rowid DESC LIMIT 1",
                (subject_id,),
            ).fetchone()
        return row[0] if row else ""

    def watchlist(self):
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM watchlist ORDER BY rowid DESC")]

    def watchlist_item(self, wid):
        with self.db() as db:
            row = db.execute("SELECT * FROM watchlist WHERE id=?", (wid,)).fetchone()
            return dict(row) if row else None

    def watch_item(self, wid):
        with self.write_db() as db:
            row = db.execute("SELECT * FROM watchlist WHERE id=?", (wid,)).fetchone()
            if not row:
                raise ValueError("想看条目不存在")
            can_reset = row["status"] in ("baseline", "needs_review", "waiting", "ready_magnet")
            if not can_reset and row["status"] == "queued":
                tid = row["task_id"]
                t_row = (
                    db.execute("SELECT status, downloader_id FROM tasks WHERE id=?", (tid,)).fetchone()
                    if tid
                    else None
                )
                if not t_row or t_row[0] in ("cancelled", "failed"):
                    can_reset = True
                elif not db.execute("SELECT 1 FROM connections WHERE id=?", (t_row[1],)).fetchone():
                    can_reset = True
            if can_reset:
                db.execute("UPDATE watchlist SET status='waiting', task_id=NULL, last_search=0 WHERE id=?", (wid,))
            updated = db.execute("SELECT * FROM watchlist WHERE id=?", (wid,)).fetchone()
            return dict(updated)

    def watch_all_baseline(self):
        with self.write_db() as db:
            cur = db.execute(
                "UPDATE watchlist SET status='waiting', task_id=NULL, last_search=0 "
                "WHERE status IN ('baseline', 'needs_review') "
                "OR (status='queued' AND (task_id IS NULL OR task_id NOT IN "
                "(SELECT id FROM tasks WHERE status NOT IN ('cancelled', 'failed') "
                "AND downloader_id IN (SELECT id FROM connections))))"
            )
            count = cur.rowcount
            for (raw_sub,) in db.execute("SELECT data FROM subscriptions ORDER BY rowid").fetchall():
                with contextlib.suppress(ValueError, TypeError):
                    sub = json.loads(raw_sub)
                    if isinstance(sub, dict) and sub.get("id"):
                        sub["import_history"] = True
                        db.execute("UPDATE subscriptions SET data=? WHERE id=?", (json.dumps(sub), sub["id"]))
        return count
