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
_HTTP_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "User-Agent": "X_Cue/0.1 (official Xunlei NAS client local API)",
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

    def _resolve_download_folder(self, info: dict) -> tuple[str, str] | None:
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
        wanted = requested.rstrip("/") or "/"
        matched = next(
            (path for path in self._download_paths(info) if (path.rstrip("/") or "/") == wanted),
            None,
        )
        if matched is None:
            raise ValueError("迅雷客户端未配置该下载目录，请先在官方迅雷客户端中添加或确认")
        rows = self._request("GET", "device/download_paths")
        if not isinstance(rows, list):
            raise ValueError("迅雷下载目录列表格式异常")
        for row in rows:
            if not isinstance(row, dict):
                continue
            row_path = str(row.get("RealPath") or "").strip()
            if (row_path.rstrip("/") or "/") != wanted:
                continue
            folder_id = str(row.get("Id") or "").strip()
            if folder_id:
                return matched, folder_id
        raise ValueError("迅雷尚未返回该下载目录的 ID，请先在官方迅雷客户端中下载一次到该目录")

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

    def prepare(self, folder: str) -> str:
        # Xunlei downloads into the folder configured in the official client; `folder`
        # is the Cue-side grouping label and is deliberately not sent as a cloud path.
        info = self.device_info()
        self._resolve_download_folder(info)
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
        title = posixpath.basename((folder or "").rstrip("/"))
        title = re.sub(r"\s*\[[0-9a-fA-F]{8}\]$", "", title).strip() or f"X_Cue-{info_hash[:8]}"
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
        folder = self._resolve_download_folder(info)
        if folder:
            payload["params"]["parent_folder_id"] = folder[1]
            payload["params"]["parent_folder_path"] = folder[0]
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
