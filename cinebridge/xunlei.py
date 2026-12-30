"""Adapter for the official Xunlei NAS client's local API (LocalNas mode).

The official NAS client serves its own UI on a local port and publishes a short-lived
``pan-auth`` token in that page. This adapter reads the same token at runtime and calls
the same ``device/*`` and ``drive/v1/*`` endpoints as the client's own frontend. The token
is never written to disk or logs, and the account's normal Xunlei limits still apply.
"""

from __future__ import annotations

import posixpath
import re
from urllib.parse import urlsplit

import httpx

from .core import normalize_magnet


class XunleiAuthError(ValueError):
    """Raised when the official Xunlei client is unreachable, logged out, or rejects its UI token."""


DOWNLOAD_TASK_TYPES = ("user#download-url", "user#download")
_UI_AUTH_RE = re.compile(r'function\s+uiauth\s*\(\s*value\s*\)\s*\{\s*return\s+"([^"]+)"')
_QUOTA_KEY = "CREATE_USER_DOWNLOAD_TASK_LIMIT_INTERNAL"
_DEFAULT_MIN_FREE_GB = 10.0
_CATEGORY_PATH_HINTS = {
    "movie": ("电影", "movie"),
    "tv": ("剧集", "电视剧", "series"),
    "anime": ("动画", "动漫", "番剧", "anime"),
    "collection": ("合辑", "合集", "collection"),
}
_ANIME_TITLE_HINTS = ("动画", "动漫", "番剧", "anime", "animation")
_COLLECTION_TITLE_HINTS = ("合集", "合辑", "系列", "全集", "collection", "trilogy")
_HTTP_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "User-Agent": "X_Cue/0.8.11 (official Xunlei NAS client local API)",
}


def _normalize_base_url(raw: str) -> str:
    value = str(raw or "").strip().rstrip("/")
    parsed = urlsplit(value)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("迅雷地址须为 HTTP(S)，且不能包含账号密码、查询参数或片段")
    return value


def _short_text(value, limit: int = 140) -> str:
    return str(value or "").strip().replace("\r", " ").replace("\n", " ")[:limit]


class XunleiDirect:
    """Submit, poll and inspect download tasks on a logged-in official Xunlei NAS client."""

    def __init__(self, config: dict, http: httpx.Client | None = None):
        self.config = dict(config or {})
        self.base_url = _normalize_base_url(self.config.get("url"))
        self._own_http = http is None
        self.http = http or httpx.Client(
            timeout=httpx.Timeout(15.0, connect=5.0),
            follow_redirects=False,
            trust_env=False,
            headers=_HTTP_HEADERS,
        )
        self._token = ""
        self.min_free_gb = self._parse_min_free_gb(self.config.get("min_free_gb"))
        self.auto_category = str(self.config.get("auto_category") or "").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
        self.target_category = ""
        self.last_submit_note = ""

    def close(self):
        if self._own_http:
            self.http.close()

    def _refresh_token(self) -> str:
        try:
            response = self.http.get(self.base_url + "/", headers={"Accept": "text/html,application/xhtml+xml"})
        except httpx.HTTPError:
            raise XunleiAuthError(
                "无法连接官方迅雷客户端，请确认迅雷已启动、地址正确且 X_Cue 可以访问该地址"
            ) from None
        if response.status_code != 200:
            raise XunleiAuthError("无法读取官方迅雷客户端页面，请检查地址和登录状态")
        match = _UI_AUTH_RE.search(response.text)
        if not match or len(match.group(1)) < 16:
            raise XunleiAuthError("无法读取官方迅雷客户端的登录令牌，请确认迅雷已登录后重试")
        self._token = match.group(1)
        return self._token

    def _send(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        body: dict | None = None,
    ) -> httpx.Response:
        token = self._token or self._refresh_token()
        headers = {"pan-auth": token}
        try:
            return self.http.request(
                method,
                self.base_url + "/" + path.lstrip("/"),
                params=params,
                json=body,
                headers=headers,
            )
        except httpx.HTTPError:
            raise XunleiAuthError(
                "无法连接官方迅雷客户端，请确认迅雷已启动且 X_Cue 可以访问其本机地址"
            ) from None

    @staticmethod
    def _error_from_response(response: httpx.Response) -> str:
        try:
            obj = response.json()
        except ValueError:
            return _short_text(response.text)
        if isinstance(obj, dict):
            for key in ("error_description", "error", "message", "msg", "errmsg"):
                if obj.get(key):
                    return _short_text(obj[key])
        return _short_text(obj)

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        body: dict | None = None,
        retry_auth: bool = True,
    ) -> dict | list:
        response = self._send(method, path, params=params, body=body)
        if response.status_code in (401, 403) and retry_auth:
            self._token = ""
            response = self._send(method, path, params=params, body=body)
        if response.status_code in (401, 403):
            raise XunleiAuthError("迅雷本机接口鉴权失败，请在官方迅雷客户端确认已登录后重试")
        if response.status_code >= 400:
            detail = self._error_from_response(response)
            if "captcha" in detail.lower():
                raise XunleiAuthError("迅雷要求网页验证，请先在官方迅雷客户端完成验证后重试")
            if "token" in detail.lower() or "auth" in detail.lower():
                raise XunleiAuthError("迅雷本机接口鉴权失败，请在官方迅雷客户端确认已登录后重试")
            raise ValueError(f"迅雷接口请求失败（HTTP {response.status_code}）：{detail or '请稍后重试'}")
        try:
            obj = response.json()
        except ValueError:
            raise XunleiAuthError(
                "迅雷本机接口没有返回 JSON，可能登录态已失效或地址并非官方迅雷的本地页面"
            ) from None
        if not isinstance(obj, (dict, list)):
            raise ValueError("迅雷接口返回格式异常")
        if isinstance(obj, dict):
            api_error = obj.get("error") or obj.get("error_description") or obj.get("errmsg")
            if api_error:
                detail = _short_text(api_error)
                lowered = detail.lower()
                if "token" in lowered or "auth" in lowered or "login" in lowered:
                    raise XunleiAuthError("迅雷本机接口鉴权失败，请在官方迅雷客户端确认已登录后重试")
                if "captcha" in lowered:
                    raise XunleiAuthError("迅雷要求网页验证，请先在官方迅雷客户端完成验证后重试")
                raise ValueError(f"迅雷接口返回错误：{detail}")
        return obj

    def device_info(self) -> dict:
        info = self._request("GET", "device/info")
        if info.get("HttpStatus") not in (None, 200):
            raise ValueError("读取迅雷设备信息失败")
        if info.get("is_connected") is False:
            raise XunleiAuthError("官方迅雷客户端尚未登录或设备未连接，请先在迅雷客户端完成登录")
        if not (info.get("target") or info.get("device_space")):
            raise ValueError("迅雷客户端没有返回可用的设备标识")
        return info

    def _quota_info(self) -> dict:
        info = self.device_info()
        try:
            obj = self._request(
                "GET",
                "drive/v1/about",
                params={"with_quotas": _QUOTA_KEY},
            )
        except (XunleiAuthError, ValueError):
            obj = {}
        quotas = obj.get("quotas") if isinstance(obj, dict) else None
        quota = quotas.get(_QUOTA_KEY) if isinstance(quotas, dict) else None
        if not isinstance(quota, dict):
            quota = {}
        raw_limit = quota.get("limit")
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            limit = -1
        raw_usage = quota.get("usage", quota.get("used"))
        try:
            usage = int(raw_usage)
        except (TypeError, ValueError):
            usage = 0
        return {
            "device": info.get("product_show_name") or info.get("product_name") or "官方迅雷",
            "privilege": _short_text(info.get("privilege")),
            "limit": limit,
            "usage": usage,
            "unlimited": limit < 0,
        }

    @staticmethod
    def _download_paths(info: dict) -> list[str]:
        paths: list[str] = []
        for entry in info.get("downloads") or []:
            if isinstance(entry, dict):
                for key in ("path", "dir", "download_path"):
                    value = entry.get(key)
                    if isinstance(value, str) and value.strip():
                        paths.append(value.strip())
                        break
            elif isinstance(entry, (list, tuple)):
                for value in entry:
                    if isinstance(value, str) and value.strip():
                        paths.append(value.strip())
                        break
        return paths

    @staticmethod
    def _norm_path(path) -> str:
        return str(path or "").strip().rstrip("/") or "/"

    @staticmethod
    def _parse_min_free_gb(raw) -> float:
        text = str(raw).strip() if raw is not None else ""
        if not text:
            return _DEFAULT_MIN_FREE_GB
        try:
            value = float(text)
        except ValueError:
            raise ValueError("最低保留空间须为数字（GB）") from None
        if value < 0:
            raise ValueError("最低保留空间不能为负数")
        return value

    def _download_history_ids(self) -> dict[str, str]:
        rows = self._request("GET", "device/download_paths")
        if not isinstance(rows, list):
            raise ValueError("迅雷下载目录列表格式异常")
        result: dict[str, str] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            path = str(row.get("RealPath") or "").strip()
            folder_id = str(row.get("Id") or "").strip()
            if path and folder_id:
                result[self._norm_path(path)] = folder_id
        return result

    @classmethod
    def _category_from_path(cls, path) -> str:
        base = posixpath.basename(str(path or "").rstrip("/")).casefold()
        for category, hints in _CATEGORY_PATH_HINTS.items():
            if any(hint.casefold() in base for hint in hints):
                return category
        return ""

    @staticmethod
    def _classify_title(title: str) -> str:
        text = str(title or "").casefold()
        if any(word in text for word in _ANIME_TITLE_HINTS):
            return "anime"
        if (
            re.search(r"(?:^|[.\s_-])s\d{1,2}(?:e\d{1,3})?(?:$|[.\s_-])", text)
            or re.search(r"第\s*[0-9一二三四五六七八九十百零〇两]+\s*[季集话期]", text)
            or re.search(r"全\s*[0-9一二三四五六七八九十百零〇两]+\s*集", text)
            or re.search(r"\b(?:season|episode)\s*\d+", text)
            or re.search(r"\bep?\d{1,3}\b", text)
        ):
            return "tv"
        if any(word in text for word in _COLLECTION_TITLE_HINTS):
            return "collection"
        return "movie"

    @staticmethod
    def _free_bytes(entry: dict) -> int | None:
        try:
            limit = int(entry.get("limit"))
            usage = int(entry.get("usage"))
        except (TypeError, ValueError):
            return None
        if limit <= 0 or usage < 0:
            return None
        return max(0, limit - usage)

    def _category_download_folder(
        self, info: dict, category: str, history: dict[str, str]
    ) -> tuple[str, str] | None:
        for entry in info.get("downloads") or []:
            if not isinstance(entry, dict) or entry.get("is_root_path"):
                continue
            path = str(entry.get("path") or "").strip()
            if not path or self._category_from_path(path) != category:
                continue
            folder_id = history.get(self._norm_path(path))
            if folder_id:
                return path, folder_id
        return None

    def _resolve_download_folder(
        self, info: dict, history: dict[str, str] | None = None
    ) -> tuple[str, str] | None:
        """Resolve a configured download folder to (matched path, folder ID).

        Xunlei ignores a bare ``parent_folder_path`` for local download tasks and
        falls back to its default directory. The folder ID is exposed by the
        official client's download-path history, so require both values.
        """
        requested = str(self.config.get("download_path") or "").strip()
        if not requested:
            return None
        if "\\" in requested or ".." in requested.split("/") or not requested.startswith("/"):
            raise ValueError("迅雷下载目录须为绝对路径")
        wanted = self._norm_path(requested)
        matched = next(
            (path for path in self._download_paths(info) if self._norm_path(path) == wanted),
            None,
        )
        if matched is None:
            raise ValueError("迅雷客户端未配置该下载目录，请先在官方迅雷客户端中添加或确认")
        folder_id = (history if history is not None else self._download_history_ids()).get(wanted)
        if folder_id:
            return matched, folder_id
        raise ValueError("迅雷尚未返回该下载目录的 ID，请先在官方迅雷客户端中下载一次到该目录")

    def _select_download_destination(
        self, info: dict, title: str, history: dict[str, str] | None = None
    ) -> tuple[str, str] | None:
        """Pick a configured/default folder, optionally routing by title category."""
        self.last_submit_note = ""
        explicit = str(self.target_category or "").strip().lower()
        if explicit in ("movie", "tv", "anime"):
            history = history if history is not None else self._download_history_ids()
            category_folder = self._category_download_folder(info, explicit, history)
            if not category_folder:
                labels = {"movie": "电影", "tv": "剧集", "anime": "动画"}
                raise ValueError(f"请求的迅雷分类目录不可用：{labels.get(explicit, explicit)}")
            return category_folder
        requested = str(self.config.get("download_path") or "").strip()
        if not self.auto_category and not requested:
            return None
        history = history if history is not None else self._download_history_ids()
        category = self._classify_title(title)
        if self.auto_category and category != "movie":
            category_folder = self._category_download_folder(info, category, history)
            if category_folder:
                return category_folder
            self.last_submit_note = "该分类目录尚无可用目录 ID，已使用默认下载目录"
        if requested:
            return self._resolve_download_folder(info, history)
        if self.auto_category:
            movie_folder = self._category_download_folder(info, "movie", history)
            if movie_folder:
                return movie_folder
        return None

    def _check_free_space(self, info: dict, destination: tuple[str, str] | None) -> None:
        if not destination or self.min_free_gb <= 0:
            return
        target_path = self._norm_path(destination[0])
        for entry in info.get("downloads") or []:
            if not isinstance(entry, dict):
                continue
            if self._norm_path(entry.get("path")) != target_path:
                continue
            free = self._free_bytes(entry)
            if free is None:
                return
            if free < int(self.min_free_gb * 1024**3):
                raise ValueError(
                    f"迅雷目标磁盘剩余空间不足：剩余 {free / 1024**3:.1f} GB，低于最低保留 {self.min_free_gb:g} GB"
                )
            return

    def download_dirs(self) -> list[dict]:
        info = self.device_info()
        history = self._download_history_ids()
        rows = []
        seen = set()
        for entry in info.get("downloads") or []:
            if not isinstance(entry, dict):
                continue
            path = str(entry.get("path") or "").strip()
            if not path:
                continue
            key = self._norm_path(path)
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "path": path,
                    "available": bool(history.get(key)),
                    "category": self._category_from_path(path),
                    "is_root": bool(entry.get("is_root_path")),
                    "free_bytes": self._free_bytes(entry),
                }
            )
        return rows

    def user_info(self) -> dict:
        info = self.device_info()
        quota = self._quota_info()
        user = info.get("user") if isinstance(info.get("user"), dict) else {}
        account = _short_text(user.get("name")) or _short_text(self.config.get("account")) or "我的迅雷"
        folder = self._resolve_download_folder(info)
        return {
            "ok": True,
            "account": account,
            "device": quota["device"],
            "is_connected": True,
            "downloads": self._download_paths(info),
            "download_path": folder[0] if folder else "",
            "privilege": quota["privilege"],
            "quota_limit": quota["limit"],
            "quota_usage": quota["usage"],
            "quota_unlimited": quota["unlimited"],
        }

    def _list_tasks(self, limit: int = 100, max_pages: int = 3, space: str = "") -> list[dict]:
        rows: list[dict] = []
        page_token = ""
        for _ in range(max_pages):
            params: dict[str, str] = {"limit": str(limit)}
            if space:
                params["space"] = space
            if page_token:
                params["page_token"] = page_token
            obj = self._request("GET", "drive/v1/tasks", params=params)
            batch = obj.get("tasks")
            if isinstance(batch, list):
                rows.extend(t for t in batch if isinstance(t, dict))
            next_token = obj.get("next_page_token")
            if not isinstance(next_token, str) or not next_token or not batch:
                break
            page_token = next_token
        return rows

    @staticmethod
    def _is_download_task(task: dict) -> bool:
        kind = str(task.get("type") or "")
        return kind in DOWNLOAD_TASK_TYPES or (
            not kind and isinstance(task.get("params"), dict) and bool(task["params"].get("info_hash"))
        )

    @staticmethod
    def _task_hash(task: dict) -> str:
        params = task.get("params") if isinstance(task.get("params"), dict) else {}
        value = str(params.get("info_hash") or "").strip().lower()
        if value:
            return value
        url = str(params.get("url") or "")
        match = re.search(r"urn:btih:([0-9a-fA-F]{40}|[A-Za-z2-7]{32})", url)
        return match.group(1).lower() if match else ""

    def _find_task(self, info_hash: str, spaces: list[str | None] | None = None) -> dict | None:
        target = (info_hash or "").strip().lower()
        if not target:
            return None
        if spaces is None:
            info = self.device_info()
            device_space = str(info.get("target") or info.get("device_space") or "").strip()
            # Completed folder-targeted tasks are listed under the device space.
            spaces = [None, device_space]
        matches = []
        for space in spaces:
            for task in self._list_tasks(space=space or ""):
                if not self._is_download_task(task):
                    continue
                params = task.get("params") if isinstance(task.get("params"), dict) else {}
                url = str(params.get("url") or "").lower()
                if self._task_hash(task) == target or (url and target in url):
                    matches.append(task)
        if not matches:
            return None

        def created(task: dict) -> int:
            try:
                return int(float(task.get("created_time") or 0))
            except (TypeError, ValueError):
                return 0

        return max(matches, key=created)

    def _find_task_by_id(self, task_id: str) -> dict | None:
        wanted = str(task_id or "").strip()
        if not wanted:
            return None
        info = self.device_info()
        device_space = str(info.get("target") or info.get("device_space") or "").strip()
        for space in (None, device_space):
            for task in self._list_tasks(space=space or ""):
                if str(task.get("id") or "") == wanted and self._is_download_task(task):
                    return task
        return None

    @staticmethod
    def _task_view(task: dict) -> dict:
        params = task.get("params") if isinstance(task.get("params"), dict) else {}
        phase = str(task.get("phase") or "")

        def as_int(value):
            try:
                return int(float(value or 0))
            except (TypeError, ValueError):
                return 0

        progress = task.get("progress")
        try:
            progress = None if progress is None else max(0.0, min(100.0, float(progress)))
        except (TypeError, ValueError):
            progress = None
        status_map = {
            "PHASE_TYPE_COMPLETE": "finished",
            "PHASE_TYPE_ERROR": "error",
            "PHASE_TYPE_PAUSED": "paused",
            "PHASE_TYPE_RUNNING": "downloading",
            "PHASE_TYPE_PENDING": "pending",
        }
        return {
            "id": str(task.get("id") or ""),
            "name": _short_text(task.get("name") or task.get("file_name"), 240),
            "type": str(task.get("type") or ""),
            "phase": phase,
            "status": status_map.get(phase.upper(), "pending"),
            "progress": progress,
            "file_size": as_int(task.get("file_size")),
            "folder_path": str(params.get("parent_folder_path") or ""),
            "real_path": str(params.get("real_path") or ""),
            "info_hash": XunleiDirect._task_hash(task),
            "message": _short_text(task.get("message")),
            "created_time": as_int(task.get("created_time")),
            "updated_time": as_int(task.get("updated_time")),
        }

    def download_tasks(self) -> list[dict]:
        info = self.device_info()
        device_space = str(info.get("target") or info.get("device_space") or "").strip()
        rows: list[dict] = []
        seen: set[str] = set()
        for space in (None, device_space):
            for task in self._list_tasks(space=space or ""):
                task_id = str(task.get("id") or "")
                if not task_id or task_id in seen or not self._is_download_task(task):
                    continue
                seen.add(task_id)
                rows.append(self._task_view(task))
        rows.sort(key=lambda row: row.get("created_time") or 0, reverse=True)
        return rows

    def delete_remote_task(self, task_id: str) -> dict:
        task = self._find_task_by_id(task_id)
        if task is None:
            raise ValueError("迅雷中找不到该下载任务")
        view = self._task_view(task)
        self.delete_task(str(task.get("id") or ""), str(task.get("space") or ""))
        return view

    @staticmethod
    def _title_from_folder(folder: str, info_hash: str = "") -> str:
        title = posixpath.basename((folder or "").rstrip("/"))
        title = re.sub(r"\s*\[[0-9a-fA-F]{8}\]$", "", title).strip()
        return title or (f"X_Cue-{info_hash[:8]}" if info_hash else "")

    def prepare(self, folder: str) -> str:
        # Xunlei downloads into a folder chosen by the official client; `folder`
        # is the Cue-side grouping label and is deliberately not sent as a cloud path.
        info = self.device_info()
        title = self._title_from_folder(folder)
        destination = self._select_download_destination(info, title)
        self._check_free_space(info, destination)
        return ""

    def submit(self, magnet: str, folder: str) -> None:
        canonical, info_hash = normalize_magnet(magnet)
        info = self.device_info()
        target = str(info.get("target") or info.get("device_space") or "").strip()
        if not target:
            raise ValueError("迅雷客户端没有返回可用的设备标识")
        # Make retries idempotent: search both the default and device-space lists.
        if self._find_task(info_hash, spaces=[None, target]) is not None:
            return
        title = self._title_from_folder(folder, info_hash)
        payload = {
            "type": "user#download-url",
            "name": title,
            "file_name": title,
            "file_size": "0",
            "space": target,
            "params": {
                "url": canonical,
                "target": target,
                "total_file_count": "1",
            },
        }
        destination = self._select_download_destination(info, title)
        self._check_free_space(info, destination)
        if destination:
            payload["params"]["parent_folder_id"] = destination[1]
            payload["params"]["parent_folder_path"] = destination[0]
        obj = self._request("POST", "drive/v1/task", body=payload)
        if not isinstance(obj.get("task"), dict):
            raise ValueError("迅雷没有返回已创建的下载任务，请检查客户端状态")

    @staticmethod
    def _progress(task: dict) -> float:
        try:
            return max(0.0, min(100.0, float(task.get("progress") or 0)))
        except (TypeError, ValueError):
            return 0.0

    def status(self, info_hash: str, folder: str = "") -> dict:
        task = self._find_task(info_hash)
        if not task:
            return {"status": "unknown", "progress": 0.0}
        phase = str(task.get("phase") or "").upper()
        progress = self._progress(task)
        if phase == "PHASE_TYPE_COMPLETE":
            params = task.get("params") if isinstance(task.get("params"), dict) else {}
            files = []
            real_path = params.get("real_path") or task.get("real_path")
            if isinstance(real_path, str) and real_path.strip():
                files.append(real_path.strip())
            return {
                "status": "finished",
                "progress": 100.0,
                "files": files,
                "file_id": str(task.get("id") or ""),
            }
        if phase == "PHASE_TYPE_ERROR":
            return {
                "status": "error",
                "progress": progress,
                "message": _short_text(task.get("message")),
            }
        if phase == "PHASE_TYPE_PAUSED":
            return {"status": "paused", "progress": progress}
        if phase == "PHASE_TYPE_RUNNING":
            return {"status": "downloading", "progress": progress}
        return {"status": "pending", "progress": progress}

    def media_files(self, folder: str) -> list[str]:
        # The official client owns the download directory and may not expose it through
        # this API. Completion is verified from the task phase and params.real_path.
        return []

    def delete_task(self, task_id: str, space: str = "") -> None:
        params = {"task_ids": task_id}
        if space:
            params["space"] = space
        self._request("DELETE", "drive/v1/tasks", params=params)
