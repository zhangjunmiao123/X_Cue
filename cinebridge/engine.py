import contextlib
import inspect
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from .cd2 import CD2
from .connectors import (
    AlistSource,
    DEFAULT_QUALITY_PREF,
    DoubanRateLimitError,
    DoubanSource,
    GatewaySource,
    JsonSource,
    ProwlarrSource,
    choose_candidate,
    safe_poster_url,
)
from .core import is_safe_user_error, normalize_magnet
from .featured import FeaturedHub
from .mikan import MikanTracker
from .xunlei import XunleiAuthError, XunleiDirect

DRIVE_KINDS = ("xunlei", "cd2")
DEFAULT_PUBLIC_GATEWAY = "https://cue-api.nyork.cn"
BUILTIN_SOURCE_ID = "builtin-gateway"


def _default_downloader(connection):
    if connection["kind"] == "xunlei":
        return XunleiDirect(connection["config"])
    return CD2(connection["config"])


class Engine:
    SEARCH_CACHE_TTL = 120.0

    def __init__(self, store, downloader_factory=None, default_gateway: str = ""):
        self.store = store
        self.downloader_factory = downloader_factory or _default_downloader
        self.default_gateway = (default_gateway or "").strip()
        self.lock = threading.RLock()
        self._tick_lock = threading.Lock()
        self._search_waiting_lock = threading.Lock()
        self._search_pending = False
        self._syncing_sids: set[str] = set()
        self._search_cache: dict[tuple, tuple[float, list[dict]]] = {}
        self._verify_retries: dict[str, int] = {}
        self._last_auth_event_ts = 0.0
        self.stop_event = threading.Event()
        self.wake_event = threading.Event()
        self.last_tick = 0
        self.worker_error = ""
        self.featured = FeaturedHub(store)
        self.mikan = MikanTracker(store, self._enqueue_mikan_release)

    def wake(self):
        self.wake_event.set()

    def stop(self):
        self.stop_event.set()
        self.wake_event.set()

    def _builtin_source_conn(self) -> dict:
        tok = (
            os.environ.get("CUE_DEFAULT_GATEWAY_TOKEN")
            or os.environ.get("CUE_SOURCE_TOKEN")
            or ""
        ).strip()
        return {
            "id": BUILTIN_SOURCE_ID,
            "name": "云端片源网关",
            "kind": "gateway",
            "config": {"url": self.default_gateway or DEFAULT_PUBLIC_GATEWAY, "token": tok},
            "enabled": True,
        }

    def source(self, connection):
        return {"alist": AlistSource, "json": JsonSource, "gateway": GatewaySource, "prowlarr": ProwlarrSource}[
            connection["kind"]
        ](
            connection["config"]
        )

    def search(self, query, alternates=None, force=False):
        results = self.store.imported_resources(query)
        errors = []
        active_sources = [
            c
            for c in self.store.connections(private=True)
            if c["kind"] not in DRIVE_KINDS and c["enabled"]
        ]
        if not active_sources and self.default_gateway:
            active_sources = [self._builtin_source_conn()]
        if not active_sources:
            return {"items": results, "errors": errors}

        q_clean = query.strip()
        alt_clean = []
        for value in alternates or []:
            text = str(value or "").strip()
            if text and text.casefold() != q_clean.casefold() and text not in alt_clean:
                alt_clean.append(text)
        alt_key = tuple(value.casefold() for value in alt_clean)
        cache_key = (
            q_clean.casefold(),
            alt_key,
            tuple(
                (c["id"], c["kind"], c["config"].get("url", ""), c["config"].get("root", ""))
                for c in active_sources
            ),
        )
        now = time.time()
        with self.lock:
            cached = self._search_cache.get(cache_key)
            if not force and cached and now - cached[0] < self.SEARCH_CACHE_TTL:
                return {"items": results + [dict(x) for x in cached[1]], "errors": []}

        # 若搜索词是“中文 + 空格 + 数字”（如 "沙丘 2"），优先用紧凑词 "沙丘2" 补充检索避免网关空格分词丢失主片源
        compact_q = re.sub(r"([\u4e00-\u9fff])\s+(\d+)\b", r"\1\2", q_clean)
        query_variants = [compact_q, q_clean] if compact_q != q_clean else [q_clean]
        seen_variants = {value.casefold() for value in query_variants}
        no_colon_q = re.sub(r"[:：]", "", q_clean).strip()
        if no_colon_q and no_colon_q.casefold() not in seen_variants:
            query_variants.append(no_colon_q)
            seen_variants.add(no_colon_q.casefold())
        for value in alt_clean:
            if value.casefold() not in seen_variants:
                query_variants.append(value)
                seen_variants.add(value.casefold())

        remote_items = []
        for c in active_sources:
            source = self.source(c)
            merged_raw = []
            seen_refs = set()
            last_exc: Exception | None = None
            try:
                for idx_q, qv in enumerate(query_variants):
                    try:
                        batch = source.search(qv)
                    except Exception as exc:
                        last_exc = exc
                        if idx_q == 0 and len(query_variants) > 1:
                            continue
                        break
                    for item in batch:
                        dedup_k = item.get("ref") or item.get("path") or item.get("magnet") or item.get("name")
                        if dedup_k and dedup_k in seen_refs:
                            continue
                        if dedup_k:
                            seen_refs.add(dedup_k)
                        merged_raw.append(item)
                    # 英文原名已命中充足片源时，不再请求中文名/其他变体。
                    if len(merged_raw) >= 5:
                        break
                if merged_raw:
                    remote_items.extend(self.store.cache_resources(merged_raw, c["id"]))
                elif last_exc is not None:
                    raise last_exc
            except Exception as exc:
                msg = (
                    str(exc)
                    if is_safe_user_error(exc)
                    else "搜索失败，请检查片源连接或网络"
                )
                errors.append({"source": c["name"], "message": msg})
            finally:
                source.http.close()

        if not errors and remote_items:
            with self.lock:
                if len(self._search_cache) >= 128:
                    cutoff = time.time() - self.SEARCH_CACHE_TTL
                    self._search_cache = {k: v for k, v in self._search_cache.items() if v[0] > cutoff}
                    if len(self._search_cache) >= 128:
                        oldest = min(self._search_cache, key=lambda k: self._search_cache[k][0])
                        self._search_cache.pop(oldest, None)
                self._search_cache[cache_key] = (time.time(), [dict(x) for x in remote_items])

        results.extend(remote_items)
        return {"items": results, "errors": errors}

    def resolve(self, rid):
        item = self.store.resource(rid)
        if not item:
            raise ValueError("资源不存在，请重新搜索")
        if item.get("magnet"):
            norm_mag, _ = normalize_magnet(item["magnet"])
            return norm_mag
        if item.get("source_id") == BUILTIN_SOURCE_ID:
            c = self._builtin_source_conn()
        else:
            c = self.store.connection(item["source_id"], private=True)
        if not c or not c["enabled"]:
            raise ValueError("资源源已停用")
        source = self.source(c)
        try:
            raw_magnet = source.resolve(item)
        finally:
            source.http.close()
        magnet, h = normalize_magnet(raw_magnet)
        self.store.update_resource_magnet(rid, magnet)
        with self.lock:
            for _, items in self._search_cache.values():
                for cached_item in items:
                    if cached_item.get("id") == rid:
                        cached_item["magnet"] = magnet
                        cached_item["info_hash"] = h
        return magnet

    def enqueue_resource(self, rid, downloader_id="", target=""):
        target = str(target or "").strip().lower()
        if target not in ("", "movie", "tv", "anime"):
            raise ValueError("无效的下载目录")
        if not downloader_id:
            choices = [c for c in self.store.connections() if c["kind"] in DRIVE_KINDS and c["enabled"]]
            if choices:
                # Prefer the native Xunlei adapter over legacy CD2 when both exist.
                xunleis = [c for c in choices if c["kind"] == "xunlei"]
                downloader_id = (xunleis[0] if xunleis else choices[0])["id"]
        item = self.store.resource(rid)
        c = self.store.connection(downloader_id, private=True)
        if not item or not c or c["kind"] not in DRIVE_KINDS or not c["enabled"]:
            raise ValueError("请选择有效资源和已启用的迅雷或 CD2 连接")
        return self.store.enqueue(
            item["title"],
            self.resolve(rid),
            c["id"],
            c["config"].get("root", "/"),
            target=target,
        )

    def _enqueue_mikan_release(self, title: str, magnet: str, target: str = "anime"):
        resource = self.store.cache_resource(
            {
                "title": title,
                "name": title,
                "magnet": magnet,
                "size": 0,
                "format": "magnet",
            },
            "mikan",
        )
        task = self.enqueue_resource(resource["id"], "", target=target or "anime")
        self.wake()
        return task

    def tick(self):
        with self._tick_lock:
            self._tick()
            self.last_tick = time.time()

    def _safe_update_polled_task(self, tid, **fields) -> bool:
        with self.lock:
            cur = self.store.task(tid)
            if not cur or cur["status"] in ("queued", "cancelled"):
                return False
            self.store.update_task(tid, **fields)
            return True

    def _report_auth_expired(self, msg: str):
        now = time.time()
        if now - self._last_auth_event_ts >= 600:
            self._last_auth_event_ts = now
            self.store.event(msg)

    def _tick(self):
        while not self.stop_event.is_set():
            task = self.store.claim()
            if not task:
                break
            connection = self.store.connection(task["downloader_id"], private=True)
            remote = None
            try:
                if not connection or not connection["enabled"]:
                    raise ValueError("下载连接不可用或已停用")
                remote = self.downloader_factory(connection)
                if connection.get("kind") == "xunlei":
                    remote.target_category = str(task.get("target") or "")
                remote.prepare(task["folder"])
            except Exception as exc:
                if isinstance(exc, XunleiAuthError):
                    self._report_auth_expired(str(exc))
                if is_safe_user_error(exc):
                    msg = str(exc)
                else:
                    msg = (
                        "准备迅雷连接失败，请检查官方迅雷客户端是否已登录并可访问"
                        if connection and connection.get("kind") == "xunlei"
                        else "准备目录失败；请检查 CD2 连接和目录权限"
                    )
                with self.lock:
                    self.store.update_task(task["id"], status="failed", message=msg)
            else:
                try:
                    remote.submit(task["magnet"], task["folder"])
                    note = str(getattr(remote, "last_submit_note", "") or "").strip()
                    submitted_msg = (
                        "已提交到迅雷下载队列，等待 NAS 迅雷下载"
                        if connection.get("kind") == "xunlei"
                        else "已提交到下载队列，等待远端下载"
                    )
                    if note:
                        submitted_msg += f"；{note}"
                    with self.lock:
                        self.store.update_task(
                            task["id"],
                            status="submitted",
                            message=submitted_msg,
                        )
                except Exception as exc:
                    if isinstance(exc, XunleiAuthError):
                        self._report_auth_expired(str(exc))
                    if is_safe_user_error(exc):
                        with self.lock:
                            self.store.update_task(
                                task["id"],
                                status="failed",
                                message=str(exc).strip() or "迅雷下载任务提交失败，请检查官方迅雷客户端状态",
                            )
                    else:
                        with self.lock:
                            self.store.update_task(
                                task["id"],
                                status="needs_review",
                                message="提交超时结果待核对，将自动核查远端；不会自动重复提交",
                            )
            finally:
                if remote and hasattr(remote, "close"):
                    remote.close()
        remotes_cache: dict[str, object] = {}
        try:
            for task in self.store.tasks():
                if task["status"] not in ("submitted", "downloading", "downloaded", "needs_review"):
                    self._verify_retries.pop(task["id"], None)
                    continue
                try:
                    did = task["downloader_id"]
                    remote_entry = remotes_cache.get(did)
                    if remote_entry is None:
                        connection = self.store.connection(did, private=True)
                        if not connection or not connection["enabled"]:
                            continue
                        remote = self.downloader_factory(connection)
                        remotes_cache[did] = (remote, connection)
                    else:
                        remote, connection = remote_entry
                    status = remote.status(task["info_hash"], task["folder"])
                    if status["status"] == "finished" or task["status"] == "downloaded":
                        if connection.get("kind") == "xunlei":
                            self._verify_retries.pop(task["id"], None)
                            files = status.get("files") or []
                            if self._safe_update_polled_task(
                                task["id"],
                                status="completed",
                                progress=100,
                                files=files,
                                message="迅雷任务已完成",
                            ):
                                self.store.event("迅雷任务已完成")
                            continue
                        self._safe_update_polled_task(
                            task["id"], status="downloaded", progress=100, message="下载完成，正在验证媒体文件"
                        )
                        files = remote.media_files(task["folder"])
                        if files:
                            self._verify_retries.pop(task["id"], None)
                            done_msg = "远端下载完成，媒体文件已验证"
                            if self._safe_update_polled_task(
                                task["id"],
                                status="completed",
                                files=files,
                                message=done_msg,
                            ):
                                self.store.event("任务完成，媒体文件已验证")
                        else:
                            tries = self._verify_retries.get(task["id"], 0) + 1
                            if tries >= 20:
                                self._verify_retries.pop(task["id"], None)
                                self._safe_update_polled_task(
                                    task["id"],
                                    status="needs_review",
                                    message="远端已完成但目标目录未检出媒体文件，请在网盘核对",
                                )
                            else:
                                self._verify_retries[task["id"]] = tries
                    elif status["status"] in ("pending", "downloading"):
                        self._verify_retries.pop(task["id"], None)
                        self._safe_update_polled_task(
                            task["id"],
                            status="downloading",
                            progress=status["progress"],
                            message=(
                                "NAS 迅雷正在下载"
                                if connection.get("kind") == "xunlei"
                                else "远端正在下载"
                            ),
                        )
                    elif status["status"] == "paused":
                        self._verify_retries.pop(task["id"], None)
                        self._safe_update_polled_task(
                            task["id"],
                            status="downloading",
                            progress=status["progress"],
                            message="迅雷任务已暂停，可在官方迅雷客户端继续",
                        )
                    elif status["status"] == "error":
                        self._verify_retries.pop(task["id"], None)
                        err_msg = (
                            "迅雷下载失败，请在官方迅雷客户端检查后重试"
                            if connection.get("kind") == "xunlei"
                            else "远端下载失败，请先处理 CD2 中的失败任务再重试"
                        )
                        self._safe_update_polled_task(task["id"], status="failed", message=err_msg)
                except XunleiAuthError as exc:
                    msg = str(exc) or "官方迅雷客户端登录态已过期，请在迅雷客户端重新登录"
                    self._report_auth_expired(msg)
                    self._safe_update_polled_task(task["id"], message=msg)
                except Exception as exc:
                    msg = (
                        str(exc)
                        if is_safe_user_error(exc)
                        else "暂时无法核对远端状态，将在下一轮重试"
                    )
                    self._safe_update_polled_task(task["id"], message=msg)
        finally:
            for rem_pair in remotes_cache.values():
                rem_obj = rem_pair[0]
                if rem_obj and hasattr(rem_obj, "close"):
                    rem_obj.close()

    def ingest(self, sid, items, snapshot=None, finalize_init: bool = True, nickname: str = ""):
        sub = self.store.subscription(sid)
        if not sub:
            return
        baseline = not sub.get("initialized") and not sub.get("import_history", False)
        base_date_init = (
            datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
            if (not sub.get("initialized") and finalize_init)
            else None
        )
        clean_nick = nickname or (snapshot.get("nickname", "") if isinstance(snapshot, dict) else "")
        with self.store.write_db() as db:
            row_now = db.execute("SELECT data FROM subscriptions WHERE id=?", (sid,)).fetchone()
            if not row_now:
                return
            latest_sub = json.loads(row_now[0])
            baseline = not latest_sub.get("initialized") and not latest_sub.get("import_history", False)
            if base_date_init and not latest_sub.get("initialized"):
                latest_sub["baseline_date"] = base_date_init
            if clean_nick:
                latest_sub["nickname"] = clean_nick
            if snapshot and finalize_init:
                latest_sub["snapshot"] = snapshot
                latest_sub["visibility_guard"] = latest_sub.get("visibility_guard", False) or snapshot.get(
                    "visibility_gap", False
                )
            for item in items:
                item_status = "baseline" if baseline else "waiting"
                if not baseline and latest_sub.get("visibility_guard") and not latest_sub.get("import_history"):
                    try:
                        marked = datetime.strptime(item.get("marked_date", ""), "%Y-%m-%d").date().isoformat()
                    except ValueError:
                        marked = ""
                    if not marked or marked == latest_sub.get("baseline_date"):
                        item_status = "needs_review"
                    elif marked < latest_sub.get("baseline_date", ""):
                        item_status = "baseline"
                cover = safe_poster_url(item.get("cover", ""))
                db.execute(
                    "INSERT OR IGNORE INTO watchlist(id,subscription_id,subject_id,title,year,status,cover) VALUES (?,?,?,?,?,?,?)",
                    (
                        uuid.uuid4().hex,
                        sid,
                        item["subject_id"],
                        item["title"],
                        item.get("year"),
                        item_status,
                        cover,
                    ),
                )
                if cover:
                    # Only refresh artwork on existing rows; status/baseline stay untouched.
                    db.execute(
                        "UPDATE watchlist SET cover=? WHERE subscription_id=? AND subject_id=? AND cover!=?",
                        (cover, sid, item["subject_id"], cover),
                    )
                if item.get("title"):
                    # Backfill empty titles from v2.0.0 Douban selector bug without altering baseline/status.
                    db.execute(
                        "UPDATE watchlist SET title=?, year=COALESCE(year, ?) "
                        "WHERE subscription_id=? AND subject_id=? "
                        "AND (title IS NULL OR TRIM(title)='' OR title='未命名影片')",
                        (item["title"], item.get("year"), sid, item["subject_id"]),
                    )
                    db.execute(
                        "UPDATE watchlist SET last_search=0 "
                        "WHERE subscription_id=? AND subject_id=? AND status='waiting' "
                        "AND (best_magnet IS NULL OR best_magnet='')",
                        (sid, item["subject_id"]),
                    )
            if finalize_init:
                latest_sub.update(
                    initialized=True,
                    last_poll=time.time(),
                    backoff_until=0,
                    fail_streak=0,
                    message=(
                        f"已同步公开可见 {len(items)} 条"
                        + (
                            f"，页面标注 {snapshot['declared']} 条"
                            if snapshot and snapshot.get("visibility_gap")
                            else ""
                        )
                        + ("；历史基线已保留" if baseline else "")
                    ),
                )
            else:
                latest_sub.update(
                    message=f"已加载最新 {len(items)} 条，后台正在继续同步其余想看片单…",
                )
            db.execute("UPDATE subscriptions SET data=? WHERE id=?", (json.dumps(latest_sub), sid))

    def trigger_search_async(self):
        self.wake()

        def _bg():
            with contextlib.suppress(Exception):
                self.search_waiting()
                self.wake()

        threading.Thread(target=_bg, daemon=True, name="cinebridge-search-now").start()

    def sync(self, sid, manual: bool = True):
        cooldown = 15 if manual else 600
        attempt_ts = time.time()
        with self.lock:
            sub = self.store.subscription(sid)
            if not sub:
                raise ValueError("订阅不存在")
            if sid in self._syncing_sids:
                raise ValueError("豆瓣片单正在同步中，请稍候")
            if not manual and attempt_ts < sub.get("backoff_until", 0):
                raise ValueError("豆瓣反爬退避冷却中，请稍后再试")
            prev_attempt = sub.get("last_attempt", 0)
            elapsed = attempt_ts - prev_attempt
            if elapsed < cooldown:
                wait_s = max(1, int(cooldown - elapsed))
                if manual:
                    raise ValueError(f"刚刚同步过，请等 {wait_s} 秒后再试")
                raise ValueError("距离上次自动同步不足 10 分钟，请稍后再试")
            self._syncing_sids.add(sid)
            self.store.save_subscription(dict(sub, last_attempt=attempt_ts))
            user_id = sub["user_id"]
            statuses = list(sub["statuses"])

        source = DoubanSource(allow_truncate=True)
        try:
            def _on_sync_preview(preview_items, preview_snap, preview_nick, is_complete):
                if not is_complete:
                    with self.lock:
                        if self.store.subscription(sid):
                            self.ingest(
                                sid,
                                preview_items,
                                snapshot=preview_snap,
                                finalize_init=False,
                                nickname=preview_nick,
                            )

            if "on_preview" in inspect.signature(source.fetch).parameters:
                items = source.fetch(user_id, statuses, on_preview=_on_sync_preview)
            else:
                items = source.fetch(user_id, statuses)
            with self.lock:
                if self.store.subscription(sid):
                    self.ingest(
                        sid, items, snapshot=source.snapshot, finalize_init=True, nickname=source.nickname
                    )
        except Exception as exc:
            # Only our own parser errors are safe for display; upstream exceptions can contain URLs/tokens.
            message = (
                str(exc) if is_safe_user_error(exc) else "豆瓣访问失败，请检查公开片单与网络连接"
            )
            with self.lock:
                cur_sub = self.store.subscription(sid)
                if cur_sub:
                    updates = {"message": message}
                    if manual:
                        # 手动同步失败回滚 last_attempt，允许用户修复后立即手动重试
                        updates["last_attempt"] = prev_attempt
                    else:
                        # 后台自动同步失败绝不回滚 last_attempt，避免每 30 秒死循环高频刷豆瓣；遇反爬额外指数退避
                        updates["last_attempt"] = attempt_ts
                        if isinstance(exc, DoubanRateLimitError):
                            streak = int(cur_sub.get("fail_streak") or 0) + 1
                            backoff_s = min(7200, 1800 * (2 ** min(streak - 1, 2)))
                            updates["fail_streak"] = streak
                            updates["backoff_until"] = time.time() + backoff_s
                    self.store.save_subscription(dict(cur_sub, **updates))
            raise ValueError(message) from None
        finally:
            source.http.close()
            with self.lock:
                self._syncing_sids.discard(sid)
        if manual:
            with self.store.write_db() as db:
                db.execute("UPDATE watchlist SET last_search=0 WHERE subscription_id=? AND status='waiting'", (sid,))
            self.trigger_search_async()

    def sync_with_fast_preview(self, sid):
        """首次绑定或保存豆瓣时：前 3 页同步校验并落库预览（<=1.5s），若超过 3 页则后台无缝续拉全量片单。"""
        with self.lock:
            sub = self.store.subscription(sid)
            if not sub:
                raise ValueError("订阅不存在")
            if sid in self._syncing_sids:
                return
            prev_attempt = sub.get("last_attempt", 0)
            if time.time() - prev_attempt < 15 and sub.get("initialized"):
                raise ValueError("刚刚同步过，请稍后再试")
            self._syncing_sids.add(sid)
            self.store.save_subscription(dict(sub, last_attempt=time.time()))
            user_id = sub["user_id"]
            statuses = list(sub["statuses"])

        ready_evt = threading.Event()
        result_box: dict = {"error": None}

        def _worker():
            source = DoubanSource(allow_truncate=True)

            def _on_preview(preview_items, preview_snap, preview_nick, is_complete):
                if not is_complete:
                    with self.lock:
                        if self.store.subscription(sid):
                            self.ingest(
                                sid,
                                preview_items,
                                snapshot=preview_snap,
                                finalize_init=False,
                                nickname=preview_nick,
                            )
                    ready_evt.set()

            try:
                items = source.fetch(user_id, statuses, on_preview=_on_preview)
                with self.lock:
                    if self.store.subscription(sid):
                        self.ingest(
                            sid,
                            items,
                            snapshot=source.snapshot,
                            finalize_init=True,
                            nickname=source.nickname,
                        )
            except Exception as exc:
                msg = (
                    str(exc) if is_safe_user_error(exc) else "豆瓣访问失败，请检查公开片单与网络连接"
                )
                result_box["error"] = msg
                with self.lock:
                    cur_sub = self.store.subscription(sid)
                    if cur_sub:
                        self.store.save_subscription(dict(cur_sub, last_attempt=prev_attempt, message=msg))
            finally:
                source.http.close()
                with self.lock:
                    self._syncing_sids.discard(sid)
                ready_evt.set()
            if not result_box["error"]:
                self.trigger_search_async()

        th = threading.Thread(target=_worker, daemon=True, name="cinebridge-douban-fast")
        th.start()
        ready_evt.wait(timeout=18.0)
        if result_box["error"]:
            raise ValueError(result_box["error"])

    def promote_ready_magnets_to_drive(self, downloader_id: str) -> int:
        c = self.store.connection(downloader_id, private=True)
        if not c or c["kind"] not in DRIVE_KINDS or not c["enabled"]:
            return 0
        root = c["config"].get("root", "/")
        promoted = 0
        for row in self.store.watchlist():
            if row["status"] != "ready_magnet" or not row.get("best_magnet"):
                continue
            try:
                task = self.store.enqueue(row["title"], row["best_magnet"], downloader_id, root)
                with self.store.db() as db:
                    db.execute(
                        "UPDATE watchlist SET status='queued', task_id=? WHERE id=?",
                        (task["id"], row["id"]),
                    )
                promoted += 1
            except Exception:
                with self.store.db() as db:
                    db.execute(
                        "UPDATE watchlist SET status='waiting', last_search=0 WHERE id=?",
                        (row["id"],),
                    )
        if promoted:
            self.wake()
        return promoted

    def search_waiting(self):
        self._search_pending = True
        if not self._search_waiting_lock.acquire(blocking=False):
            return
        try:
            while self._search_pending and not self.stop_event.is_set():
                self._search_pending = False
                self._search_waiting_inner()
        finally:
            self._search_waiting_lock.release()

    def _search_waiting_inner(self):
        drive_conns = [c for c in self.store.connections() if c["kind"] in DRIVE_KINDS and c["enabled"]]
        drive_ids = {c["id"] for c in drive_conns}
        mode = self.store.get_setting("mode", "") or ("xunlei" if drive_conns else "magnet")
        magnet_mode = mode == "magnet"
        quality_pref = self.store.get_setting("quality_pref", "") or DEFAULT_QUALITY_PREF
        for item in self.store.watchlist():
            if self.stop_event.is_set():
                break
            now = time.time()
            if item["status"] != "waiting" or now - item["last_search"] < 6 * 3600:
                continue
            sub = self.store.subscription(item["subscription_id"])
            if not sub or not sub.get("enabled"):
                continue
            want_auto_dl = bool(sub.get("auto_download")) and bool(drive_conns)
            if not want_auto_dl and not magnet_mode:
                continue
            search_res = self.search(item["title"])
            items_found = search_res.get("items") or []
            had_error = bool(search_res.get("errors")) and not items_found
            short_retry_ts = now - 6 * 3600 + 180
            candidate = choose_candidate(
                item["title"],
                item["year"],
                items_found,
                allow_single_episode=False,
                quality_pref=quality_pref,
            )
            cur_wl = self.store.watchlist_item(item["id"])
            cur_sub = self.store.subscription(item["subscription_id"])
            if not cur_wl or cur_wl["status"] != "waiting" or not cur_sub or not cur_sub.get("enabled"):
                continue
            if not candidate:
                next_ts = short_retry_ts if had_error else now
                with self.store.write_db() as db:
                    db.execute("UPDATE watchlist SET last_search=? WHERE id=? AND status='waiting'", (next_ts, item["id"]))
                continue
            if want_auto_dl:
                pref_did = cur_sub.get("downloader_id", "")
                target_did = pref_did if pref_did in drive_ids else ""
                try:
                    task = self.enqueue_resource(candidate["id"], target_did)
                    with self.store.write_db() as db:
                        db.execute(
                            "UPDATE watchlist SET status='queued',task_id=?,last_search=? WHERE id=? AND status='waiting'",
                            (task["id"], now, item["id"]),
                        )
                    self.wake()
                except Exception:
                    with self.store.write_db() as db:
                        db.execute(
                            "UPDATE watchlist SET last_search=? WHERE id=? AND status='waiting'",
                            (short_retry_ts, item["id"]),
                        )
                    self.store.event("订阅下载提交准备失败，保留片单等待下次重试")
            elif magnet_mode:
                try:
                    magnet = self.resolve(candidate["id"])
                    with self.store.write_db() as db:
                        db.execute(
                            "UPDATE watchlist SET status='ready_magnet',best_magnet=?,best_name=?,best_resolution=?,last_search=? WHERE id=? AND status='waiting'",
                            (
                                magnet,
                                candidate.get("name", candidate["title"]),
                                int(candidate.get("resolution") or 0),
                                now,
                                item["id"],
                            ),
                        )
                except Exception:
                    with self.store.write_db() as db:
                        db.execute(
                            "UPDATE watchlist SET last_search=? WHERE id=? AND status='waiting'",
                            (short_retry_ts, item["id"]),
                        )

        self._search_playlist_monitors(drive_conns, drive_ids, mode, quality_pref)

    def _search_playlist_monitors(self, drive_conns, drive_ids, mode, quality_pref):
        magnet_mode = mode == "magnet"
        preferred_drive = next(
            (c for c in drive_conns if c.get("kind") == "xunlei" and c.get("enabled")),
            drive_conns[0] if drive_conns else None,
        )
        for item in self.store.monitor_custom_playlist_items():
            if self.stop_event.is_set():
                break
            now = time.time()
            if item["status"] != "waiting" or now - item["last_search"] < 6 * 3600:
                continue
            query = item.get("query") or item["title"]
            try:
                search_res = self.search(query)
            except Exception:
                search_res = {"items": [], "errors": [{"source": "搜索", "message": "搜索失败"}]}
            items_found = search_res.get("items") or []
            errors = search_res.get("errors") or []
            had_error = bool(errors) and not items_found
            candidate = choose_candidate(
                query,
                item.get("year"),
                items_found,
                allow_single_episode=False,
                quality_pref=quality_pref,
            )
            short_retry_ts = now - 6 * 3600 + 180
            if not candidate:
                with self.store.write_db() as db:
                    db.execute(
                        "UPDATE custom_list_items SET last_search=?, last_error=? "
                        "WHERE id=? AND status='waiting' AND monitor=1",
                        (
                            short_retry_ts if had_error else now,
                            str(errors[0].get("message") or "")[:200] if errors else "",
                            item["id"],
                        ),
                    )
                continue
            want_auto_dl = bool(item.get("auto_download")) and preferred_drive is not None and not magnet_mode
            try:
                if want_auto_dl:
                    target_did = preferred_drive["id"]
                    if target_did not in drive_ids:
                        raise ValueError("下载连接不可用")
                    task = self.enqueue_resource(candidate["id"], target_did)
                    with self.store.write_db() as db:
                        db.execute(
                            "UPDATE custom_list_items SET status='queued',task_id=?,best_name=?,"
                            "best_resolution=?,best_magnet='',last_search=?,last_error='' "
                            "WHERE id=? AND status='waiting' AND monitor=1",
                            (
                                task.get("id", ""),
                                str(candidate.get("name") or candidate.get("title") or query)[:300],
                                int(candidate.get("resolution") or 0),
                                now,
                                item["id"],
                            ),
                        )
                    self.wake()
                else:
                    magnet = self.resolve(candidate["id"])
                    with self.store.write_db() as db:
                        db.execute(
                            "UPDATE custom_list_items SET status='ready',best_magnet=?,best_name=?,"
                            "best_resolution=?,last_search=?,last_error='' "
                            "WHERE id=? AND status='waiting' AND monitor=1",
                            (
                                magnet,
                                str(candidate.get("name") or candidate.get("title") or query)[:300],
                                int(candidate.get("resolution") or 0),
                                now,
                                item["id"],
                            ),
                        )
            except Exception:
                with self.store.write_db() as db:
                    db.execute(
                        "UPDATE custom_list_items SET last_search=?, last_error=? "
                        "WHERE id=? AND status='waiting' AND monitor=1",
                        (short_retry_ts, "自动盯片处理失败，稍后重试", item["id"]),
                    )

    def _arm_empty_title_repair(self):
        """Reset sync cooldown on startup for subscriptions whose watchlist has v2.0.0 empty titles."""
        with self.store.write_db() as db:
            broken_sids = [
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT subscription_id FROM watchlist "
                    "WHERE title IS NULL OR TRIM(title)='' OR title='未命名影片'"
                ).fetchall()
                if r and r[0]
            ]
            for bsid in broken_sids:
                row = db.execute("SELECT data FROM subscriptions WHERE id=?", (bsid,)).fetchone()
                if not row:
                    continue
                with contextlib.suppress(ValueError):
                    sub = json.loads(row[0])
                    if isinstance(sub, dict):
                        sub["last_attempt"] = 0
                        sub["backoff_until"] = 0
                        db.execute("UPDATE subscriptions SET data=? WHERE id=?", (json.dumps(sub), bsid))

    def run(self):
        self.store.recover()
        with contextlib.suppress(Exception):
            self._arm_empty_title_repair()
        threading.Thread(
            target=self._warm_mikan_browse,
            name="cinebridge-mikan-browse-warm",
            daemon=True,
        ).start()
        while not self.stop_event.is_set():
            try:
                self.tick()
                for sub in self.store.subscriptions():
                    now = time.time()
                    if (
                        sub.get("enabled")
                        and now >= sub.get("backoff_until", 0)
                        and now - sub.get("last_attempt", 0) >= 600
                    ):
                        with contextlib.suppress(ValueError):
                            self.sync(sub["id"], manual=False)
                self.search_waiting()
                self.store.cleanup_resources()
                self.featured.refresh_if_due()
                self.mikan.poll_if_due()
                self.worker_error = ""
            except Exception:
                self.worker_error = "后台任务出错，下一轮重试"
            self.wake_event.wait(30)
            self.wake_event.clear()

    def _warm_mikan_browse(self):
        with contextlib.suppress(Exception):
            self.mikan.browse_season()
